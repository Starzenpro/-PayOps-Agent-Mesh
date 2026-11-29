"""
Manual demo dashboard — not part of the automated test suite (Streamlit
apps run top-level UI code on import, so they're smoke-tested by hand
via `streamlit run`, not by pytest). Talks to the FastAPI service over
HTTP so it exercises the exact same code path an n8n workflow or MCP
client would.

Run: streamlit run dashboard/dashboard_app.py
(with the API running separately: uvicorn app.main:app)
"""
import os

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("PAYOPS_API_URL", "http://localhost:8000")

st.set_page_config(page_title="PayOps Agent Mesh", layout="wide")
st.title("PayOps Agent Mesh — Operations Console")
token = st.sidebar.text_input("PayOps access token", type="password")
if not token:
    st.info("Enter your assigned access token to open the console.")
    st.stop()
headers = {"Authorization": f"Bearer {token}"}

tab_recon, tab_approvals, tab_audit = st.tabs(["Reconciliation", "Approvals", "Audit Log"])

with tab_recon:
    st.subheader("Run a reconciliation")
    col1, col2 = st.columns(2)
    with col1:
        bank_file = st.file_uploader("Bank statement CSV", type="csv", key="bank")
    with col2:
        ledger_file = st.file_uploader("Internal ledger CSV", type="csv", key="ledger")

    if st.button("Reconcile", type="primary") and bank_file and ledger_file:
        bank_df = pd.read_csv(bank_file)
        ledger_df = pd.read_csv(ledger_file)
        payload = {
            "bank_transactions": bank_df.to_dict(orient="records"),
            "ledger_transactions": ledger_df.to_dict(orient="records"),
        }
        resp = requests.post(f"{API_URL}/reconcile", json=payload, headers=headers, timeout=30)
        if resp.ok:
            result = resp.json()
            m1, m2, m3 = st.columns(3)
            m1.metric("Matched", result["matched_count"])
            m2.metric("Exceptions", result["exception_count"])
            m3.metric("Pending approvals", len(result["pending_approval_ids"]))
            st.info(result["narrative"])
            st.dataframe(pd.DataFrame(result["exceptions"]))
        else:
            st.error(f"API error: {resp.status_code} {resp.text}")

with tab_approvals:
    st.subheader("Actions awaiting human sign-off")
    if st.button("Refresh"):
        st.rerun()
    resp = requests.get(f"{API_URL}/approvals/pending", headers=headers, timeout=10)
    if resp.ok:
        pending = resp.json()
        if not pending:
            st.success("No actions pending approval.")
        for action in pending:
            with st.expander(f"#{action['id']} — {action['action']} ({action['risk_tier']} risk)"):
                st.json(action["payload"])
                col_a, col_b = st.columns(2)
                if col_a.button("Approve", key=f"approve-{action['id']}"):
                    requests.post(
                        f"{API_URL}/approvals/{action['id']}/decide",
                        json={"approve": True},
                        headers=headers, timeout=10,
                    )
                    st.rerun()
                if col_b.button("Reject", key=f"reject-{action['id']}"):
                    requests.post(
                        f"{API_URL}/approvals/{action['id']}/decide",
                        json={"approve": False},
                        headers=headers, timeout=10,
                    )
                    st.rerun()

with tab_audit:
    st.subheader("Tamper-evident audit log")
    resp = requests.get(f"{API_URL}/audit-log", headers=headers, timeout=10)
    if resp.ok:
        data = resp.json()
        st.metric("Chain intact", "Yes" if data["intact"] else "NO — " + str(data["error"]))
        if data["entries"]:
            st.dataframe(pd.DataFrame(data["entries"]))
