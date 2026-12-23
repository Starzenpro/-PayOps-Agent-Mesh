"""Synthetic PayOps operations console."""
from pathlib import Path
import csv
import io
import os

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("PAYOPS_API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="PayOps Agent Mesh", layout="wide")
st.caption("PAYOPS   /   SYNTHETIC WORKSPACE")
st.title("Payment operations")
token = st.sidebar.text_input("Access token", type="password")
if not token:
    st.info("Enter a synthetic staff token to open the console.")
    st.stop()


def api(method, path, payload=None, key=None):
    headers = {"Authorization": f"Bearer {token}"}
    if key:
        headers["Idempotency-Key"] = key
    try:
        response = requests.request(method, API_URL + path, headers=headers, json=payload, timeout=15)
    except requests.RequestException:
        st.error("PayOps service unavailable.")
        return None
    if not response.ok:
        st.error({
            401: "This access token is invalid or expired.",
            403: "Your role cannot complete this action.",
            409: "The request conflicts with an existing reconciliation or decision.",
            422: "Check the required transaction fields, duplicate references and currency values.",
        }.get(response.status_code, f"PayOps returned HTTP {response.status_code}."))
        return None
    return response.json()


def transactions(upload):
    if upload.size > 1_000_000:
        raise ValueError("Each CSV must be under 1 MB.")
    reader = csv.DictReader(io.StringIO(upload.getvalue().decode("utf-8-sig")))
    if not reader.fieldnames or not {"txn_id", "date", "description", "amount", "reference", "currency"} <= set(reader.fieldnames):
        raise ValueError("The CSV is missing required transaction columns.")
    return list(reader)


identity = api("GET", "/session")
if identity is None:
    st.stop()
st.sidebar.write(identity["name"])
roles = set(identity["roles"])
pages = ["Overview"] + [label for role, label in (
    ("analyst", "Reconciliations"), ("reviewer", "Approvals"), ("auditor", "Audit delivery"),
) if role in roles]
page = st.sidebar.radio("View", pages)

if page == "Overview":
    health = api("GET", "/health")
    if health:
        st.metric("API health", health["status"])
    st.write("Reconciliation, independent review and audit delivery use synthetic data.")
    st.write("The read-only MCP process has its own endpoint and bearer authorization.")

elif page == "Reconciliations":
    if st.button("Run sample reconciliation", type="primary"):
        def sample(name):
            with Path(__file__).with_name(name).open(encoding="utf-8", newline="") as f:
                return list(csv.DictReader(f))

        payload = {
            "bank_transactions": sample("sample_bank_statement.csv"),
            "ledger_transactions": sample("sample_internal_ledger.csv"),
        }
        if api("POST", "/reconcile", payload, "console-sample-v1"):
            st.success("Sample loaded. Repeating this action replays the same run.")
    with st.expander("Upload your own synthetic CSVs"), st.form("reconciliation"):
        st.subheader("Reconcile synthetic transactions")
        left, right = st.columns(2)
        bank = left.file_uploader("Bank statement CSV", type="csv")
        ledger = right.file_uploader("Internal ledger CSV", type="csv")
        key = st.text_input("Idempotency key", help="Reuse this key for every retry of the same reconciliation.")
        if st.form_submit_button("Reconcile or replay", type="primary"):
            if not bank or not ledger or not key.strip():
                st.warning("Choose both files and enter an idempotency key.")
            else:
                try:
                    payload = {"bank_transactions": transactions(bank), "ledger_transactions": transactions(ledger)}
                    result = api("POST", "/reconcile", payload, key.strip())
                    if result:
                        st.success(f"Stored run {result['run_id']}")
                except (ValueError, UnicodeError) as error:
                    st.error(str(error))
    history = api("GET", "/reconciliations")
    if history == []:
        st.info("No reconciliation runs yet.")
    elif history:
        st.subheader("Recent runs")
        by_id = {run["run_id"]: run for run in history}
        run_id = st.selectbox("Select reconciliation", list(by_id))
        run = by_id[run_id]
        matched, exceptions, approvals = st.columns(3)
        matched.metric("Matched", run["matched_count"])
        exceptions.metric("Exceptions", run["exception_count"])
        approvals.metric("Approval requests", len(run["pending_approval_ids"]))
        st.write(run["narrative"])
        st.subheader("Transaction register")
        rows = [
            {"side": side, **item[f"{side}_transaction"]}
            for item in run["matches"] + run["exceptions"] for side in ("bank", "ledger")
            if item.get(f"{side}_transaction") is not None
        ]
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
        else:
            st.info("No transactions in this run.")
        st.subheader("Reconciliation exceptions")
        if run["exceptions"]:
            st.dataframe(pd.DataFrame([
                {key: item[key] for key in ("reference", "type", "reason")} for item in run["exceptions"]
            ]), use_container_width=True)
        else:
            st.info("No exceptions in this run.")

elif page == "Approvals":
    st.subheader("Independent decisions")
    pending = api("GET", "/approvals/pending")
    if pending == []:
        st.info("No actions are awaiting review.")
    for action in pending or []:
        with st.form(f"approval-{action['id']}"):
            st.write(f"Request {action['id']} · {action['risk_tier']} risk")
            st.json(action["payload"])
            choice = st.radio("Decision", ["Reject", "Approve"], horizontal=True, key=f"choice-{action['id']}")
            confirmed = st.checkbox("I reviewed this request", key=f"reviewed-{action['id']}")
            if st.form_submit_button("Record decision"):
                if not confirmed:
                    st.warning("Confirm your review first.")
                elif api("POST", f"/approvals/{action['id']}/decide", {"approve": choice == "Approve"}):
                    st.rerun()

else:
    st.subheader("Audit delivery and chain verification")
    if st.button("Retry next delivery batch"):
        api("POST", "/audit-delivery")
    delivery = api("GET", "/audit-delivery")
    if delivery is not None:
        st.metric("Pending delivery events", delivery["pending"])
        if delivery["oldest_pending"]:
            st.json(delivery["oldest_pending"])
    log = api("GET", "/audit-log")
    if log:
        st.metric("Local hash chain intact", "Yes" if log["intact"] else "No")
        st.caption("Completeness requires separate outbox and external checkpoint checks.")
        if log["entries"]:
            st.dataframe(pd.DataFrame(log["entries"]), use_container_width=True)
        else:
            st.info("No audit entries have been delivered.")
