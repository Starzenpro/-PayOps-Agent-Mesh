"""Start an isolated loopback demo without writing credentials to disk."""
import hashlib
import json
import os
import secrets
import sys
import time

import uvicorn


def provision():
    records = []
    tokens = {}
    for role in ['analyst', 'reviewer', 'auditor']:
        token = secrets.token_urlsafe(32)
        tokens[role] = token
        digest = hashlib.sha256(token.encode()).hexdigest()
        records.append(dict(id=role, name=role.title(), roles=[role], sha256=digest, expires_at=int(time.time()) + 3600))
    return records, tokens


if __name__ == "__main__":
    if not sys.stdout.isatty():
        raise SystemExit("Use a private interactive terminal for demo tokens.")
    if os.getenv("PAYOPS_IDENTITIES"):
        raise SystemExit("Identities already configured. Start uvicorn directly.")
    records, tokens = provision()
    os.environ["PAYOPS_IDENTITIES"] = json.dumps(records)
    print("Local demo tokens expire in one hour. Keep this terminal private.")
    for role, token in tokens.items():
        print(f"{role}  {token}")
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
