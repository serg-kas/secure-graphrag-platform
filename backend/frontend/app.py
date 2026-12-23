"""Streamlit UI: login → chat → citations.

Run: streamlit run frontend/app.py --server.port 8501
"""

from __future__ import annotations

import os

import httpx
import streamlit as st

API_BASE = os.getenv("API_BASE_URL", "http://localhost:8080")

st.set_page_config(page_title="secure-graphrag-platform", page_icon="🔒", layout="wide")


def _login(username: str, password: str) -> dict | None:
    try:
        r = httpx.post(
            f"{API_BASE}/auth/login",
            json={"username": username, "password": password},
            timeout=10.0,
        )
        if r.status_code == 200:
            return r.json()
        st.error(f"Login failed: {r.status_code} {r.text}")
        return None
    except Exception as exc:  # noqa: BLE001
        st.error(f"API unreachable: {exc}")
        return None


def _chat(token: str, query: str) -> dict | None:
    try:
        r = httpx.post(
            f"{API_BASE}/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"query": query},
            timeout=120.0,
        )
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Chat request failed: {exc}")
        return None


# --- Session state ---
if "token" not in st.session_state:
    st.session_state.token = None
if "roles" not in st.session_state:
    st.session_state.roles = []
if "history" not in st.session_state:
    st.session_state.history = []  # list of (query, response dict)


# --- Login page ---
if st.session_state.token is None:
    st.title("🔒 secure-graphrag-platform")
    st.caption("On-premise GraphRAG с RBAC и Guardrails")

    with st.form("login"):
        username = st.text_input("Username", value="alice")
        password = st.text_input("Password", type="password", value="alice-pass")
        submitted = st.form_submit_button("Login")

        if submitted:
            data = _login(username, password)
            if data:
                st.session_state.token = data["access_token"]
                st.session_state.roles = data["roles"]
                st.rerun()

    st.info(
        "Demo users: `alice` / `alice-pass` (finance), "
        "`bob` / `bob-pass` (viewer), `admin` / `admin-pass` (admin)"
    )
    st.stop()


# --- Chat page ---
st.title("🔒 secure-graphrag-platform")
col1, col2, col3 = st.columns([3, 1, 1])
col1.caption(f"Roles: {', '.join(st.session_state.roles)}")
if col2.button("Clear history"):
    st.session_state.history = []
    st.rerun()
if col3.button("Logout"):
    st.session_state.token = None
    st.session_state.roles = []
    st.session_state.history = []
    st.rerun()

query = st.text_area("Вопрос", height=80, placeholder="Например: какая сумма контракта с ООО Ромашка?")
ask = st.button("Спросить", type="primary", disabled=not query.strip())

if ask:
    with st.spinner("Агент думает..."):
        resp = _chat(st.session_state.token, query.strip())
    if resp:
        st.session_state.history.append((query.strip(), resp))

# --- History ---
for q, resp in reversed(st.session_state.history):
    with st.container(border=True):
        st.markdown(f"**🧑 Вопрос:** {q}")
        if resp.get("blocked"):
            st.error(f"⛔ Вход заблокирован: {resp['blocked_reason']}")
        elif resp.get("output_blocked"):
            st.warning(f"⚠️ Ответ заблокирован: {resp['output_blocked_reason']}")
        st.markdown(f"**🤖 Ответ:**\n\n{resp.get('answer', '')}")

        citations = resp.get("citations", [])
        if citations:
            st.caption("Источники (chunk_id / entity_id):")
            st.code(", ".join(citations), language="text")
