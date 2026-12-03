"""Owner-only manual application handoff. No external delivery adapter is registered."""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import Connection, String, cast, func, insert, select, update
from sqlalchemy.engine import RowMapping

from .answer_vault import Question, VaultEdit, norm, records, resolve, save, withdraw
from .candidate import Draft
from .candidate_contracts import Model
from .career import packages
from .career.knowledge import Json, lock, pack, unpack
from .controls import Key, execute
from .eligibility import strong_keys
from .gmail.extract import safe_url
from .job_pipeline import lock as vacancy_lock
from .routes import Owner
from .security import tenant
from .tables import (
    application_statuses,
    applications,
    approvals,
    audits,
    jobs,
    packets,
    settings,
    tasks,
)
from .trust_check import official_domain
from .trust_rules import hostname, same_site
from .trust_service import assessment

router = APIRouter(prefix="/api/v1/handoff")
POLICY = "manual-1"
PROVIDERS = {
    "greenhouse": "greenhouse.io",
    "lever": "lever.co",
    "workday": "myworkdayjobs.com",
    "linkedin": "linkedin.com",
    "wellfound": "wellfound.com",
    "internshala": "internshala.com",
}
CAPABILITIES = {
    k: {
        "read": "cached",
        "prepare": True,
        "manual_handoff": k != "unknown",
        "approved_submit": False,
    }
    for k in [*PROVIDERS, "employer_portal", "manual_link", "email", "unknown"]
}
TERMINAL = {"handoff_started", "uncertain", "submitted"}


class PacketPreparation(Model):
    package_id: UUID
    previous: UUID | None = None
    channel: Literal["email", "portal"] = "portal"
    confirm_destination: bool = False
    questions: Annotated[list[Question], Field(max_length=60)] = []
    include_letter: bool = True
    require_letter: bool = False
    email_body: str | None = Field(default=None, max_length=12000)
    posting_only: bool = False


class Decision(Model):
    action: Literal[
        "request", "approve", "reject", "cancel", "begin", "submitted", "uncertain", "failed"
    ]
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    acknowledge_gaps: bool = False
    reference: str = Field(default="", max_length=250)


def latest(c: Connection, jid: UUID) -> RowMapping | None:
    return (
        c.execute(
            select(packets)
            .where(packets.c.job_id == jid)
            .order_by(packets.c.revision.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )


def destination(f: Json, channel: str, posting_only: bool = False) -> tuple[str, str, str]:
    if channel == "email":
        address = f.get("recruiter_email") or ""
        official = official_domain(f.get("company") or "")
        if re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-zA-Z]{2,63}", address) and same_site(
            address.rpartition("@")[2].lower(), official
        ):
            return "email", address, "recruiter_email"
        return "unknown", "", "missing_verified_recipient"
    for field in ("posting_url",) if posting_only else ("application_url", "posting_url"):
        url = safe_url(f.get(field) or "")
        if url:
            host = hostname(url)
            provider = next((k for k, v in PROVIDERS.items() if same_site(host, v)), None)
            is_official_site = same_site(host, official_domain(f.get("company") or ""))
            return (
                provider or ("employer_portal" if is_official_site else "manual_link"),
                url,
                field,
            )
    return "unknown", "", "missing_destination"


def payload(key: bytes, owner: UUID, row: RowMapping) -> Json:
    data: Json = json.loads(unpack(key, owner, "packet:" + str(row["id"]), row["sealed"]))
    return data


def package_gate(c: Connection, owner: UUID, key: bytes, aid: UUID) -> tuple[Json, Json]:
    p = packages.read(c, owner, key, aid)
    jid = UUID(p["job_id"])
    if p["status"] != "reviewed" or assessment(c, owner, jid).state != "trusted":
        raise HTTPException(409, "Resume review, current trust and an open gate are required.")
    facts = c.scalar(select(jobs.c.canonical).where(jobs.c.id == jid)) or {}
    if not strong_keys(facts):
        raise HTTPException(409, "Vacancy identity requires review.")
    return p, facts


def audit(c: Connection, owner: UUID, action: str, application: UUID, details: Json) -> None:
    c.execute(
        insert(audits).values(
            user_id=owner,
            resource_id=application,
            action=action,
            details=details,
            created_at=func.clock_timestamp(),
        )
    )


def event(c: Connection, owner: UUID, row: RowMapping, state: str) -> None:
    c.execute(update(packets).where(packets.c.id == row["id"]).values(state=state))
    audit(
        c,
        owner,
        "handoff." + state,
        row["application_id"],
        {"packet": str(row["id"]), "revision": row["revision"]},
    )
    status = {
        "submitted": "applied",
        "awaiting_approval": "pending_approval",
        "approved": "pending_approval",
    }.get(state, "tailoring")
    c.execute(
        update(applications).where(applications.c.id == row["application_id"]).values(status=status)
    )
    c.execute(
        insert(application_statuses).values(
            user_id=owner, application_id=row["application_id"], status=status, reason=state
        )
    )


def prepare(c: Connection, owner: UUID, key: bytes, body: PacketPreparation) -> Json:
    lock(c, owner)
    vacancy_lock(c, owner)
    p, f = package_gate(c, owner, key, body.package_id)
    jid = UUID(p["job_id"])
    prior = latest(c, jid)
    if (prior and prior["id"] != body.previous) or (not prior and body.previous):
        raise HTTPException(409, "Reload the latest vacancy packet.")
    if c.scalar(
        select(applications.c.id)
        .where(
            applications.c.job_id == jid,
            applications.c.status.in_(
                [
                    "applied",
                    "outreach_active",
                    "shortlisted",
                    "assessment",
                    "interview",
                    "offer",
                    "rejected",
                ]
            ),
        )
        .limit(1)
    ):
        raise HTTPException(409, "An application outcome already exists for this vacancy.")
    if prior and prior["state"] in TERMINAL:
        raise HTTPException(409, "Reconcile the existing handoff before further preparation.")
    names = [norm(q.question) for q in body.questions]
    if len(set(names)) != len(names):
        raise HTTPException(422, "Each field must have a distinct question.")
    if prior:
        required = {
            norm(a["question"]) for a in payload(key, owner, prior)["answers"] if a["required"]
        }
        if not required <= {norm(q.question) for q in body.questions if q.required}:
            raise HTTPException(422, "Retain the existing required fields.")
    method, dest, source = destination(f, body.channel, body.posting_only)
    profile = Draft(c, owner, key)
    entries = records(c, owner, key)
    answers = [resolve(q, profile, entries, p, f["company"]) for q in body.questions]
    missing = [a["question"] for a in answers if a["required"] and a["value"] is None]
    if not dest or not body.confirm_destination:
        missing.append("Verify the exact destination against the vacancy.")
    revision = 1 if prior is None else prior["revision"] + 1
    aid = uuid4()
    title = f.get("title") or "Advertised position"
    letter = p["letter"] if body.include_letter else None
    if body.require_letter and not letter:
        missing.append("A cover letter is required. Select a reviewed package with a letter.")
    documents = {"resume.pdf": p["hashes"]["pdf"]}
    if letter:
        documents["cover-letter.txt"] = p["hashes"]["letter"]
    doc = dict(
        documents=documents,
        require_letter=body.require_letter,
        policy=POLICY,
        owner=str(owner),
        application_id=p["application_id"],
        job_id=str(jid),
        identity=strong_keys(f),
        company=f["company"],
        title=title,
        package_id=p["id"],
        resume_version_id=p["resume_version_id"],
        hashes=p["hashes"],
        signature=p["signature"],
        ats=p["ats"]["score"],
        target=p["ats"]["target"],
        gaps=p["missing"],
        packet_id=str(aid),
        revision=revision,
        method=method,
        channel=body.channel,
        posting_only=body.posting_only,
        destination=dest,
        destination_source=source,
        destination_confirmed=body.confirm_destination,
        answers=answers,
        missing=missing,
        cover_letter=letter,
        subject=f"Application for {title}" if method == "email" else None,
        body=(
            letter
            or f"Dear hiring team,\n\nPlease find my resume attached for the {title} position.\n\nThank you for your consideration."
        )
        if method == "email"
        else None,
        instructions="Complete the application manually at the evidenced destination and record the actual outcome.",
        automatic_outbound=c.scalar(select(settings.c.outbound_enabled).with_for_update(read=True)),
    )
    if body.email_body is not None and method == "email":
        lines = {line.strip() for line in doc["body"].splitlines()} | {
            claim["quote"] for claim in p["claims"]
        }
        if not body.email_body.strip() or any(
            line.strip() not in lines for line in body.email_body.splitlines()
        ):
            raise HTTPException(
                422, "Use reviewed claim sentences or lines from the generated letter."
            )
        doc["body"] = body.email_body
    digest = packages.digest(doc)
    if prior:
        if prior["approval_id"]:
            c.execute(
                update(approvals)
                .where(
                    approvals.c.id == prior["approval_id"],
                    approvals.c.status.in_(["pending", "approved"]),
                )
                .values(status="revoked")
            )
        event(c, owner, prior, "superseded")
    row = (
        c.execute(
            insert(packets)
            .values(
                id=aid,
                user_id=owner,
                job_id=jid,
                application_id=UUID(p["application_id"]),
                artifact_id=body.package_id,
                revision=revision,
                state="prepared",
                digest=digest,
                sealed=pack(key, owner, "packet:" + str(aid), json.dumps(doc).encode()),
            )
            .returning(packets)
        )
        .mappings()
        .one()
    )
    audit(
        c,
        owner,
        "handoff.preparation_pending",
        row["application_id"],
        {"packet": str(aid), "revision": revision},
    )
    state = "needs_clarification" if missing else "prepared"
    board_method = {
        "email": "cold_email",
        "greenhouse": "greenhouse",
        "lever": "lever",
        "workday": "workday",
        "wellfound": "wellfound",
        "internshala": "internshala",
    }.get(method, "custom_portal")
    # Legacy rows may already carry this method under a separate application.
    collision = c.scalar(
        select(applications.c.id).where(
            applications.c.job_id == jid,
            applications.c.id != row["application_id"],
            applications.c.method == board_method,
        )
    )
    values: Json = {"resume_version_id": UUID(p["resume_version_id"])}
    if not collision:
        values["method"] = board_method
    c.execute(
        update(applications).where(applications.c.id == row["application_id"]).values(**values)
    )
    event(c, owner, row, state)
    if missing:
        c.execute(insert(tasks).values(user_id=owner, kind="clarification:" + str(aid)))
    return {"id": str(aid), "state": state}


def current(c: Connection, owner: UUID, key: bytes, row: RowMapping, doc: Json) -> None:
    p, f = package_gate(c, owner, key, row["artifact_id"])
    if (
        doc["policy"] != POLICY
        or doc["signature"] != p["signature"]
        or doc["hashes"] != p["hashes"]
        or packages.digest(doc) != row["digest"]
        or destination(f, doc["channel"], doc["posting_only"])
        != (doc["method"], doc["destination"], doc["destination_source"])
        or doc["automatic_outbound"]
        != c.scalar(select(settings.c.outbound_enabled).with_for_update(read=True))
    ):
        raise HTTPException(409, "Packet or policy changed. Prepare a new revision.")
    entries = records(c, owner, key)
    profile = Draft(c, owner, key)
    for a in doc["answers"]:
        if a["source"] == "confirmed_for_packet":
            continue
        fresh = resolve(
            Question(question=a["question"], required=a["required"]),
            profile,
            entries,
            p,
            doc["company"],
        )
        if fresh != a:
            raise HTTPException(409, "Answer evidence changed. Prepare a new revision.")


def transition(c: Connection, owner: UUID, key: bytes, aid: UUID, decision: Decision) -> Json:
    lock(c, owner)
    vacancy_lock(c, owner)
    row = c.execute(select(packets).where(packets.c.id == aid).with_for_update()).mappings().first()
    if row is None:
        raise HTTPException(404, "Packet unavailable.")
    newest = latest(c, row["job_id"])
    if not newest or newest["id"] != aid or decision.digest != row["digest"]:
        raise HTTPException(409, "Packet revision changed.")
    doc = payload(key, owner, row)
    action = decision.action
    allowed = {
        "request": {"prepared"},
        "approve": {"awaiting_approval"},
        "reject": {"awaiting_approval", "approved"},
        "cancel": {"needs_clarification", "prepared", "awaiting_approval", "approved"},
        "begin": {"approved"},
        "submitted": {"handoff_started", "uncertain"},
        "uncertain": {"handoff_started"},
        "failed": {"uncertain", "handoff_started"},
    }
    if row["state"] not in allowed[action]:
        raise HTTPException(409, "Action unavailable for this packet state.")
    now = datetime.now(UTC)
    if action in {"request", "approve", "begin"}:
        current(c, owner, key, row, doc)
    if action == "request":
        approval = c.scalar(
            insert(approvals)
            .values(
                user_id=owner,
                application_id=row["application_id"],
                action="manual_handoff",
                destination=doc["destination"],
                content_digest=row["digest"],
                expires_at=now + timedelta(hours=24),
            )
            .returning(approvals.c.id)
        )
        c.execute(update(packets).where(packets.c.id == aid).values(approval_id=approval))
    elif action in {"approve", "begin"}:
        if (
            action == "approve"
            and (doc["ats"] < doc["target"] or any(doc["gaps"].values()))
            and not decision.acknowledge_gaps
        ):
            raise HTTPException(
                409, "Explicitly acknowledge the listed qualification gaps and ATS estimate."
            )
        auth = c.scalar(
            update(approvals)
            .where(
                approvals.c.id == row["approval_id"],
                approvals.c.application_id == row["application_id"],
                approvals.c.action == "manual_handoff",
                approvals.c.destination == doc["destination"],
                approvals.c.content_digest == row["digest"],
                approvals.c.expires_at > now,
                approvals.c.status == ("pending" if action == "approve" else "approved"),
            )
            .values(status="approved" if action == "approve" else "consumed")
            .returning(approvals.c.id)
        )
        if not auth:
            raise HTTPException(
                409, "Approval expired, consumed or revoked. Prepare a new revision."
            )
    elif action in {"reject", "cancel"} and row["approval_id"]:
        c.execute(
            update(approvals)
            .where(approvals.c.id == row["approval_id"])
            .values(status="rejected" if action == "reject" else "revoked")
        )
    state = {
        "request": "awaiting_approval",
        "approve": "approved",
        "begin": "handoff_started",
        "reject": "rejected",
        "cancel": "cancelled",
    }.get(action, action)
    if decision.reference:
        if action not in {"submitted", "uncertain", "failed"}:
            raise HTTPException(422, "References belong to recorded outcomes.")
        sealed = pack(key, owner, "outcome:" + str(aid), decision.reference.encode())
        audit(
            c,
            owner,
            "handoff.reference",
            row["application_id"],
            {"packet": str(aid), "sealed": sealed.hex()},
        )
    event(c, owner, row, state)
    return {"id": str(aid), "state": state}


@router.get("/vault")
def vault_list(request: Request, owner: Owner) -> list[Json]:
    with tenant(request.app.state.db, owner) as c:
        return records(c, owner, request.app.state.secret_key)


@router.post("/vault")
def vault_save(body: VaultEdit, request: Request, owner: Owner, key: Key) -> Json:
    return execute(
        request,
        owner,
        key,
        "vault.save",
        body.model_dump(),
        lambda c: save(c, owner, request.app.state.secret_key, body),
    )


@router.delete("/vault/{aid}")
def vault_remove(aid: UUID, request: Request, owner: Owner, key: Key) -> Json:
    return execute(
        request,
        owner,
        key,
        "vault.withdraw",
        {"id": str(aid)},
        lambda c: withdraw(c, owner, request.app.state.secret_key, aid),
    )


@router.post("/packets")
def packet_prepare(body: PacketPreparation, request: Request, owner: Owner, key: Key) -> Json:
    return execute(
        request,
        owner,
        key,
        "application.prepare",
        body.model_dump(mode="json"),
        lambda c: prepare(c, owner, request.app.state.secret_key, body),
    )


@router.post("/packets/{aid}")
def packet_decision(aid: UUID, body: Decision, request: Request, owner: Owner, key: Key) -> Json:
    return execute(
        request,
        owner,
        key,
        "application." + body.action,
        {"packet": str(aid), **body.model_dump()},
        lambda c: transition(c, owner, request.app.state.secret_key, aid, body),
        replayable=body.action != "begin",
    )


@router.get("/jobs/{jid}")
def view(jid: UUID, request: Request, owner: Owner) -> Json:
    key = request.app.state.secret_key
    with tenant(request.app.state.db, owner) as c:
        f = c.scalar(select(jobs.c.canonical).where(jobs.c.id == jid))
        if f is None and not c.scalar(select(jobs.c.id).where(jobs.c.id == jid)):
            raise HTTPException(404, "Vacancy unavailable.")
        row = latest(c, jid)
        options = {ch: destination(f or {}, ch) for ch in ("email", "portal")}
        options["posting"] = destination(f or {}, "portal", True)
        if row is None:
            return {"packet": None, "options": options, "capabilities": CAPABILITIES}
        doc = payload(key, owner, row)
        history = []
        for action, details, at in c.execute(
            select(audits.c.action, audits.c.details, audits.c.created_at)
            .where(
                audits.c.resource_id == row["application_id"],
                audits.c.action.startswith("handoff."),
            )
            .order_by(audits.c.created_at, audits.c.id)
        ):
            item = {"action": action, "at": at.isoformat(), "packet": details["packet"]}
            if action == "handoff.reference":
                item["reference"] = unpack(
                    key, owner, "outcome:" + details["packet"], bytes.fromhex(details["sealed"])
                ).decode()
            history.append(item)
        expires = (
            c.scalar(select(approvals.c.expires_at).where(approvals.c.id == row["approval_id"]))
            if row["approval_id"]
            else None
        )
        blocking_reason = None
        if row["state"] in {"awaiting_approval", "approved", "handoff_started"}:
            if expires and expires <= datetime.now(UTC):
                blocking_reason = "Authorization expired."
            else:
                try:
                    lock(c, owner)
                    vacancy_lock(c, owner)
                    current(c, owner, key, row, doc)
                except HTTPException as error:
                    blocking_reason = str(error.detail)
        return {
            "packet": {
                "blocking_reason": blocking_reason,
                "approval_expires": expires.isoformat() if expires else None,
                **doc,
                "digest": row["digest"],
                "state": row["state"],
            },
            "history": history,
            "options": options,
            "capabilities": CAPABILITIES,
        }


def dispatch_adapter(provider: str, receipt: Json, *, simulate: bool = False) -> Json:
    """Local contract fixture for future adapters. No production implementation."""
    if provider != "synthetic" or not simulate or receipt.get("state") != "handoff_started":
        raise HTTPException(403, "Provider submission is disabled.")
    return {"packet": receipt["id"], "simulated": True, "submitted": False}


@router.get("/packets/{aid}/material")
def handoff_material(aid: UUID, request: Request, owner: Owner) -> Json:
    key = request.app.state.secret_key
    with tenant(request.app.state.db, owner) as c:
        lock(c, owner)
        vacancy_lock(c, owner)
        row = c.execute(select(packets).where(packets.c.id == aid)).mappings().first()
        if row is None:
            raise HTTPException(404, "Packet unavailable.")
        if row["state"] != "handoff_started":
            raise HTTPException(409, "Start an approved handoff to access its controls.")
        doc = payload(key, owner, row)
        if not c.scalar(
            select(approvals.c.id).where(
                approvals.c.id == row["approval_id"],
                approvals.c.status == "consumed",
                approvals.c.content_digest == row["digest"],
                approvals.c.expires_at > datetime.now(UTC),
            )
        ):
            raise HTTPException(409, "Handoff authorization expired. Reconcile the outcome.")
        current(c, owner, key, row, doc)
        return {
            k: doc[k]
            for k in (
                "package_id",
                "destination",
                "subject",
                "body",
                "answers",
                "channel",
                "hashes",
                "cover_letter",
            )
        }


@router.get("/clarifications")
def clarification_hooks(request: Request, owner: Owner) -> list[Json]:
    """Current durable inbox hooks for a later opt-in notification consumer."""
    with tenant(request.app.state.db, owner) as c:
        rows = c.execute(
            select(tasks.c.id, packets.c.job_id, packets.c.id)
            .select_from(
                tasks.join(packets, tasks.c.kind == ("clarification:" + cast(packets.c.id, String)))
            )
            .where(packets.c.state == "needs_clarification")
            .order_by(tasks.c.created_at)
        )
        return [
            {"event_id": str(task), "job_id": str(job), "packet_id": str(packet)}
            for task, job, packet in rows
        ]


@router.get("/packets/{aid}")
def historical_packet(aid: UUID, request: Request, owner: Owner) -> Json:
    with tenant(request.app.state.db, owner) as c:
        row = c.execute(select(packets).where(packets.c.id == aid)).mappings().first()
        if row is None:
            raise HTTPException(404, "Packet unavailable.")
        return {
            **payload(request.app.state.secret_key, owner, row),
            "state": row["state"],
            "digest": row["digest"],
        }
