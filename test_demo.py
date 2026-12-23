import hashlib
import time

from demo import provision


def test_temporary_identities():
    records, tokens = provision()
    assert len(tokens) == len(records) >= 2
    assert set(tokens.values()).isdisjoint(provision()[1].values())
    for entry in records:
        role = entry.get("actor") or entry["id"]
        token = tokens[role]
        assert len(token) >= 32
        assert hashlib.sha256(token.encode()).hexdigest() == (
            entry.get("digest") or entry["sha256"]
        )
        assert 3500 < entry["expires_at"] - time.time() <= 3600
