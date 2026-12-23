import csv
import json
import os
import uuid
import streamlit as st
from backend import Backend, ROOT, header


@st.cache_resource
def start():
    from app.main import app
    return Backend(app)


@st.cache_resource(ttl=3000)
def staff():
    from demo import provision
    records, tokens = provision()
    os.environ["PAYOPS_IDENTITIES"] = json.dumps(records)
    return tokens


def read(name):
    with (ROOT / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


header("PayOps Agent Mesh", "Reconcile the included statement and ledger. Try the analyst, reviewer and auditor roles using synthetic records. Decisions only update this demo.")
api, tokens = start(), staff()
bank = read("sample_bank_statement.csv")
ledger = read("sample_internal_ledger.csv")
correct = st.checkbox("Correct the processor fee mismatch in BATCH-4471")
if correct:
    next(r for r in ledger if r["reference"] == "BATCH-4471")["amount"] = "2310.55"
with st.expander("Statement and ledger"):
    st.dataframe(bank)
    st.dataframe(ledger)
if st.button("Reconcile batch", type="primary"):
    key = st.session_state.setdefault("key", uuid.uuid4().hex) + str(correct)
    st.session_state.run = api.request("/reconcile", dict(bank_transactions=bank, ledger_transactions=ledger), tokens["analyst"], key)
    st.session_state.corrected = correct
if "run" in st.session_state and st.session_state.corrected == correct:
    run = st.session_state.run
    a, b = st.columns(2)
    a.metric("Matches", run["matched_count"])
    b.metric("Exceptions", run["exception_count"])
    st.write(run["narrative"])
    st.dataframe([{k: e[k] for k in ("type", "reference", "reason")} for e in run["exceptions"]])
    st.subheader("Independent review")
    pending = [r for r in api.request("/approvals/pending", token=tokens["reviewer"]) if r["id"] in run["pending_approval_ids"]]
    if not pending:
        st.info("No pending requests for this run.")
    for item in pending:
        st.json(item["payload"])
        choice = st.radio("Reviewer decision", ["Reject", "Approve"], key=f"decision{item['id']}")
        if st.button("Record sample decision", key=f"review{item['id']}"):
            api.request(f"/approvals/{item['id']}/decide", {"approve": choice == "Approve"}, tokens["reviewer"])
            st.rerun()
    if st.button("Check audit delivery"):
        audit = api.request("/audit-log", token=tokens["auditor"])
        st.json({k: audit[k] for k in ("intact", "delivery_complete")})
    if st.button("Run analytics"):
        st.json(api.request("/analytics-summary", {"transactions":bank}, tokens["analyst"]))
