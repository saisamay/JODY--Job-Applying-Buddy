"""Exact question matching and explicitly scoped, versioned owner confirmations."""

import hashlib
import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import Field, TypeAdapter, ValidationError
from sqlalchemy import Connection, insert, select
from sqlalchemy.dialects.postgresql import distinct_on

from .candidate import Draft
from .candidate_contracts import Fields, Model
from .career.knowledge import Json, lock, pack, unpack
from .career.matching import INSTRUCTION
from .tables import jobs
from .tables import vault_answers as vault

Scope = Literal["global", "company", "job"]
STANDARD = {
    "full name": "full_name",
    "email": "email",
    "email address": "email",
    "phone": "phone",
    "education": "education",
    "graduation year": "graduation_year",
    "work experience": "work_experience",
    "total experience years": "total_experience_years",
    "skills": "skills",
    "github": "github",
    "linkedin": "linkedin",
    "portfolio": "portfolio",
    "preferred locations": "preferred_locations",
    "availability": "availability",
    "notice period": "availability",
    "salary expectations": "salary_expectations",
    "work authorization": "work_authorization",
}
SENSITIVE = re.compile(
    r"\b(visa|sponsor\w*|authori[sz]\w*|citizen\w*|legal|declare|consent|agree|certify|demographic|gender|race|ethnic\w*|disabil\w*|veteran|religion|sexual|criminal|age|birth|health|pronouns?|residen[ct]\w*|hispanic|latino|accommodat\w*|salar\w*|pay|compensation|available|availability|notice|relocat\w*)\b",
    re.I,
)
NARRATIVE = {
    "why are you a strong fit",
    "describe a relevant project",
    "why this role",
    "describe your technical experience",
    "describe a relevant achievement",
}


def norm(q: str) -> str:
    return " ".join(q.casefold().strip().rstrip("?").split())


def classify(q: str) -> str:
    if INSTRUCTION.search(q):
        raise HTTPException(422, "Remove instructions embedded in application content.")
    n = norm(q)
    if SENSITIVE.search(q):
        return "sensitive"
    if n in NARRATIVE:
        return "narrative"
    if n in STANDARD:
        return "preference" if n.startswith("preferred") else "factual"
    return "unknown"


class VaultEdit(Model):
    question: str = Field(min_length=1, max_length=300)
    value: str = Field(min_length=1, max_length=3000)
    scope: Scope = "global"
    scope_value: str = Field(default="", max_length=250)
    revision: int = Field(ge=0, default=0)
    sensitive: bool = False
    days: int = Field(default=90, ge=1, le=365)


def checked_value(q: str, value: str) -> str:
    if (
        not value.strip()
        or INSTRUCTION.search(value)
        or any(ord(ch) < 32 and ch not in "\n\t" for ch in value)
    ):
        raise HTTPException(422, "Review the answer text.")
    field = STANDARD.get(norm(q))
    if field:
        try:
            parser = TypeAdapter(Fields.model_fields[field].rebuild_annotation())
            data = (
                json.loads(value)
                if field in {"education", "work_experience", "skills", "preferred_locations"}
                else value
            )
            result = parser.dump_python(parser.validate_python(data), mode="json")
            Fields.model_validate({field: result})
            if result is None or result == []:
                raise ValueError
            return (
                json.dumps(result, ensure_ascii=False) if isinstance(result, list) else str(result)
            )
        except (ValueError, ValidationError):
            raise HTTPException(422, "Answer does not match the profile field type.") from None
    return value.strip()


def records(c: Connection, owner: UUID, key: bytes) -> list[Json]:
    rows = c.execute(
        select(vault)
        .ext(distinct_on(vault.c.lookup))
        .order_by(vault.c.lookup, vault.c.revision.desc())
    ).mappings()
    return [
        dict(
            **json.loads(unpack(key, owner, "answer:" + str(r["id"]), r["sealed"])),
            id=str(r["id"]),
            revision=r["revision"],
            withdrawn=r["withdrawn"],
        )
        for r in rows
    ]


def save(c: Connection, owner: UUID, key: bytes, edit: VaultEdit) -> Json:
    lock(c, owner)
    q = norm(edit.question)
    kind = classify(q)
    scope_value = norm(edit.scope_value)
    if not q or (edit.scope == "global") != (not scope_value):
        raise HTTPException(422, "Supply the selected scope and its exact identifier.")
    if edit.scope == "job":
        try:
            scope_value = str(UUID(scope_value))
        except ValueError:
            raise HTTPException(422, "Use a vacancy ID for job scope.") from None
    if edit.scope == "job" and not c.scalar(
        select(jobs.c.id).where(jobs.c.id == UUID(scope_value))
    ):
        raise HTTPException(404, "Vacancy unavailable.")
    lookup = hmac.new(
        key, json.dumps([str(owner), q, edit.scope, scope_value]).encode(), hashlib.sha256
    ).hexdigest()
    last = (
        c.scalar(
            select(vault.c.revision)
            .where(vault.c.lookup == lookup)
            .order_by(vault.c.revision.desc())
            .limit(1)
        )
        or 0
    )
    if last != edit.revision:
        raise HTTPException(409, "Reload the current answer revision.")
    value = checked_value(q, edit.value)
    aid = uuid4()
    now = datetime.now(UTC)
    doc = dict(
        question=q,
        value=value,
        kind=kind,
        scope=edit.scope,
        scope_value=scope_value,
        sensitive=edit.sensitive or kind == "sensitive",
        confirmed=now.isoformat(),
        expires=(now + timedelta(days=edit.days)).isoformat(),
        provenance="owner_confirmed",
    )
    c.execute(
        insert(vault).values(
            id=aid,
            user_id=owner,
            lookup=lookup,
            revision=last + 1,
            sealed=pack(key, owner, "answer:" + str(aid), json.dumps(doc).encode()),
            withdrawn=False,
        )
    )
    return {"id": str(aid), "revision": last + 1}


def withdraw(c: Connection, owner: UUID, key: bytes, aid: UUID) -> Json:
    lock(c, owner)
    row = c.execute(select(vault).where(vault.c.id == aid)).mappings().first()
    if not row:
        raise HTTPException(404, "Answer unavailable.")
    last = c.scalar(
        select(vault.c.revision)
        .where(vault.c.lookup == row["lookup"])
        .order_by(vault.c.revision.desc())
        .limit(1)
    )
    if row["withdrawn"] or last != row["revision"]:
        raise HTTPException(409, "Reload the current answer.")
    new = uuid4()
    doc = unpack(key, owner, "answer:" + str(aid), row["sealed"])
    c.execute(
        insert(vault).values(
            user_id=owner,
            id=new,
            lookup=row["lookup"],
            revision=last + 1,
            sealed=pack(key, owner, "answer:" + str(new), doc),
            withdrawn=True,
        )
    )
    return {"id": str(new), "revision": last + 1}


class Question(Model):
    question: str = Field(min_length=1, max_length=300)
    required: bool = True
    answer: str | None = Field(default=None, max_length=3000)


def resolve(
    item: Question, profile: Draft, entries: list[Json], package: Json, company: str
) -> Json:
    q = norm(item.question)
    kind = classify(q)
    if not q:
        raise HTTPException(422, "Enter a question.")
    result: Json = dict(
        question=item.question,
        kind=kind,
        required=item.required,
        value=None,
        source=None,
        references=[],
    )
    selected = [
        a
        for a in entries
        if a["question"] == q
        and (
            a["scope"] == "global"
            or a["scope"] == "company"
            and a["scope_value"] == norm(company)
            or a["scope"] == "job"
            and a["scope_value"] == package["job_id"]
        )
    ]
    entry = max(
        selected, key=lambda a: {"job": 3, "company": 2, "global": 1}[a["scope"]], default=None
    )
    if item.answer is not None:
        if kind == "narrative" and item.answer not in [f["quote"] for f in package["claims"]]:
            raise HTTPException(422, "Select a reviewed claim for a factual narrative.")
        return {
            **result,
            "value": checked_value(q, item.answer),
            "source": "confirmed_for_packet",
            "references": [f["id"] for f in package["claims"] if f["quote"] == item.answer],
        }
    if entry:
        if (
            entry["sensitive"]
            or entry["withdrawn"]
            or datetime.fromisoformat(entry["expires"]) <= datetime.now(UTC)
        ):
            return result
        if kind == "narrative" and entry["value"] not in [f["quote"] for f in package["claims"]]:
            return result
        return {
            **result,
            "value": entry["value"],
            "source": "vault",
            "references": [entry["id"]],
            "revision": entry["revision"],
            "expires": entry["expires"],
        }
    if kind == "sensitive":
        return result
    if kind == "narrative":
        facts = [
            f
            for f in package["claims"]
            if f["category"] in {"project", "employment", "achievement", "research", "internship"}
        ]
        if facts:
            return {
                **result,
                "value": facts[0]["quote"],
                "source": "reviewed_claim",
                "references": [facts[0]["id"]],
            }
    field = STANDARD.get(q)
    if (
        field
        and profile.sources.get(field, {}).get("status") == "verified"
        and field in profile.values
    ):
        value = profile.values[field]
        return {
            **result,
            "value": json.dumps(value, ensure_ascii=False)
            if isinstance(value, (list, dict))
            else str(value),
            "source": "verified_profile",
            "revision": profile.revision,
        }
    return result
