"""Operator bot and shared channel commands. Telegram transport is backend-only."""

import hmac
import json
import os
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request as ProviderRequest
from urllib.request import build_opener
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import Field
from sqlalchemy import Connection, func, select, update

from .candidate_contracts import Model
from .career.knowledge import Json
from .channel_intake import ALIASES, Share, answer, pause, share
from .config import private_preview
from .controls import Key, execute
from .gmail.recruitment import contents, record
from .job_pipeline import dispatch
from .provider_check import NoRedirect
from .routes import Owner
from .security import PRIVATE_OWNER, audit, digest, tenant
from .tables import mail_activity as activity
from .tables import profiles

router = APIRouter(prefix="/api/v1/channels")


def token() -> str:
    t = os.getenv("JODY_TELEGRAM_BOT_TOKEN", "")
    if not re.fullmatch(r"[0-9]+:[\w-]+", t):
        raise HTTPException(503, "Configure the backend Telegram bot credential.")
    return t


def api(method: str, params: Json) -> Any:
    if method not in {"getMe", "sendMessage", "getUpdates"}:
        raise HTTPException(403, "Unavailable Telegram operation.")
    req = ProviderRequest(
        "https://api.telegram.org/bot" + token() + "/" + method,
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=6) as r:
            obj = json.loads(r.read(256001))
            if obj.get("ok") is not True:
                raise ValueError
            return obj["result"]
    except (OSError, ValueError, KeyError):
        raise HTTPException(
            503, "Telegram unavailable. Check bot authorization and transport mode."
        ) from None


def operator(o: UUID) -> None:
    if o != PRIVATE_OWNER or private_preview():
        raise HTTPException(403, "Bot requires the authorized private operator runtime.")


def config(c: Connection, o: UUID) -> Json:
    return dict(
        c.execute(
            select(profiles.c.telegram_config).where(profiles.c.user_id == o).with_for_update()
        ).scalar_one()
    )


def persist(c: Connection, o: UUID, cfg: Json) -> None:
    c.execute(
        update(profiles)
        .where(profiles.c.user_id == o)
        .values(telegram_config=cfg, telegram_chat_id=cfg.get("chat"))
    )


def bound(cfg: Json) -> None:
    if cfg.get("fingerprint") != digest(token()) or not cfg.get("verified"):
        raise HTTPException(403, "Verify bot identity again.")


@router.get("/telegram")
def state(request: Request, owner: Owner) -> Json:
    with tenant(request.app.state.db, owner) as c:
        cfg = config(c, owner)
    valid = bool(
        cfg.get("verified")
        and cfg.get("fingerprint") == digest(os.getenv("JODY_TELEGRAM_BOT_TOKEN", ""))
    )
    status = (
        "Disabled"
        if owner != PRIVATE_OWNER or private_preview()
        else "Failed"
        if cfg.get("failure")
        else "Expired"
        if cfg.get("verified") and not valid
        else "Connected and verified"
        if valid and cfg.get("chat")
        else "Connecting"
        if cfg.get("expires", 0) > time.time()
        else "Authorization required"
        if valid
        else "Disconnected"
    )
    return {
        "state": status,
        "verified_at": cfg.get("verified"),
        "bot": cfg.get("name"),
        "notifications": cfg.get("notifications", False),
        "capabilities": ["private commands", "owner-shared intake"]
        if status == "Connected and verified"
        else [],
        "quiet_start": cfg.get("start", 22),
        "quiet_end": cfg.get("end", 7),
    }


@router.post("/telegram/verify")
def verify(request: Request, owner: Owner) -> Json:
    operator(owner)
    with tenant(request.app.state.db, owner) as c:
        cfg = config(c, owner)
        try:
            me = api("getMe", {})
            if me.get("is_bot") is not True or not me.get("id"):
                raise HTTPException(409, "Bot identity unavailable.")
        except HTTPException:
            persist(c, owner, {"failure": True})
            return {"state": "Failed"}
        if cfg.get("fingerprint") != digest(token()):
            cfg = {}
        cfg.update(
            bot=me["id"],
            name=me.get("username"),
            verified=datetime.now(UTC).isoformat(),
            fingerprint=digest(token()),
            failure=False,
        )
        persist(c, owner, cfg)
        audit(c, owner, "telegram.verified")
    return {"bot": cfg["name"]}


@router.post("/telegram/pair")
def pair(request: Request, owner: Owner) -> Json:
    operator(owner)
    with tenant(request.app.state.db, owner) as c:
        cfg = config(c, owner)
        bound(cfg)
        if cfg.get("chat"):
            raise HTTPException(409, "Disconnect the paired chat first.")
        code = secrets.token_urlsafe(24)
        cfg.update(code=digest(code), expires=time.time() + 300)
        persist(c, owner, cfg)
        audit(c, owner, "telegram.pairing")
    return {"command": "/start " + code, "expires_in": 300}


@router.delete("/telegram")
def unlink(request: Request, owner: Owner) -> Json:
    operator(owner)
    with tenant(request.app.state.db, owner) as c:
        config(c, owner)
        persist(c, owner, {})
        audit(c, owner, "telegram.revoked")
    return {"state": "Disconnected"}


class Prefs(Model):
    enabled: bool
    start: int = Field(ge=0, le=23)
    end: int = Field(ge=0, le=23)


@router.put("/telegram/preferences")
def preferences(b: Prefs, request: Request, owner: Owner) -> Json:
    operator(owner)
    with tenant(request.app.state.db, owner) as c:
        cfg = config(c, owner)
        bound(cfg)
        if not cfg.get("chat"):
            raise HTTPException(409, "Pair a private chat first.")
        if b.enabled and not cfg.get("notifications"):
            cfg["opted_at"] = datetime.now(UTC).isoformat()
        cfg.update(notifications=b.enabled, start=b.start, end=b.end)
        persist(c, owner, cfg)
    return {"saved": True}


@router.post("/share")
def shared(b: Share, request: Request, owner: Owner, key: Key) -> Json:
    return execute(
        request,
        owner,
        key,
        "channel.shared",
        b.model_dump(),
        lambda c: share(c, owner, request.app.state.secret_key, b),
    )


class Query(Model):
    text: str = Field(min_length=1, max_length=4000)
    confirm: bool = False


@router.post("/command")
def command(b: Query, request: Request, owner: Owner) -> Json:
    cmd = ALIASES.get(b.text.lower().strip(" ?.\n"), b.text.lower().strip())
    with tenant(request.app.state.db, owner) as c:
        if cmd in {"/pause", "/resume"}:
            if not b.confirm:
                raise HTTPException(409, "Confirm the requested control.")
            pause(c, owner, cmd == "/pause")
            cmd = "/status"
        return {"answer": answer(c, owner, request.app.state.secret_key, cmd)}


def handle(request: Request, u: Json) -> Json:
    o = PRIVATE_OWNER
    operator(o)
    msg = u.get("message") or {}
    if not isinstance(msg, dict):
        raise HTTPException(422, "Invalid message.")
    uid = u.get("update_id")
    chat = msg.get("chat", {})
    sender = msg.get("from", {})
    if not isinstance(chat, dict) or not isinstance(sender, dict):
        raise HTTPException(422, "Invalid sender.")
    cid = chat.get("id")
    text = msg.get("text") or ""
    if type(uid) is not int or uid < 0:
        raise HTTPException(422, "Invalid update identity.")
    with tenant(request.app.state.db, o) as c:
        cfg = config(c, o)
        bound(cfg)
        if uid <= cfg.get("offset", -1):
            return {"state": "replayed"}
        cfg["offset"] = uid
        persist(c, o, cfg)
        stamp = msg.get("date")
        if (
            type(cid) is not int
            or cid <= 0
            or cid != sender.get("id")
            or sender.get("is_bot")
            or chat.get("type") != "private"
            or type(stamp) is not int
            or not -30 <= time.time() - stamp <= 300
            or not isinstance(text, str)
            or len(text) > 16000
        ):
            return {"state": "ignored"}
        forwarded = any(
            k in msg
            for k in (
                "forward_origin",
                "forward_date",
                "forward_from",
                "forward_sender_name",
                "via_bot",
            )
        )
        if not cfg.get("chat"):
            if (
                forwarded
                or not text.startswith("/start ")
                or cfg.get("expires", 0) <= time.time()
                or not hmac.compare_digest(cfg.get("code", ""), digest(text[7:].strip()))
            ):
                return {"state": "unpaired"}
            cfg.update(chat=cid, epoch=secrets.token_hex(16))
            cfg.pop("code", None)
            cfg.pop("expires", None)
            reply = "Private account paired. Use /help."
        elif cid != cfg["chat"]:
            return {"state": "unpaired"}
        elif forwarded or text.startswith("/share "):
            if not forwarded and not text[7:].strip():
                return {"state": "ignored"}
            try:
                with c.begin_nested():
                    result = share(
                        c,
                        o,
                        request.app.state.secret_key,
                        Share(
                            source="telegram", text=text if forwarded else text[7:], authorized=True
                        ),
                    )
            except HTTPException as exc:
                if exc.status_code in {403, 409, 422}:
                    return {"state": "ignored"}
                raise
            reply = f"Saved {len(result['opportunities'])} vacancy sightings for review."
        elif text.startswith("/confirm "):
            if cfg.get("until", 0) <= time.time() or not hmac.compare_digest(
                cfg.get("nonce", ""), digest(text[9:].strip())
            ):
                return {"state": "expired"}
            action = cfg.pop("action")
            cfg.pop("nonce")
            cfg.pop("until")
            if action == "/disconnect":
                persist(c, o, {})
                audit(c, o, "telegram.revoked")
                return {"state": "disconnected"}
            pause(c, o, action == "/pause")
            reply = answer(c, o, request.app.state.secret_key, "/status")
        else:
            cmd = ALIASES.get(text.lower().strip(" ?.\n"), text.lower().strip())
            if cmd == "/settings":
                reply = (
                    "Notifications "
                    + ("enabled" if cfg.get("notifications") else "disabled")
                    + f". Quiet hours UTC {cfg.get('start', 22)}–{cfg.get('end', 7)}."
                )
            elif cmd in {"/pause", "/resume", "/disconnect"}:
                nonce = secrets.token_urlsafe(12)
                cfg.update(action=cmd, nonce=digest(nonce), until=time.time() + 90)
                reply = f"Confirm {cmd} within 90 seconds: /confirm {nonce}"
            else:
                try:
                    reply = answer(c, o, request.app.state.secret_key, cmd)
                except HTTPException as exc:
                    if exc.status_code == 422:
                        return {"state": "ignored"}
                    raise
        persist(c, o, cfg)
        epoch = cfg["epoch"]
    return deliver(request, epoch, "reply:" + str(uid), reply, False)


def deliver(request: Request, epoch: str, event: str, text: str, notification: bool) -> Json:
    o = PRIVATE_OWNER
    db = request.app.state.db
    key = request.app.state.secret_key
    with tenant(db, o) as c:
        cfg = config(c, o)
        bound(cfg)
        if cfg.get("epoch") != epoch or not cfg.get("chat"):
            return {"state": "revoked"}
        if notification and (not cfg.get("notifications") or not dispatch(c) or quiet(cfg)):
            return {"state": "deferred"}
        now = datetime.now(UTC)
        recent = c.scalar(
            select(func.count())
            .select_from(activity)
            .where(
                activity.c.kind == "telegram_attempt",
                activity.c.created_at > now - timedelta(minutes=1),
            )
        )
        if (recent or 0) >= 12:
            return {"state": "rate_limited"}
        if not record(
            c, o, key, "tg:" + epoch + event, "telegram_attempt", {"status": "uncertain"}
        ):
            return {"state": "already_attempted"}
    with tenant(db, o) as c:
        cfg = config(c, o)
        bound(cfg)
        if (
            cfg.get("epoch") != epoch
            or notification
            and (not cfg.get("notifications") or quiet(cfg) or not dispatch(c))
        ):
            return {"state": "revoked"}
        try:
            sent = api(
                "sendMessage",
                {
                    "chat_id": cfg["chat"],
                    "text": text[:3000],
                    "link_preview_options": {"is_disabled": True},
                },
            )
        except HTTPException:
            return {"state": "uncertain"}
        if (
            not isinstance(sent, dict)
            or not sent.get("message_id")
            or sent.get("chat", {}).get("id") != cfg["chat"]
        ):
            return {"state": "uncertain"}
        record(
            c,
            o,
            key,
            "ack:" + epoch + event,
            "telegram_receipt",
            {"status": "confirmed", "provider_message": sent["message_id"]},
        )
    return {"state": "confirmed"}


def quiet(cfg: Json) -> bool:
    hour = datetime.now(UTC).hour
    s, e = int(cfg.get("start", 22)), int(cfg.get("end", 7))
    return s <= hour < e if s <= e else hour >= s or hour < e


@router.post("/telegram/webhook")
def webhook(
    u: dict[str, Any], request: Request, x_telegram_bot_api_secret_token: str = Header(default="")
) -> Json:
    secret = os.getenv("JODY_TELEGRAM_WEBHOOK_SECRET", "")
    if len(secret) < 32 or not hmac.compare_digest(
        secret.encode(), x_telegram_bot_api_secret_token.encode()
    ):
        raise HTTPException(401, "Webhook authentication required.")
    return handle(request, u)


@router.post("/telegram/poll")
def poll(request: Request, owner: Owner) -> Json:
    operator(owner)
    with tenant(request.app.state.db, owner) as c:
        cfg = config(c, owner)
        bound(cfg)
        updates = api(
            "getUpdates",
            {
                "offset": cfg.get("offset", -1) + 1,
                "limit": 5,
                "timeout": 0,
                "allowed_updates": ["message"],
            },
        )
    states = []
    for u in updates[:5]:
        try:
            states.append(handle(request, u)["state"])
        except HTTPException as e:
            if e.status_code not in {403, 422}:
                raise
            # Advance past rejected untrusted text without saving it.
            with tenant(request.app.state.db, owner) as c:
                cfg = config(c, owner)
                cfg["offset"] = max(cfg.get("offset", -1), u["update_id"])
                persist(c, owner, cfg)
            states.append("ignored")
    return {"updates": states}


@router.post("/telegram/notify")
def notify(request: Request, owner: Owner) -> Json:
    operator(owner)
    with tenant(request.app.state.db, owner) as c:
        cfg = config(c, owner)
        bound(cfg)
        if not cfg.get("chat") or not cfg.get("notifications"):
            raise HTTPException(403, "Pair and opt in first.")
        epoch = cfg["epoch"]
        from sqlalchemy import String, cast

        sent = activity.alias("sent")
        row = (
            c.execute(
                select(activity)
                .where(
                    activity.c.created_at >= datetime.fromisoformat(cfg["opted_at"]),
                    activity.c.kind.in_(
                        [
                            "opportunity",
                            "suspicious_opportunity",
                            "clarification",
                            "approval",
                            "response",
                            "provider_failure",
                            "provider_disconnected",
                            "worker_failure",
                        ]
                    ),
                    ~select(sent.c.id)
                    .where(sent.c.event_key == ("tg:" + epoch + cast(activity.c.id, String)))
                    .exists(),
                )
                .order_by(activity.c.created_at)
                .limit(1)
            )
            .mappings()
            .first()
        )
        if row:
            kind = contents(row, owner, request.app.state.secret_key).get(
                "classification", row["kind"]
            )
            text = f"JODY: {kind}. Review the details in your authenticated workspace."
            event = str(row["id"])
        else:
            event = "daily:" + datetime.now(UTC).date().isoformat()
            text = answer(c, owner, request.app.state.secret_key, "/today")
    origin = os.environ.get("JODY_WORKSPACE_ORIGIN", "")
    if re.fullmatch(r"https://[a-zA-Z0-9.-]+", origin) and urlsplit(origin).hostname:
        text += "\n" + origin + "/workspace"
    return deliver(request, epoch, event, text, True)
