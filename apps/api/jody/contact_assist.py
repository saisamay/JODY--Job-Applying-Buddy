"""Manual recruiter notes from reviewed resume claims and cited professional contacts."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import Field
from sqlalchemy import Connection, func, insert, select, update

from .candidate_contracts import Model
from .career.knowledge import Json, lock
from .channels import router as router
from .controls import Key, execute
from .handoff import package_gate
from .routes import Owner
from .security import audit, digest, tenant
from .tables import audits, blocks, observations, outreach, settings


class Contact(Model):
    package_id: UUID
    profile: str = Field(pattern=r"^https://(?:www\.)?linkedin\.com/in/[a-zA-Z0-9_-]{1,120}/?$")


def canonical_profile(profile: str) -> str:
    return profile.lower().rstrip("/").replace("https://linkedin.com/", "https://www.linkedin.com/")


def permitted(c: Connection, profile: str) -> None:
    if c.scalar(
        select(blocks.c.id)
        .where(blocks.c.kind == "domain", blocks.c.value.in_(["linkedin.com", "www.linkedin.com"]))
        .limit(1)
    ):
        raise HTTPException(409, "Destination is suppressed.")
    if c.scalar(
        select(audits.c.id)
        .where(
            audits.c.action.in_(["contact.opt_out", "contact.declined", "contact.replied"]),
            audits.c.details["profile_key"].astext == digest(profile),
        )
        .limit(1)
    ):
        raise HTTPException(409, "Contact sequence closed.")


@router.post("/contacts")
def create_contact(b: Contact, request: Request, owner: Owner, key: Key) -> Json:
    def create(c: Connection) -> Json:
        lock(c, owner)
        p, f = package_gate(c, owner, request.app.state.secret_key, b.package_id)
        profile = canonical_profile(b.profile)
        permitted(c, profile)
        evidence = next(
            (
                r
                for r in c.scalars(
                    select(observations.c.facts).where(observations.c.job_id == UUID(p["job_id"]))
                )
                if r and canonical_profile(str(r.get("recruiter_profile", ""))) == profile
            ),
            None,
        )
        if not evidence:
            raise HTTPException(
                409,
                "Share the professional profile as Recruiter profile: in vacancy evidence first.",
            )
        app = UUID(p["application_id"])
        existing = c.scalar(
            select(outreach.c.id)
            .where(outreach.c.application_id == app, outreach.c.recipient == profile)
            .limit(1)
        )
        if existing:
            return {"id": str(existing)}
        cid = c.scalar(
            insert(outreach)
            .values(user_id=owner, application_id=app, recipient=profile, draft=str(b.package_id))
            .returning(outreach.c.id)
        )
        return {"id": str(cid)}

    return execute(request, owner, key, "contact.prepare", b.model_dump(mode="json"), create)


def contact(c: Connection, owner: UUID, key: bytes, cid: UUID) -> Json:
    row = c.execute(select(outreach).where(outreach.c.id == cid)).mappings().first()
    if not row:
        raise HTTPException(404, "Contact unavailable.")
    try:
        rid = UUID(row["draft"])
    except ValueError:
        raise HTTPException(
            409, "This historical outreach record has no reviewed package."
        ) from None
    p, f = package_gate(c, owner, key, rid)
    permitted(c, row["recipient"])
    role = f["title"]
    company = f["company"]
    claim = next((v for v in p["claims"] if v["category"] == "project"), p["claims"][0])
    result = {
        "id": str(cid),
        "profile": row["recipient"],
        "state": row["status"],
        "connection": f"I am interested in the {role} opening at {company} and would welcome connecting.",
        "introduction": f"I’m interested in the {role} position. " + claim["quote"],
        "followup": f"I’m following up on the {role} opening at {company}. Is there an update you can share?",
        "evidence": claim["reference"] or claim["source_id"],
    }

    phase = {"queued": "connection", "accepted": "introduction", "dm_sent": "followup"}.get(
        row["status"]
    )
    for k in ("connection", "introduction", "followup"):
        if k != phase:
            result.pop(k)
    if phase:
        kinds = (
            ["contact.connect_sent"]
            if phase == "connection"
            else ["contact.dm_sent", "contact.followup_sent"]
        )
        limit = c.scalar(
            select(
                settings.c.max_daily_linkedin_connects
                if phase == "connection"
                else settings.c.max_daily_linkedin_dms
            )
        )
        used = c.scalar(
            select(func.count())
            .select_from(audits)
            .where(
                audits.c.action.in_(kinds),
                audits.c.created_at > datetime.now(UTC) - timedelta(days=1),
            )
        )
        if (used or 0) >= (limit or 0):
            result.pop(phase, None)
    return result


@router.get("/contacts/{cid}")
def view(cid: UUID, request: Request, owner: Owner) -> Json:
    with tenant(request.app.state.db, owner) as c:
        return contact(c, owner, request.app.state.secret_key, cid)


class Action(Model):
    action: Literal[
        "connect_sent", "accepted", "dm_sent", "followup_sent", "replied", "declined", "opt_out"
    ]


@router.post("/contacts/{cid}")
def act(cid: UUID, b: Action, request: Request, owner: Owner, key: Key) -> Json:
    def change(c: Connection) -> Json:
        lock(c, owner)
        row = c.execute(select(outreach).where(outreach.c.id == cid)).mappings().first()
        if not row:
            raise HTTPException(404, "Contact unavailable.")
        action = b.action
        if action in {"replied", "declined", "opt_out"}:
            state = "replied" if action == "replied" else "failed"
        else:
            record = contact(c, owner, request.app.state.secret_key, cid)
            if {
                "connect_sent": "queued",
                "accepted": "connect_sent",
                "dm_sent": "accepted",
                "followup_sent": "dm_sent",
            }[action] != record["state"]:
                raise HTTPException(409, "Invalid contact transition.")
            phase = {
                "connect_sent": "connection",
                "dm_sent": "introduction",
                "followup_sent": "followup",
            }.get(action)
            if phase and phase not in record:
                raise HTTPException(409, "Owner contact limit reached.")
            state = action
        c.execute(update(outreach).where(outreach.c.id == cid).values(status=state))
        audit(c, owner, "contact." + action, cid, {"profile_key": digest(row["recipient"])})
        return {"state": state}

    return execute(
        request, owner, key, "contact.record", {"id": str(cid), **b.model_dump()}, change
    )
