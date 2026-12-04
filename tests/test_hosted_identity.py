import os
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from jody import oidc
from jody.career import compiler
from jody.gmail import google, service
from jody.job_pipeline import offline_screening
from jody.main import app
from jody.security import PRIVATE_OWNER, tenant
from jody.tables import control, identities, sessions, users
from sqlalchemy import insert, select, update


def test_invited_google_and_devices(client, admin_db, auth, monkeypatch):
    owner = uuid4()
    email = "operator@example.test"
    with admin_db.begin() as c:
        c.execute(insert(users).values(id=owner, email=email, full_name=""))
        c.execute(
            insert(identities).values(
                user_id=owner,
                invite_email=email,
                invite_until=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("JODY_WORKSPACE_ORIGIN", "https://preview.example.test")
    monkeypatch.setenv("JODY_GOOGLE_CLIENT_ID", "fixture")
    monkeypatch.setenv("JODY_GOOGLE_CLIENT_SECRET", "fixture")
    assert client.get("/api/v1/session", headers=auth).status_code == 401
    assert (
        client.post("/api/v1/session", json={"key": os.environ["JODY_OWNER_KEY"]}).status_code
        == 401
    )
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        oidc.jwks, "get_signing_key_from_jwt", lambda _: SimpleNamespace(key=private.public_key())
    )
    start = client.post("/auth/google/start").json()
    args = parse_qs(urlsplit(start["url"]).query)
    assert args["scope"] == ["openid email"] and args["code_challenge_method"] == ["S256"]
    assert args["redirect_uri"] == ["https://preview.example.test/auth/google/callback"]
    assert google.callback_url() == "https://preview.example.test/gmail/callback"
    callback = {"ceremony": start["ceremony"], "state": args["state"][0], "code": "fixture"}
    payload = dict(
        iss="https://accounts.google.com",
        sub="stable",
        aud="fixture",
        iat=int(time.time()),
        exp=int(time.time()) + 600,
        nonce=args["nonce"][0],
        email=email,
        email_verified=True,
    )

    def exchange(url, *, form):
        assert (
            url == google.TOKEN
            and form["code_verifier"]
            and form["redirect_uri"] == args["redirect_uri"][0]
        )
        return {"id_token": jwt.encode(payload, private, algorithm="RS256")}

    monkeypatch.setattr(google, "call", exchange)

    def finish(**change):
        return client.post("/auth/google/callback", json={**callback, **change})

    assert finish(state="other").status_code == 401
    for field, bad in [
        ("exp", 0),
        ("iss", "invalid"),
        ("aud", "other"),
        ("email_verified", False),
        ("nonce", "wrong"),
        ("email", "uninvited@example.test"),
    ]:
        original = payload[field]
        payload[field] = bad
        assert finish().status_code == 401
        payload[field] = original
    with admin_db.begin() as c:
        c.execute(
            update(identities)
            .where(identities.c.user_id == owner)
            .values(invite_until=datetime.now(UTC) - timedelta(minutes=1))
        )
    assert finish().status_code == 401
    with admin_db.begin() as c:
        c.execute(
            update(identities)
            .where(identities.c.user_id == owner)
            .values(invite_until=datetime.now(UTC) + timedelta(hours=1))
        )
    first = finish()
    assert first.status_code == 200 and first.json()["max_age"] <= 7 * 86400
    assert finish().status_code == 401
    h = {"Authorization": "Bearer " + first.json()["token"]}
    assert client.get("/api/v1/session", headers=h).json()["user_id"] == str(owner)
    row = client.get("/api/v1/session/devices", headers=h).json()[0]
    rotated = client.post("/api/v1/session/renew", headers=h).json()
    h2 = {"Authorization": "Bearer " + rotated["token"]}
    assert client.get("/api/v1/session", headers=h).status_code == 401
    assert client.get("/api/v1/session/devices", headers=h2).json()[0]["id"] == row["id"]
    with tenant(app.state.db, PRIVATE_OWNER) as c:
        assert not c.scalar(select(sessions.c.device_id).where(sessions.c.device_id == row["id"]))
    assert client.delete("/api/v1/session/devices/" + row["id"], headers=h2).status_code == 204
    assert client.get("/api/v1/session", headers=h2).status_code == 401
    payload["sub"] = "different"
    assert finish().status_code == 401


def test_hosted_pilot_boundaries(client, admin_db, monkeypatch):
    monkeypatch.setenv("JODY_GOOGLE_CLIENT_ID", "fixture")
    monkeypatch.setenv("JODY_GOOGLE_CLIENT_SECRET", "fixture")
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("JODY_BETA_SCREENING_TENANT", str(PRIVATE_OWNER))
    monkeypatch.setenv("JODY_BETA_GMAIL_DISCOVERY_TENANT", str(PRIVATE_OWNER))
    with admin_db.begin() as c:
        prior = c.scalar(select(control.c.is_system_paused))
        c.execute(update(control).values(is_system_paused=False))
    try:
        with tenant(app.state.db, PRIVATE_OWNER) as c:
            service.gate(c, PRIVATE_OWNER)
            assert offline_screening(c, PRIVATE_OWNER)
            assert not offline_screening(c, uuid4())
            with pytest.raises(HTTPException):
                service.gate(c)
            with pytest.raises(HTTPException):
                service.gate(c, uuid4())
        with pytest.raises(HTTPException):
            compiler.pin()
    finally:
        with admin_db.begin() as c:
            c.execute(update(control).values(is_system_paused=prior))
