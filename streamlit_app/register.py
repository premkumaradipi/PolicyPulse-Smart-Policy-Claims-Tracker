import streamlit as st

from backend.app import app, register_customer, init_db

with app.app_context():
    init_db()

st.header("Create account", icon=":material/person_add:")
st.write("Register once and use the account across both PolicyPulse interfaces.")

with st.form("registration_form", border=True):
    full_name = st.text_input("Full name", autocomplete="name")
    email = st.text_input("Email", autocomplete="email")
    phone = st.text_input("Phone number")
    address = st.text_area("Address")
    password = st.text_input("Password", type="password", autocomplete="new-password")
    confirm_password = st.text_input("Confirm password", type="password", autocomplete="new-password")
    submitted = st.form_submit_button("Create account", icon=":material/person_add:", width="stretch")

if submitted:
    try:
        with app.app_context():
            register_customer(full_name, email, phone, address, password, confirm_password)
        st.success("Registration successful. You can now log in.")
    except Exception as exc:
        st.error(str(exc))
