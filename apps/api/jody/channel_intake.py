"""Owner-shared excerpts only. Never fetch or execute a shared URL."""

import re
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import Connection, Select, Table, func, select, update

from .candidate_contracts import Model
from .career.knowledge import Json, knowledge, verified
from .career.matching import INSTRUCTION
from .config import private_preview
from .eligibility import normalize, strong_keys
from .gmail.extract import safe_url
from .job_pipeline import dispatch, ingest
from .security import PRIVATE_OWNER, audit, digest
from .tables import applications, control, jobs, packets, sources


class Share(Model):
    source: Literal["whatsapp", "linkedin_post", "telegram"]
    text: str = Field(min_length=1, max_length=16000)
    label: str = Field(default="", max_length=120)
    authorized: Literal[True]


def share(c: Connection, o: UUID, key: bytes, b: Share) -> Json:
    if not dispatch(c):
        raise HTTPException(409, "Intake is paused.")
    label = b.label.strip() or "Owner shared"
    if b.label.strip() and not c.scalar(
        select(sources.c.id).where(
            sources.c.kind == b.source, sources.c.identifier == label, sources.c.is_whitelisted
        )
    ):
        raise HTTPException(403, "Allowlist this named source first.")
    if INSTRUCTION.search(b.text):
        raise HTTPException(422, "Review instructions embedded in shared content.")
    results = []
    chunks = re.split(r"(?im)\n\s*---+\s*\n|\n(?=(?:title|job title|role):)", b.text)
    if len(chunks) > 24:
        raise HTTPException(422, "Share at most 24 vacancy excerpts.")
    for chunk in chunks:
        lines = [x.strip() for x in chunk.splitlines() if x.strip()]
        if not lines:
            continue
        urls = [
            u
            for x in lines
            for v in re.findall(r"https://[^\s<>]+", x)
            if (u := safe_url(v.rstrip(".,)")))
        ]
        link = next((u for u in urls if strong_keys({"posting_url": u})), None)
        if len({u for u in urls if strong_keys({"posting_url": u})}) > 1:
            raise HTTPException(422, "Separate distinct posting links with a line containing ---.")
        heading = re.fullmatch(
            r"(?i)(?:we(?:'re| are) hiring|hiring|job opening|vacancy)[:! -]+(.{2,100}?) at (.{2,100})",
            lines[0],
        )
        if heading:
            lines[:1] = ["Role: " + heading[1], "Company: " + heading[2].rstrip(".!")]
        elif len(lines) > 1 and re.fullmatch(
            r"(?i)[\w /+.-]{0,70}\b(?:engineer|developer|analyst|designer|scientist|manager)(?: I{1,3})?",
            lines[0],
        ):
            lines[0] = "Role: " + lines[0]
        labeled = bool(re.search(r"(?im)^(?:role|job title|title):", "\n".join(lines)))
        if (
            not link
            and not labeled
            and not re.search(r"\b(?:hiring|vacancy|job opening)\b", chunk, re.I)
        ):
            continue
        # Keep only vacancy lines, never the surrounding chat transcript.
        lines = [
            x
            for x in lines
            if re.match(
                r"(?i)^(?:title|job title|role|company|location|description|required(?: skills)?|requirements|preferred|responsibilities|recruiter(?: email| name| profile)?|posting url|application url|requisition|job id):",
                x,
            )
            or x in urls
            or re.match(r"(?i)^(?:we(?:'re| are) hiring|hiring|vacancy|job opening)\b", x)
        ]
        if not lines and link:
            lines = [link]
        if not lines:
            continue
        excerpt = "\n".join(lines)
        facts = normalize(excerpt, link, {})
        extra = {
            k: v
            for k, v in facts.items()
            if k
            in {
                "title",
                "company",
                "location",
                "application_url",
                "posting_url",
                "requisition",
                "recruiter_email",
            }
        }
        extra.update(
            permission_basis="owner_shared",
            source_label=label,
            extraction_confidence="posting identity" if link else "owner review",
        )
        for field in ("name", "profile"):
            m = re.search(r"(?im)^recruiter " + field + r":\s*([^\n]{1,250})$", excerpt)
            if m:
                extra["recruiter_" + field] = m[1]
        # Keep contact locators in sighting evidence, outside the qualification text.
        excerpt_for_matching = "\n".join(
            line for line in lines if not re.match(r"(?i)^recruiter (?:profile|name):", line)
        )
        signature = digest(b.source + "|" + label + "|" + excerpt)
        jid, new = ingest(
            c, o, key, b.source, label, excerpt_for_matching, link, extra, signature, signature
        )
        results.append({"job_id": str(jid), "new": new})
    if not results:
        raise HTTPException(
            422, "No supported vacancy evidence. Share a posting URL or a role-labelled excerpt."
        )
    return {"opportunities": results}


COMMANDS = "/help /status /jobs /applications /pending /today /pause /resume /settings /disconnect /profile /preferences /interviews"
ALIASES = {
    "show today's application progress": "/today",
    "which opportunities match my profile": "/jobs",
    "do i have any upcoming interviews": "/interviews",
    "what information does jody need from me": "/pending",
    "pause job processing": "/pause",
    "show applications awaiting review": "/pending",
}


def answer(c: Connection, o: UUID, key: bytes, text: str) -> str:
    cmd = ALIASES.get(text.lower().strip(" ?.\n"), text.lower().strip())

    def count(table: Table) -> Select[int]:
        return select(func.count()).select_from(table)

    if cmd in {"/start", "/help"}:
        return COMMANDS + " · /share <job excerpt>"
    if cmd == "/status":
        return "Processing " + ("active" if dispatch(c) else "paused")
    if cmd == "/jobs":
        titles = c.scalars(
            select(jobs.c.role)
            .where(jobs.c.screening["decision"].astext == "eligible")
            .order_by(jobs.c.created_at.desc())
            .limit(5)
        ).all()
        return "Eligible vacancies: " + (", ".join(t for t in titles if t) or "none")
    if cmd in {"/applications", "/today", "/interviews"}:
        query = count(applications)
        if cmd == "/today":
            from .tables import audits

            query = count(audits).where(
                audits.c.action == "handoff.submitted",
                audits.c.created_at >= func.date_trunc("day", func.now()),
            )
        if cmd == "/interviews":
            query = query.where(applications.c.status == "interview")
        return (
            {
                "/applications": "Application records",
                "/today": "Confirmed submissions today (UTC)",
                "/interviews": "Applications at interview stage",
            }[cmd]
            + ": "
            + str(c.scalar(query))
        )
    if cmd == "/pending":
        return (
            "Awaiting approval: "
            + str(c.scalar(count(packets).where(packets.c.state == "awaiting_approval")))
            + ". Missing answers: "
            + str(c.scalar(count(packets).where(packets.c.state == "needs_clarification")))
            + ". Review in the private workspace."
        )
    if cmd == "/profile":
        return (
            "Reviewed career facts: "
            + str(len(verified(knowledge(c, o, key))))
            + ". Details in the private workspace."
        )
    if cmd == "/preferences":
        from .candidate import Draft

        return "Preferred roles: " + ", ".join(
            Draft(c, o, key).values.get("preferred_roles") or ["unspecified"]
        )
    if cmd == "/settings":
        return "External actions require separate owner approval. Manage permissions in the private workspace."
    raise HTTPException(422, "Unsupported request. Use /help.")


def pause(c: Connection, o: UUID, value: bool) -> None:
    if o != PRIVATE_OWNER or private_preview():
        raise HTTPException(403, "Operator control unavailable.")
    c.execute(update(control).where(control.c.singleton.is_(True)).values(is_system_paused=value))
    audit(c, o, "system.pause" if value else "system.resume")
