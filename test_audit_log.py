import json

from app.governance.audit_log import AuditLog


def test_append_and_verify_chain_intact(tmp_path):
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.append(actor="tester", action="do_a", details={"x": 1}, risk_tier="low")
    log.append(actor="tester", action="do_b", details={"x": 2}, risk_tier="medium")

    ok, error = log.verify_chain()
    assert ok is True
    assert error is None
    assert len(log.all_entries()) == 2


def test_detects_tampering(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(str(path))
    log.append(actor="tester", action="do_a", details={"x": 1}, risk_tier="low")
    log.append(actor="tester", action="do_b", details={"x": 2}, risk_tier="low")

    # Tamper with the first entry's details directly on disk.
    lines = path.read_text().splitlines()
    entry = json.loads(lines[0])
    entry["details"] = {"x": 999}
    lines[0] = json.dumps(entry)
    path.write_text("\n".join(lines) + "\n")

    ok, error = log.verify_chain()
    assert ok is False
    assert "tampered" in error


def test_detects_broken_chain_link(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(str(path))
    log.append(actor="tester", action="do_a", details={}, risk_tier="low")
    log.append(actor="tester", action="do_b", details={}, risk_tier="low")

    lines = path.read_text().splitlines()
    # Drop the first entry, breaking the prev_hash link on the second.
    path.write_text(lines[1] + "\n")

    ok, error = log.verify_chain()
    assert ok is False
    assert "broken link" in error
