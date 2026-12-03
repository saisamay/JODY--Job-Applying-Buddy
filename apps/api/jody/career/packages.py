"""Local-only package generation and revocable owner review of immutable artifacts."""

import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from sqlalchemy import Connection, func, insert, select

from ..job_pipeline import dispatch, evaluate
from ..security import audit
from ..tables import (
    artifacts,
    audits,
    blocks,
    career_sources,
    career_versions,
    jobs,
    observations,
    profiles,
    resumes,
    settings,
    trust,
)
from ..trust_check import official_domain
from . import compiler
from .inference import Mock
from .knowledge import Json, knowledge, lock, pack, unpack, verified
from .matching import INSTRUCTION, analyze, anchors, assess
from .service import propose

VERSION = "grounded-pdf-v1"


class LocalMatcher:
    def invoke(self, op: str, data: Json) -> Any:
        return Mock().call(op, data)[0]


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def inputs(c: Connection, jid: UUID) -> tuple[Json, str, int, bool]:
    job = c.execute(select(jobs).where(jobs.c.id == jid)).mappings().first()
    if job is None:
        raise HTTPException(404, "Vacancy unavailable.")
    facts = job["canonical"] or {}
    policy = c.execute(
        select(settings.c.min_ats_score_threshold, settings.c.min_trust_score_auto_apply)
    ).one()
    evidence = (
        c.scalar(
            select(trust.c.evidence)
            .where(trust.c.job_id == jid)
            .order_by(trust.c.created_at.desc(), trust.c.id.desc())
            .limit(1)
        )
        or {}
    )
    expires = evidence.get("proof", {}).get("expires")
    active = bool(expires and datetime.fromisoformat(expires) > datetime.now(UTC) and dispatch(c))
    signature = digest(
        [
            dict(job),
            VERSION,
            official_domain(facts.get("company") or ""),
            list(policy),
            list(
                c.scalars(
                    select(audits.c.resource_id)
                    .where(audits.c.action == "career.source.withdrawn")
                    .order_by(audits.c.resource_id)
                )
            ),
            evidence,
            list(
                c.scalars(
                    select(observations.c.id)
                    .where(observations.c.job_id == jid)
                    .order_by(observations.c.id)
                )
            ),
            list(c.execute(select(blocks.c.kind, blocks.c.value).order_by(blocks.c.id))),
            c.scalar(select(profiles.c.candidate_revision)),
            c.scalar(select(func.max(career_versions.c.revision))),
            list(c.scalars(select(career_sources.c.fingerprint).order_by(career_sources.c.id))),
        ]
    )
    return facts, signature, policy[0], active


def evaluation(match: Json, requirements: list[Json], claims: list[Json], target: int) -> Json:
    ids = {f["id"] for f in claims}
    direct = {r["text"] for r in match["matched"] if r["evidence_id"] in ids}
    related = {r["text"] for r in match["transferable"] if r["evidence_id"] in ids}
    have = set().union(*(anchors(f["quote"]) for f in claims))
    wanted = set().union(*(anchors(r["text"]) for r in requirements))
    components: list[Json] = []

    def add(label: str, weight: int, ratio: float | None, reason: str) -> None:
        components.append(
            dict(
                label=label,
                weight=weight,
                percent=None if ratio is None else round(100 * ratio),
                explanation=reason,
            )
        )

    add(
        "Supported terminology",
        20,
        len(have & wanted) / len(wanted) if wanted else None,
        "Distinct job terms present in reviewed resume claims.",
    )
    for label, weight, priorities in [
        ("Responsibilities", 20, {"responsibility"}),
        ("Required qualifications", 25, {"required", "hard"}),
        ("Preferred qualifications", 10, {"preferred"}),
    ]:
        clauses = [r["text"] for r in requirements if r["priority"] in priorities]
        add(
            label,
            weight,
            sum(1 if t in direct else 0.45 if t in related else 0 for t in clauses) / len(clauses)
            if clauses
            else None,
            "Direct evidence earns full credit and transferable evidence earns 45%.",
        )
    for label, weight, reason in [
        ("Structure", 10, "Extracted headings and claim order verified."),
        ("PDF text", 10, "All intended text recovered."),
        ("Machine-readable formatting", 5, "Single-column visible text with checked line bounds."),
    ]:
        add(label, weight, 1, reason)
    active = [x for x in components if x["percent"] is not None]
    score = round(
        sum(x["weight"] * x["percent"] for x in active) / sum(x["weight"] for x in active)
    )
    return dict(version=VERSION, score=score, target=target, components=components)


def prepare(request: Request, c: Connection, owner: UUID, jid: UUID, letter: bool) -> Json:
    lock(c, owner)
    key = request.app.state.secret_key
    facts, _, target, _ = inputs(c, jid)
    state = knowledge(c, owner, key)
    matcher = LocalMatcher()
    description = (
        facts.get("description")
        or c.scalar(select(jobs.c.description).where(jobs.c.id == jid))
        or ""
    )
    analysis = analyze(matcher, description, facts.get("title"))
    if (
        not analysis["requirements"]
        or analysis["requires_owner_review"]
        or INSTRUCTION.search(str(facts.get("title") or ""))
    ):
        raise HTTPException(409, "Review the incomplete or unsafe vacancy description.")
    match = assess(
        matcher, analysis, [f for f in verified(state) if not INSTRUCTION.search(f["quote"])]
    )
    receipt = propose(request, c, owner, jid, "custom_portal", local_match=match)
    _, signature, target, active = inputs(c, jid)
    if not active:
        raise HTTPException(409, "Current trust proof and open preparation gate required.")
    image = compiler.pin()
    pages = int(os.getenv("JODY_RESUME_PAGE_LIMIT", "2"))
    if not 1 <= pages <= 10:
        raise HTTPException(503, "Invalid resume page limit.")
    fingerprint = digest([jid, signature, letter, pages, image, VERSION])
    prior = c.scalar(select(artifacts.c.id).where(artifacts.c.input_digest == fingerprint))
    if prior:
        return {"id": str(prior)}
    manifest = c.scalar(
        select(resumes.c.claim_manifest).where(resumes.c.id == UUID(receipt["resume_version_id"]))
    )
    assert manifest is not None
    final = [state["facts"][i] for i in manifest["after"]]
    direct = {r["evidence_id"] for r in match["matched"]}
    claims = [
        f
        for f in final
        if f["source_id"] == manifest["baseline_id"]
        or f["category"] in {"education", "employment", "internship", "date", "statement"}
        or f["id"] in direct
    ]
    pending = [f for f in final if f not in claims]
    history: list[Json] = []
    while True:
        tex, expected = compiler.document(claims)
        pdf = compiler.compile_pdf(tex, image)
        count = compiler.validate_pdf(pdf, expected, pages)
        ats = evaluation(match, analysis["requirements"], claims, target)
        history.append({"attempt": len(history), "score": ats["score"]})
        if ats["score"] >= target or len(history) >= 4 or not pending:
            break
        candidates = [
            (evaluation(match, analysis["requirements"], claims + [f], target)["score"], f)
            for f in pending
        ]
        score, best = max(candidates, key=lambda item: item[0])
        if score <= ats["score"]:
            break
        pending.remove(best)
        claims = [f for f in final if f in claims or f == best]
    aid = uuid4()
    source = next(s for s in state["sources"] if s["id"] == manifest["baseline_id"])
    cover = None
    if letter:
        title = analysis["title"] or "advertised"
        cover = (
            f"Dear hiring team,\n\nI am applying for the {title} position.\n\n"
            + "\n".join(
                f["quote"] for f in ([f for f in claims if f["id"] in direct] or claims)[:3]
            )
            + "\n\nThank you for your consideration."
        )
    pdf_hash = hashlib.sha256(pdf).hexdigest()
    before = manifest["before"]
    after = [f["id"] for f in claims]
    changes = [
        {
            "text": state["facts"][i]["quote"],
            "before": before.index(i) + 1 if i in before else None,
            "after": after.index(i) + 1 if i in after else None,
        }
        for i in dict.fromkeys(before + after)
        if i not in before or i not in after or before.index(i) != after.index(i)
    ]
    source_hashes = {
        str(i): h
        for i, h in c.execute(select(career_sources.c.id, career_sources.c.fingerprint))
        if str(i) in {f["source_id"] for f in claims}
    }
    payload = dict(
        id=str(aid),
        job_id=str(jid),
        **receipt,
        baseline=source,
        revision=state["revision"],
        source_hashes=source_hashes,
        signature=signature,
        input_digest=fingerprint,
        compiler=image,
        pages=count,
        claims=claims,
        changes=changes,
        analysis=analysis,
        missing={
            k: [r["text"] for r in match[k]]
            for k in ("missing_required", "preferred_unmet", "unmet_responsibilities")
        },
        ats=ats,
        history=history,
        letter=cover,
        hashes={
            "pdf": pdf_hash,
            "tex": hashlib.sha256(tex.encode()).hexdigest(),
            "letter": hashlib.sha256(cover.encode()).hexdigest() if cover else None,
        },
        tex=tex,
        pdf=base64.b64encode(pdf).decode(),
    )
    context = f"package:{aid}"
    c.execute(
        insert(artifacts).values(
            id=aid,
            user_id=owner,
            job_id=jid,
            resume_version_id=UUID(receipt["resume_version_id"]),
            kind="resume_package",
            storage_key=context,
            input_digest=fingerprint,
            sha256=pdf_hash,
            ats_score=ats["score"],
            sealed_package=pack(key, owner, context, json.dumps(payload).encode()),
        )
    )
    return {"id": str(aid)}


def read(c: Connection, owner: UUID, key: bytes, aid: UUID) -> Json:
    blob = c.scalar(select(artifacts.c.sealed_package).where(artifacts.c.id == aid))
    if not blob:
        raise HTTPException(404, "Package unavailable.")
    p: Json = json.loads(unpack(key, owner, f"package:{aid}", blob))
    f, signature, _, active = inputs(c, UUID(p["job_id"]))
    active = active and evaluate(c, owner, key, f).decision not in {
        "expired_or_closed",
        "blocklisted",
        "ineligible",
    }
    reviewed = c.scalar(
        select(audits.c.id)
        .where(audits.c.resource_id == aid, audits.c.action == "package.reviewed")
        .limit(1)
    )
    p["status"] = (
        "stale"
        if signature != p["signature"] or not active
        else "reviewed"
        if reviewed
        else "needs_review"
    )
    return p


def approve(c: Connection, owner: UUID, key: bytes, aid: UUID) -> Json:
    lock(c, owner)
    p = read(c, owner, key, aid)
    from ..trust_service import assessment

    if p["status"] == "stale" or assessment(c, owner, UUID(p["job_id"])).state != "trusted":
        raise HTTPException(409, "Package inputs or gates changed. Regenerate after review.")

    f, _, _, _ = inputs(c, UUID(p["job_id"]))
    result = evaluate(c, owner, key, f)
    if result.decision != "eligible" and not (
        result.decision == "needs_review"
        and all(r.code == "skills" for r in result.reasons)
        and not p["missing"]["missing_required"]
    ):
        raise HTTPException(409, "Eligibility requires review.")
    if p["status"] != "reviewed":
        audit(c, owner, "package.reviewed", aid, {"digest": p["input_digest"]})
    return {"id": str(aid), "status": "reviewed"}
