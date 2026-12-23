import os

import streamlit as st

from backend.app import app, authenticate, init_db, issue_streamlit_login_ticket

with app.app_context():
    init_db()

flask_base_url = os.environ.get(
    "POLICYPULSE_FLASK_URL",
    "http://127.0.0.1:5000",
).rstrip("/")


def clear_streamlit_session():
    st.session_state.streamlit_user = None
    st.session_state.streamlit_role = None
    st.session_state.streamlit_user_id = None


st.header("Log in", icon=":material/login:")
st.write("Access your existing PolicyPulse account.")

if st.session_state.get("streamlit_user"):
    role = st.session_state.streamlit_role
    if role not in ("Customer", "Admin"):
        st.error("Unrecognized account role. Please log in again.")
        if st.button("Log out", key="unknown_role_logout"):
            clear_streamlit_session()
            st.rerun()
    else:
        try:
            with app.app_context():
                ticket = issue_streamlit_login_ticket(st.session_state.streamlit_user_id)
        except ValueError as exc:
            st.error(str(exc))
            if st.button("Log out", key="invalid_account_logout"):
                clear_streamlit_session()
                st.rerun()
        else:
            destination = "admin" if role == "Admin" else "customer"
            st.success(f"Signed in as {st.session_state.streamlit_user}.")
            st.info(
                "Continue to your existing PolicyPulse dashboard. "
                "Your policies, claims, account data, and management tools remain in the Flask app."
            )
            st.link_button(
                f"Open {destination} dashboard",
                f"{flask_base_url}/auth/streamlit/{ticket}",
                icon=":material/open_in_new:",
            )
            if st.button("Log out", key="streamlit_login_logout"):
                clear_streamlit_session()
                st.rerun()
else:
    with st.form("login_form", border=True):
        email = st.text_input("Email", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        submitted = st.form_submit_button("Log in", icon=":material/login:", width="stretch")

    if submitted:
        if not email or not password:
            st.error("Email and password are required.")
        else:
            with app.app_context():
                user = authenticate(email, password)
            if user:
                st.session_state.streamlit_user = user["email"]
                st.session_state.streamlit_role = user["role"]
                st.session_state.streamlit_user_id = user["id"]
                st.rerun()
            else:
                st.error("Incorrect email or password.")
