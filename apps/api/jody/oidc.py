"""Google identity only. Browser-bound PKCE and nonce are independent of Gmail grants."""

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID, uuid4

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import Connection, delete, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .candidate_contracts import Model
from .config import google_login, web_origin
from .contracts import SessionToken
from .gmail import google
from .routes import Owner, session_digest
from .security import audit, digest, tenant
from .tables import commands, identities, sessions

identity_api = APIRouter()
jwks = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=5)


def denied() -> HTTPException:
    return HTTPException(401, "Google sign-in expired or unavailable for this account.")


def cipher(request: Request) -> Fernet:
    key = hmac.digest(request.app.state.secret_key, b"jody:login-state:v1", "sha256")
    return Fernet(base64.urlsafe_b64encode(key))


@identity_api.post("/auth/google/start")
def begin(request: Request) -> dict[str, str]:
    if not google_login() or not google.configured():
        raise HTTPException(503, "Google sign-in is unavailable.")
    state, nonce, verifier = [secrets.token_urlsafe(32) for _ in range(3)]
    redirect_uri = web_origin() + "/auth/google/callback"
    material = json.dumps([state, nonce, verifier, redirect_uri]).encode()
    params = dict(
        client_id=os.environ["JODY_GOOGLE_CLIENT_ID"],
        redirect_uri=redirect_uri,
        response_type="code",
        scope="openid email",
        state=state,
        nonce=nonce,
        code_challenge_method="S256",
        code_challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("="),
    )
    return {
        "url": google.AUTH + "?" + urlencode(params),
        "ceremony": cipher(request).encrypt(material).decode(),
    }


class Callback(Model):
    state: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=4096)
    ceremony: str = Field(min_length=1, max_length=4096)


def claims(token: str, nonce: str) -> tuple[str, str]:
    client = os.environ["JODY_GOOGLE_CLIENT_ID"]
    try:
        key = jwks.get_signing_key_from_jwt(token).key
        data = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=client,
            issuer=["https://accounts.google.com", "accounts.google.com"],
            options={
                "require": ["sub", "exp", "iat", "iss", "aud", "nonce", "email", "email_verified"]
            },
        )
        if (
            data["email_verified"] is not True
            or not hmac.compare_digest(nonce, data["nonce"])
            or data.get("azp", client) != client
            or isinstance(data["aud"], list)
            and len(data["aud"]) > 1
            and "azp" not in data
            or not isinstance(data["email"], str)
            or not 0 < len(data["sub"]) <= 255
        ):
            raise denied()
        return data["sub"], data["email"].strip().lower()
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise denied() from None


def issue(c: Connection, owner: UUID, device: UUID, until: datetime) -> SessionToken:
    now = datetime.now(UTC)
    seconds = min(7 * 86400, int((until - now).total_seconds()))
    if seconds <= 0:
        raise denied()
    token = secrets.token_urlsafe(32)
    c.execute(
        insert(sessions).values(
            user_id=owner,
            device_id=device,
            digest=digest(token),
            renew_until=until,
            expires_at=now + timedelta(seconds=seconds),
        )
    )
    return SessionToken(token=token, max_age=seconds)


@identity_api.post("/auth/google/callback")
def finish(b: Callback, request: Request) -> SessionToken:
    if not google_login() or not google.configured():
        raise denied()
    try:
        state, nonce, verifier, uri = json.loads(
            cipher(request).decrypt(b.ceremony.encode(), ttl=300)
        )
        if uri != web_origin() + "/auth/google/callback" or not hmac.compare_digest(
            state.encode(), b.state.encode()
        ):
            raise denied()
        result = google.call(
            google.TOKEN,
            form=dict(
                client_id=os.environ["JODY_GOOGLE_CLIENT_ID"],
                client_secret=os.environ["JODY_GOOGLE_CLIENT_SECRET"],
                code=b.code,
                grant_type="authorization_code",
                code_verifier=verifier,
                redirect_uri=uri,
            ),
        )
        sub, email = claims(result["id_token"], nonce)
    except (InvalidToken, ValueError, KeyError, google.Problem):
        raise denied() from None
    db = request.app.state.db
    with db.connect() as conn:
        owner = conn.scalar(
            text("SELECT jody_login_target(:sub,:email)"), dict(sub=sub, email=email)
        )
    if not owner:
        raise denied()
    with tenant(db, owner) as c:
        row = c.execute(select(identities).with_for_update()).mappings().one_or_none()
        if not row or (
            row["subject"] != sub
            and (
                row["subject"] is not None
                or row["invite_email"] != email
                or row["invite_until"] <= datetime.now(UTC)
            )
        ):
            raise denied()
        claim = c.scalar(
            pg_insert(commands)
            .values(
                user_id=owner,
                key=UUID(digest(state)[:32]),
                request_digest=digest(state),
                response={},
            )
            .on_conflict_do_nothing()
            .returning(commands.c.key)
        )
        if not claim:
            raise denied()
        c.execute(update(identities).where(identities.c.user_id == owner).values(subject=sub))
        audit(c, owner, "identity.login")
        return issue(c, owner, uuid4(), datetime.now(UTC) + timedelta(days=30))


@identity_api.post("/api/v1/session/renew")
def renew(
    request: Request, owner: Owner, token: Annotated[str, Depends(session_digest)]
) -> SessionToken:
    with tenant(request.app.state.db, owner) as c:
        row = c.execute(
            delete(sessions)
            .where(sessions.c.digest == token, sessions.c.expires_at > func.now())
            .returning(sessions.c.device_id, sessions.c.renew_until)
        ).first()
        if not row or not row.renew_until:
            raise denied()
        audit(c, owner, "session.rotated")
        return issue(c, owner, row.device_id, row.renew_until)


@identity_api.get("/api/v1/session/devices")
def devices(request: Request, owner: Owner) -> list[dict[str, str]]:
    with tenant(request.app.state.db, owner) as c:
        return [
            {"id": str(r.device_id), "expires": r.expires_at.isoformat()}
            for r in c.execute(
                select(sessions.c.device_id, sessions.c.expires_at).where(
                    sessions.c.expires_at > func.now()
                )
            )
        ]


@identity_api.delete("/api/v1/session/devices/{device}", status_code=204)
def revoke(device: UUID, request: Request, owner: Owner) -> None:
    with tenant(request.app.state.db, owner) as c:
        c.execute(delete(sessions).where(sessions.c.device_id == device))
        audit(c, owner, "session.revoked", device)
