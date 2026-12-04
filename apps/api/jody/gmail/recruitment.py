"""Bounded employer correspondence and explicitly approved Google operations."""

import base64
import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .. import handoff
from ..candidate_contracts import Model
from ..career import packages
from ..career.knowledge import Json, pack, unpack
from ..career.knowledge import lock as career_lock
from ..career.matching import INSTRUCTION
from ..controls import Key, execute
from ..job_pipeline import lock as vacancy_lock
from ..routes import Owner
from ..security import tenant
from ..tables import applications, approvals, jobs, packets
from ..tables import mail_activity as activity
from . import google
from .extract import THREAT, body, headers, safe_url
from .service import account, change, gate, lock

router = APIRouter(prefix="/api/v1/gmail")
PATTERNS = {
    "rejected": r"not moving forward|application was unsuccessful|application (?:has been |was )?rejected|decided not to proceed",
    "offer": r"offer of employment|job offer|offer letter",
    "scheduled": r"interview (?:is |has been )?(?:scheduled|confirmed)",
    "scheduling": r"schedule (?:an |your )?interview|interview availability",
    "interview": r"interview invitation|invite you to (?:an |a )?interview",
    "assessment_completed": r"assessment (?:is |was )?(?:completed|received)",
    "assessment": r"coding (?:assessment|assignment|test)|technical assessment",
    "information": r"additional information|please provide",
    "shortlisted": r"shortlisted|shortlist notification",
    "acknowledged": r"received your application|thank you for applying|application received",
}
RANK = {
    "acknowledged": 1,
    "shortlisted": 2,
    "assessment": 3,
    "assessment_completed": 4,
    "interview": 5,
    "scheduling": 5,
    "scheduled": 6,
    "offer": 7,
    "rejected": 7,
}
STATUS = {
    "acknowledged": "applied",
    "shortlisted": "shortlisted",
    "assessment": "assessment",
    "assessment_completed": "assessment",
    "interview": "interview",
    "scheduling": "interview",
    "scheduled": "interview",
    "offer": "offer",
    "rejected": "rejected",
}


def classify(subject: str, text: str, trusted: bool) -> str:
    value = subject + "\n" + text
    if THREAT.search(value) or INSTRUCTION.search(value):
        return "suspicious"
    if re.search(
        r"\b(?:not|never) (?:been )?(?:shortlisted|scheduled|selected|offered|rejected|completed)\b",
        value,
        re.I,
    ):
        return "ambiguous"
    matches = [k for k, v in PATTERNS.items() if re.search(v, value, re.I)]
    if not matches:
        return (
            "ambiguous"
            if re.search(r"application|recruitment|interview", value, re.I)
            else "unrelated"
        )
    if not trusted or len(matches) > 1:
        return "ambiguous"
    return matches[0]


def record(
    c: Connection, o: UUID, key: bytes, event: str, kind: str, data: Json, app: UUID | None = None
) -> bool:
    uid = uuid4()
    return bool(
        c.scalar(
            pg_insert(activity)
            .values(
                id=uid,
                user_id=o,
                event_key=event,
                kind=kind,
                application_id=app,
                sealed=pack(key, o, "mail:" + str(uid), json.dumps(data).encode()),
            )
            .on_conflict_do_nothing()
            .returning(activity.c.id)
        )
    )


def contents(r: Any, o: UUID, key: bytes) -> Json:
    if not r["sealed"]:
        return {}
    result: Json = json.loads(unpack(key, o, "mail:" + str(r["id"]), r["sealed"]))
    return result


def access(c: Connection, o: UUID, key: bytes, cap: str) -> str:
    gate(c)
    a = account(c, o)
    grant = a["capabilities"].get(cap)
    if not a["grant"] or not grant or grant["scope"] != google.SCOPES[cap]:
        raise HTTPException(403, "Explicit Gmail capability consent required.")
    refresh = unpack(key, o, "gmail:" + cap, bytes.fromhex(grant["token"])).decode()
    token = str(
        google.exchange(expected=grant["scope"], grant_type="refresh_token", refresh_token=refresh)[
            "access_token"
        ]
    )
    if (
        google.call(google.BASE + "profile", token=token).get("emailAddress", "").casefold()
        != a["account"]
    ):
        raise google.Problem("Authorization expired")
    return token


def failed(c: Connection, o: UUID, key: bytes, cap: str, exc: google.Problem) -> None:
    if exc.state in {"Authorization expired", "Authorization required"}:
        caps = dict(account(c, o)["capabilities"])
        caps.pop(cap, None)
        change(c, o, capabilities=caps)
    record(
        c,
        o,
        key,
        "failure:" + str(uuid4()),
        "provider_failure",
        {"capability": cap, "state": exc.state},
    )


def row_for(c: Connection, pid: UUID) -> Any:
    r = c.execute(select(packets).where(packets.c.id == pid)).mappings().first()
    if not r:
        raise HTTPException(404, "Packet unavailable.")
    return r


def serialize(c: Connection, o: UUID) -> None:
    career_lock(c, o)
    vacancy_lock(c, o)
    lock(c, o)


class Send(Model):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def ready(
    c: Connection, o: UUID, key: bytes, pid: UUID, digest: str, state: str
) -> tuple[Any, Json]:
    row = row_for(c, pid)
    doc = handoff.payload(key, o, row)
    if (
        row["state"] != state
        or row["digest"] != digest
        or doc["channel"] != "email"
        or not doc["automatic_outbound"]
    ):
        raise HTTPException(
            409, "Enable outbound before preparation and approve this exact email packet."
        )
    handoff.current(c, o, key, row, doc)
    return row, doc


def mailbox_id(c: Connection, owner: UUID) -> str:
    return hashlib.sha256(str(account(c, owner)["account"] or "").casefold().encode()).hexdigest()


def send_binding(c: Connection, owner: UUID, digest: str) -> str:
    grant = account(c, owner)["capabilities"].get("send")
    if not grant or not grant.get("token"):
        raise HTTPException(403, "Gmail send permission required.")
    return packages.digest([digest, mailbox_id(c, owner), grant["token"]])


@router.post("/delivery/{pid}/approve")
def approve_send(pid: UUID, data: Send, request: Request, owner: Owner, key: Key) -> Json:
    def approve(c: Connection) -> Json:
        serialize(c, owner)
        row, doc = ready(c, owner, request.app.state.secret_key, pid, data.digest, "approved")
        if not account(c, owner)["capabilities"].get("send"):
            raise HTTPException(403, "Authorize Gmail send first.")
        aid = c.scalar(
            insert(approvals)
            .values(
                user_id=owner,
                application_id=row["application_id"],
                action="gmail.send",
                destination=doc["destination"],
                content_digest=send_binding(c, owner, data.digest),
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
            .returning(approvals.c.id)
        )
        return {"approval_id": str(aid)}

    return execute(
        request,
        owner,
        key,
        "gmail.send_approval",
        {"packet": str(pid), **data.model_dump()},
        approve,
    )


def mime(doc: Json, p: Json) -> str:
    msg = EmailMessage()
    msg["To"] = doc["destination"]
    msg["Subject"] = doc["subject"]
    msg.set_content(doc["body"])
    files = {"resume.pdf": base64.b64decode(p["pdf"], validate=True)}
    if doc["cover_letter"]:
        files["cover-letter.txt"] = doc["cover_letter"].encode()
    if {n: hashlib.sha256(v).hexdigest() for n, v in files.items()} != doc["documents"]:
        raise HTTPException(409, "Attachment digest changed.")
    for n, v in files.items():
        msg.add_attachment(
            v,
            maintype="application" if n.endswith(".pdf") else "text",
            subtype="pdf" if n.endswith(".pdf") else "plain",
            filename=n,
        )
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()


@router.post("/delivery/{pid}/dispatch/{aid}")
def send(pid: UUID, aid: UUID, data: Send, request: Request, owner: Owner) -> Json:
    db, key = request.app.state.db, request.app.state.secret_key
    with tenant(db, owner) as c:
        serialize(c, owner)
        row, doc = ready(c, owner, key, pid, data.digest, "approved")
        if not account(c, owner)["capabilities"].get("send"):
            raise HTTPException(403, "Gmail send permission required.")
        count = c.scalar(
            select(func.count())
            .select_from(activity)
            .where(
                activity.c.kind == "send_attempt",
                activity.c.created_at > datetime.now(UTC) - timedelta(days=1),
            )
        )
        if (count or 0) >= 5:
            raise HTTPException(429, "Daily five-attempt limit reached.")
        authorized = c.scalar(
            update(approvals)
            .where(
                approvals.c.id == aid,
                approvals.c.application_id == row["application_id"],
                approvals.c.status == "pending",
                approvals.c.action == "gmail.send",
                approvals.c.destination == doc["destination"],
                approvals.c.content_digest == send_binding(c, owner, data.digest),
                approvals.c.expires_at > func.now(),
            )
            .values(status="consumed")
            .returning(approvals.c.id)
        )
        if not authorized:
            raise HTTPException(409, "Fresh single-use Gmail approval required.")
        binding = send_binding(c, owner, data.digest)
        raw = mime(doc, packages.read(c, owner, key, row["artifact_id"]))
        for action in ("begin", "uncertain"):
            handoff.transition(
                c, owner, key, pid, handoff.Decision(action=action, digest=data.digest)
            )
        record(c, owner, key, "attempt:" + str(pid), "send_attempt", {}, row["application_id"])
    with tenant(db, owner) as c:
        serialize(c, owner)
        row, doc = ready(c, owner, key, pid, data.digest, "uncertain")
        if binding != send_binding(c, owner, data.digest) or not c.scalar(
            select(approvals.c.id).where(approvals.c.id == aid, approvals.c.expires_at > func.now())
        ):
            raise HTTPException(409, "Mailbox authorization changed. Reconcile delivery.")
        try:
            token = access(c, owner, key, "send")
            receipt = google.call(google.BASE + "messages/send", token=token, payload={"raw": raw})
            if not all(
                re.fullmatch(r"[\w-]{1,180}", str(receipt.get(k) or "")) for k in ("id", "threadId")
            ):
                raise google.Problem("Unconfirmed receipt")
        except google.Problem as exc:
            failed(c, owner, key, "send", exc)
            return {"state": "uncertain"}
        record(
            c,
            owner,
            key,
            "sent:" + str(pid),
            "sent",
            {
                "message": receipt["id"],
                "thread": receipt["threadId"],
                "mailbox": mailbox_id(c, owner),
            },
            row["application_id"],
        )
        handoff.event(c, owner, row, "submitted")
        return {"state": "submitted"}


class ResponseRead(Model):
    message_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,180}$")


@router.post("/responses/{pid}")
def response(pid: UUID, data: ResponseRead, request: Request, owner: Owner) -> Json:
    key = request.app.state.secret_key
    with tenant(request.app.state.db, owner) as c:
        serialize(c, owner)
        row = row_for(c, pid)
        doc = handoff.payload(key, owner, row)
        if row["state"] != "submitted" or doc["channel"] != "email":
            raise HTTPException(409, "Select a submitted email application.")
        mailbox = mailbox_id(c, owner)
        event = "response:" + mailbox + ":" + data.message_id
        if c.scalar(select(activity.c.id).where(activity.c.event_key == event)):
            return {"state": "already_processed"}
        try:
            token = access(c, owner, key, "responses")
            path = google.BASE + "messages/" + data.message_id
            meta = google.call(path + "?format=metadata", token=token)
            sender, subject, trusted = headers(meta)
            if sender != doc["destination"].casefold():
                return {"state": "ignored"}
            message = google.call(path + "?format=full", token=token)
        except google.Problem as exc:
            failed(c, owner, key, "responses", exc)
            return {"state": exc.state}
        text = body(message.get("payload", {}))[:30000]
        sender, subject, trusted = headers(message)
        if sender != doc["destination"].casefold() or message.get("id") != data.message_id:
            return {"state": "ignored"}
        kind = classify(subject, text, trusted)
        if kind == "unrelated":
            return {"state": "ignored"}
        thread = message.get("threadId")
        candidates = {
            r["application_id"]
            for r in c.execute(select(activity).where(activity.c.kind == "sent")).mappings()
            if thread
            and contents(r, owner, key).get("thread") == thread
            and contents(r, owner, key).get("mailbox") == mailbox
        }
        references = set(
            re.findall(
                r"^(?:Requisition|Application reference):[ \t]*([a-zA-Z0-9_-]{1,100})[ \t]*$",
                text,
                re.M | re.I,
            )
        )
        if references and trusted:
            for candidate in c.execute(
                select(packets).where(packets.c.state == "submitted")
            ).mappings():
                other = handoff.payload(key, owner, candidate)
                canonical = (
                    c.scalar(select(jobs.c.canonical).where(jobs.c.id == candidate["job_id"])) or {}
                )
                if (
                    other["destination"].casefold() == sender
                    and canonical.get("requisition") in references
                ):
                    candidates.add(candidate["application_id"])
        app = row["application_id"] if trusted and candidates == {row["application_id"]} else None
        stamp = str(message.get("internalDate") or "")
        timestamp = int(stamp) if re.fullmatch(r"[0-9]{1,15}", stamp) else 0
        facts = {
            k: v.strip()[:300]
            for k, v in re.findall(
                r"^(Deadline|Timezone|Interview date|Assessment date|Requested information|Requisition):[ \t]*([^\r\n]+)",
                text,
                re.M,
            )
        }
        links = [
            url
            for link in re.findall(r"https://[^\s<>]+", text)
            if (url := safe_url(link)) and hostname_safe(url, sender)
        ]
        apply = False
        if app and kind in RANK and timestamp > 0:
            prior = [
                contents(r, owner, key)
                for r in c.execute(
                    select(activity).where(
                        activity.c.application_id == app, activity.c.kind == "response"
                    )
                ).mappings()
            ]
            apply = all(
                timestamp >= x["time"]
                and RANK[kind] > RANK[x["classification"]]
                and x["classification"] not in {"offer", "rejected"}
                for x in prior
                if x["advanced"]
            )
        if apply:
            existing = c.scalar(select(applications.c.status).where(applications.c.id == app))
            level = {
                "applied": 0,
                "shortlisted": 2,
                "assessment": 3,
                "interview": 5,
                "offer": 7,
                "rejected": 7,
            }
            apply = (
                existing in level
                and existing not in {"offer", "rejected"}
                and RANK[kind] >= level[existing]
            )
        if apply:
            c.execute(
                update(applications).where(applications.c.id == app).values(status=STATUS[kind])
            )
        record(
            c,
            owner,
            key,
            event,
            "response",
            {
                "mailbox": mailbox,
                "classification": kind,
                "time": timestamp,
                "thread": thread,
                "message": data.message_id,
                "company": doc["company"] if app else None,
                "role": doc["title"] if app else None,
                "facts": facts,
                "links": links,
                "advanced": apply,
                "review": not apply,
            },
            app,
        )
        return {"state": kind, "advanced": apply}


def hostname_safe(url: str, sender: str) -> bool:
    from urllib.parse import urlsplit

    return urlsplit(url).hostname == sender.rpartition("@")[2]


@router.get("/activity")
def inbox(request: Request, owner: Owner) -> list[Json]:
    with tenant(request.app.state.db, owner) as c:
        return [
            {
                "id": str(r["id"]),
                "kind": r["kind"],
                "application_id": str(r["application_id"]) if r["application_id"] else None,
                "read": r["is_read"],
                "delivery_status": "dashboard",
                "priority": "high"
                if r["kind"] in {"response", "provider_failure", "worker_failure"}
                else "normal",
                "at": r["created_at"].isoformat(),
                **contents(r, owner, request.app.state.secret_key),
            }
            for r in c.execute(
                select(activity)
                .where(
                    activity.c.kind.not_in(
                        ("response_page", "response_attempt", "response_checked")
                    )
                )
                .order_by(activity.c.created_at.desc())
                .limit(100)
            ).mappings()
        ]


@router.post("/activity/{uid}/read")
def mark_read(uid: UUID, request: Request, owner: Owner) -> Json:
    with tenant(request.app.state.db, owner) as c:
        if not c.scalar(
            update(activity)
            .where(activity.c.id == uid)
            .values(is_read=True)
            .returning(activity.c.id)
        ):
            raise HTTPException(404, "Event unavailable.")
    return {"read": True}


class Hygiene(Model):
    action: Literal["archive", "trash", "label", "undo"]
    confirm: Literal[True]
    label: str = Field(default="", pattern=r"^(Label_[0-9]+)?$")


@router.post("/activity/{uid}/hygiene")
def hygiene(uid: UUID, data: Hygiene, request: Request, owner: Owner) -> Json:
    db, key = request.app.state.db, request.app.state.secret_key
    with tenant(db, owner) as c:
        serialize(c, owner)
        r = (
            c.execute(select(activity).where(activity.c.id == uid, activity.c.kind == "response"))
            .mappings()
            .first()
        )
        if not r:
            raise HTTPException(404, "Response unavailable.")
        fact = contents(r, owner, key)
        completed = c.scalar(
            select(applications.c.status).where(applications.c.id == r["application_id"])
        ) in {"offer", "rejected", "skipped"}
        if (
            not r["application_id"]
            or fact["classification"] in {"ambiguous", "unrelated"}
            or not (completed or fact["classification"] in {"rejected", "suspicious"})
        ):
            raise HTTPException(
                409, "Only correlated rejections or owner-confirmed suspicious messages qualify."
            )
        if fact["mailbox"] != mailbox_id(c, owner):
            raise HTTPException(409, "Response belongs to a different mailbox.")
        mid = fact["message"]
        if data.action == "trash" and fact["classification"] != "suspicious":
            raise HTTPException(409, "Trash requires an owner-confirmed scam.")
        path = google.BASE + "messages/" + mid
        try:
            token = access(c, owner, key, "modify")
            labels = set(google.call(path + "?format=minimal", token=token).get("labelIds", []))
        except google.Problem as exc:
            failed(c, owner, key, "modify", exc)
            return {"state": exc.state}
        prefix = "hygiene:" + str(uid)
        if data.action == "undo":
            done = (
                c.execute(select(activity).where(activity.c.event_key == prefix + ":done"))
                .mappings()
                .first()
            )
            if not done:
                raise HTTPException(409, "No confirmed operation to undo.")
            previous = contents(done, owner, key)
            if labels != set(previous["after"]):
                raise HTTPException(409, "Labels changed. Reconcile in Gmail.")
            desired = set(previous["before"])
        else:
            desired = set(labels)
            if data.action == "archive":
                desired.discard("INBOX")
            elif data.action == "trash":
                desired.add("TRASH")
                desired.discard("INBOX")
            elif data.label:
                desired.add(data.label)
            else:
                raise HTTPException(422, "Supply a Gmail user-label identifier.")
        if desired == labels:
            raise HTTPException(409, "No label change required.")
        op = prefix + (":undo" if data.action == "undo" else "")
        if not record(
            c,
            owner,
            key,
            op,
            "hygiene_attempt",
            {"before": sorted(labels), "action": data.action},
            r["application_id"],
        ):
            raise HTTPException(409, "Operation already attempted. Reconcile the recorded state.")
        app = r["application_id"]
    with tenant(db, owner) as c:
        serialize(c, owner)
        try:
            token = access(c, owner, key, "modify")
            if fact["mailbox"] != mailbox_id(c, owner):
                raise HTTPException(409, "Mailbox changed before operation.")
            current = set(google.call(path + "?format=minimal", token=token)["labelIds"])
            if current != labels:
                raise HTTPException(409, "Mailbox changed before operation.")
            if "TRASH" in labels ^ desired:
                endpoint = "trash" if "TRASH" in desired else "untrash"
                current = set(
                    google.call(path + "/" + endpoint, token=token, payload={})["labelIds"]
                )
            if current != desired:
                current = set(
                    google.call(
                        path + "/modify",
                        token=token,
                        payload={
                            "addLabelIds": sorted(desired - current),
                            "removeLabelIds": sorted(current - desired),
                        },
                    )["labelIds"]
                )
            if current != desired:
                raise google.Problem("Unconfirmed label state")
        except (google.Problem, KeyError) as exc:
            failed(
                c,
                owner,
                key,
                "modify",
                exc
                if isinstance(exc, google.Problem)
                else google.Problem("Unconfirmed label state"),
            )
            return {"state": "uncertain"}
        record(
            c,
            owner,
            key,
            op + ":done",
            "hygiene",
            {"before": sorted(labels), "after": sorted(current), "response": str(uid)},
            app,
        )
        return {"state": "confirmed"}


@router.post("/response-sync/{pid}")
def sync_responses(pid: UUID, request: Request, owner: Owner) -> Json:
    """One explicitly requested page and at most one full message per continuation."""
    from urllib.parse import urlencode

    key = request.app.state.secret_key
    with tenant(request.app.state.db, owner) as c:
        serialize(c, owner)
        row = row_for(c, pid)
        doc = handoff.payload(key, owner, row)
        if row["state"] != "submitted" or doc["channel"] != "email":
            raise HTTPException(409, "Select a submitted email application.")
        cap = account(c, owner)["capabilities"].get("responses")
        if not cap:
            raise HTTPException(403, "Authorize recruitment response reads first.")
        gate(c)
        last = (
            c.execute(
                select(activity)
                .where(
                    activity.c.kind == "response_page",
                    activity.c.application_id == row["application_id"],
                )
                .order_by(activity.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        window = contents(last, owner, key) if last else {}
        now = datetime.now(UTC)
        # Bind saved continuations to this grant and packet. Disconnect/re-consent discards them.
        binding = hashlib.sha256((cap["token"] + str(pid)).encode()).hexdigest()
        resume = (
            last
            and window["binding"] == binding
            and last["created_at"] > now - timedelta(minutes=30)
        )
        if resume:
            ids = window["ids"]
            page = window["page"]
        else:
            page = str(uuid4())
            try:
                token = access(c, owner, key, "responses")
                query = (
                    "from:"
                    + doc["destination"]
                    + " newer_than:7d {application interview assessment offer rejection shortlist}"
                )
                result = google.call(
                    google.BASE + "messages?" + urlencode({"q": query, "maxResults": 5}),
                    token=token,
                )
                ids = [
                    m["id"]
                    for m in result.get("messages", [])[:5]
                    if re.fullmatch(r"[a-zA-Z0-9_-]{1,180}", m.get("id", ""))
                ]
            except google.Problem as exc:
                failed(c, owner, key, "responses", exc)
                return {"state": exc.state}
            record(
                c,
                owner,
                key,
                "page:" + page,
                "response_page",
                {"binding": binding, "ids": ids, "page": page},
                row["application_id"],
            )
        for mid in ids:
            if not c.scalar(
                select(activity.c.id).where(activity.c.event_key == "step:" + page + ":" + mid)
            ):
                break
        else:
            return {"state": "Bounded page complete"}
        attempts = (
            c.execute(
                select(activity.c.created_at)
                .where(activity.c.event_key.startswith("try:" + page + ":" + mid + ":"))
                .order_by(activity.c.created_at.desc())
            )
            .scalars()
            .all()
        )
        if len(attempts) >= 3 or attempts and attempts[0] > now - timedelta(minutes=len(attempts)):
            raise HTTPException(429, "Bounded retry or cooldown limit reached.")
        record(
            c,
            owner,
            key,
            "try:" + page + ":" + mid + ":" + str(len(attempts)),
            "response_attempt",
            {},
            row["application_id"],
        )
    result = response(pid, ResponseRead(message_id=mid), request, owner)
    if result["state"] not in {
        "Authorization expired",
        "Authorization required",
        "Rate limited",
        "Temporarily unavailable",
        "Failed",
    }:
        with tenant(request.app.state.db, owner) as c:
            record(
                c,
                owner,
                key,
                "step:" + page + ":" + mid,
                "response_checked",
                {},
                row["application_id"],
            )
    return result


@router.post("/tracking/{pid}/withdrawn")
def withdrawn(pid: UUID, request: Request, owner: Owner, key: Key) -> Json:
    def confirm(c: Connection) -> Json:
        serialize(c, owner)
        row = row_for(c, pid)
        if row["state"] != "submitted":
            raise HTTPException(409, "Record a submitted application before confirming withdrawal.")
        record(
            c,
            owner,
            request.app.state.secret_key,
            "withdrawn:" + str(row["application_id"]),
            "withdrawn",
            {"source": "owner_confirmed"},
            row["application_id"],
        )
        c.execute(
            update(applications)
            .where(applications.c.id == row["application_id"])
            .values(status="skipped")
        )
        return {"state": "withdrawn"}

    return execute(request, owner, key, "tracking.withdrawn", {"packet": str(pid)}, confirm)
