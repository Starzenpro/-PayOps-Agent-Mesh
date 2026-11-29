"""Explicitly provisioned, expiring identities for the synthetic API."""
import hashlib
import json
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
    name: str
    roles: frozenset[str]


def require_role(role: str):
    def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Identity:
        if credentials is None or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", credentials.credentials):
            raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
        try:
            entries = json.loads(os.environ.get("PAYOPS_IDENTITIES", "[]"))
            digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
            matches = [entry for entry in entries if compare_digest(entry["sha256"], digest)]
            if len(matches) == 1:
                entry = matches[0]
                identity = Identity(entry["name"], frozenset(entry["roles"]))
                if entry["expires_at"] > time.time() and identity.name.strip():
                    if role not in identity.roles:
                        raise HTTPException(403, "Role required")
                    return identity
        except (ValueError, KeyError, TypeError, AttributeError):
            raise HTTPException(503, "Invalid identity configuration") from None
        raise HTTPException(401, "Invalid or expired credential", headers={"WWW-Authenticate": "Bearer"})

    return authenticate
