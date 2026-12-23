from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from backend.app import app as flask_app, init_db

st.set_page_config(
    page_title="PolicyPulse",
    page_icon=":material/shield:",
    layout="wide",
)

with flask_app.app_context():
    init_db()

if "streamlit_user" not in st.session_state:
    st.session_state.streamlit_user = None
if "streamlit_role" not in st.session_state:
    st.session_state.streamlit_role = None
if "streamlit_user_id" not in st.session_state:
    st.session_state.streamlit_user_id = None

landing_page = st.Page(
    lambda: None,
    title="Landing",
    icon=":material/home:",
    url_path="",
    default=True,
)
login_page = st.Page(
    "login.py",
    title="Login",
    icon=":material/login:",
    help="Sign in with a shared PolicyPulse customer or administrator account.",
    url_path="login",
)
registration_page = st.Page(
    "register.py",
    title="Registration",
    icon=":material/person_add:",
    help="Create a customer account shared with the traditional web application.",
    url_path="register",
)
page = st.navigation([landing_page, login_page, registration_page], position="top")

if page.title == "Landing":
    st.title("PolicyPulse", icon=":material/shield:")
    nav = st.container(horizontal=True, horizontal_alignment="right")
    with nav:
        if st.session_state.streamlit_user:
            st.caption(
                f"Signed in as {st.session_state.streamlit_user} "
                f"({st.session_state.streamlit_role})"
            )
            if st.button("Log out", icon=":material/logout:", key="streamlit_logout"):
                st.session_state.streamlit_user = None
                st.session_state.streamlit_role = None
                st.session_state.streamlit_user_id = None
                st.rerun()
        else:
            st.page_link(login_page, label="Log in", icon=":material/login:")
            st.page_link(registration_page, label="Create account", icon=":material/person_add:")

    st.header("Protection for the moments that matter")
    st.write(
        "Explore insurance policy options, manage enrollments and track claims "
        "in one clear and secure workspace."
    )

    landing_actions = st.container(horizontal=True)
    with landing_actions:
        st.page_link(registration_page, label="Get started", icon=":material/person_add:", width="stretch")
        st.page_link(login_page, label="Log in", icon=":material/login:", width="stretch")

    st.subheader("Insurance categories")
    category_columns = st.columns(4)
    for column, (title, description) in zip(category_columns, [
        ("Health Insurance", "Coverage for medical and everyday health needs."),
        ("Life Insurance", "Protection focused on long-term family goals."),
        ("Vehicle Insurance", "Support for eligible vehicle incidents."),
        ("Travel Insurance", "Assistance for covered travel disruptions."),
    ]):
        with column:
            with st.container(border=True, height="stretch"):
                st.subheader(title)
                st.write(description)

    st.subheader("How it works")
    steps = st.columns(3)
    for column, (title, description) in zip(steps, [
        ("Create an account", "Register with your personal details."),
        ("Choose a policy", "Review coverage and submit an application through the web app."),
        ("Track your coverage", "Manage enrollments and claims in the web application."),
    ]):
        with column:
            with st.container(border=True, height="stretch"):
                st.subheader(title)
                st.write(description)
page.run()
