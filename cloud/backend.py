"""Start the repository's FastAPI service on an internal, OS-assigned port."""
import os
import socket
import sys
import threading
import time
from pathlib import Path

import requests
import streamlit as st
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")


class Backend:
    def __init__(self, app):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True)
        self.thread.start()
        for _ in range(600):
            if self.server.started:
                return
            if not self.thread.is_alive():
                break
            time.sleep(0.1)
        raise RuntimeError("The internal API did not start.")

    def request(self, path, payload=None, token=None, key=None, method=None):
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        with requests.Session() as client:
            client.trust_env = False
            response = client.request(method or ("GET" if payload is None else "POST"),
                                      self.base + path, headers=headers, json=payload, timeout=30)
        if not response.ok:
            st.error(f"Request failed ({response.status_code}). Check the sample inputs and retry.")
            st.stop()
        return response.json()


def header(name, detail):
    st.set_page_config(page_title=name, layout="centered")
    st.caption("KATLEHO KING TSILETE   /   SERVER DEMO")
    st.title(name)
    st.write(detail)
    st.caption("Use sample data only. Temporary state can reset when the app restarts.")
