"""Explicitly provisioned, expiring identities for the synthetic API."""
import hashlib
import json
import math
import os
import re
import time
from dataclasses import dataclass
from secrets import compare_digest

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Identity:
    subject: str
    name: str
    roles: frozenset[str]


ROLES = frozenset({"analyst", "reviewer", "auditor"})
SUBJECT_PATTERN = r"[a-z0-9][a-z0-9_-]{0,63}"


def identity_entries():
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("Duplicate configuration field")
        return fields

    entries = json.loads(os.environ.get("PAYOPS_IDENTITIES", "[]"), object_pairs_hook=unique_fields)
    if not isinstance(entries, list) or len(entries) > 1000:
        raise ValueError("Invalid identity list")
    subjects = set()
    digests = set()
    for entry in entries:
        required = {"id", "name", "roles", "sha256", "expires_at"}
        if not isinstance(entry, dict) or not required <= entry.keys() or entry.keys() - required - {"revoked"}:
            raise ValueError("Invalid identity fields")
        subject, name, roles, digest, expiry = (entry[key] for key in ("id", "name", "roles", "sha256", "expires_at"))
        if (not isinstance(subject, str) or not re.fullmatch(SUBJECT_PATTERN, subject)
                or not isinstance(name, str) or not 1 <= len(name.strip()) <= 100
                or not isinstance(roles, list) or not 1 <= len(roles) <= len(ROLES)
                or any(not isinstance(role, str) or role not in ROLES for role in roles)
                or len(set(roles)) != len(roles)
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0
                or type(entry.get("revoked", False)) is not bool
                or subject in subjects or digest in digests):
            raise ValueError("Invalid identity configuration")
        subjects.add(subject)
        digests.add(digest)
    return entries


def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Identity:
    if (credentials is None or credentials.scheme.lower() != "bearer"
            or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", credentials.credentials)):
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    try:
        entries = identity_entries()
        digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
        matches = [entry for entry in entries if compare_digest(entry["sha256"], digest)]
        if len(matches) == 1:
            entry = matches[0]
            if entry["expires_at"] > time.time() and not entry.get("revoked", False):
                return Identity("id:" + entry["id"], entry["name"], frozenset(entry["roles"]))
    except (ValueError, OverflowError, RecursionError):
        raise HTTPException(503, "Invalid identity configuration") from None
    raise HTTPException(401, "Invalid or expired credential", headers={"WWW-Authenticate": "Bearer"})


def require_role(role: str):
    def authorize(identity: Identity = Depends(authenticate)) -> Identity:
        if role not in identity.roles:
            raise HTTPException(403, "Role required")
        return identity

    return authorize
