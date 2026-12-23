import os
import tempfile

import pytest

temp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
temp_db.close()
os.environ["POLICYPULSE_DB"] = temp_db.name

from backend.app import app, init_db, DATABASE


@pytest.fixture
def client():
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        init_db()
    with app.test_client() as test_client:
        yield test_client


def test_registration_login_duplicate_and_logout(client):
    response = client.post("/register", data={
        "full_name": "Test Customer",
        "email": "test@example.com",
        "phone": "9876543210",
        "address": "12 Test Street",
        "password": "StrongPass1",
        "confirm_password": "StrongPass1",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Please log in" in response.data

    response = client.post("/register", data={
        "full_name": "Test Customer",
        "email": "test@example.com",
        "phone": "9876543210",
        "address": "12 Test Street",
        "password": "StrongPass1",
        "confirm_password": "StrongPass1",
    })
    assert b"already exists" in response.data

    response = client.post("/login", data={"email": "test@example.com", "password": "StrongPass1"}, follow_redirects=True)
    assert b"Welcome, Test Customer" in response.data
    response = client.get("/logout", follow_redirects=True)
    assert b"logged out" in response.data


def test_policy_apply_enrollment_claim_flow(client):
    client.post("/register", data={
        "full_name": "Claims Customer", "email": "claims@example.com", "phone": "9876501234",
        "address": "Test Address", "password": "StrongPass1", "confirm_password": "StrongPass1",
    })
    client.post("/login", data={"email": "claims@example.com", "password": "StrongPass1"})
    response = client.post("/policies/1/apply", follow_redirects=True)
    assert b"application submitted" in response.data

    client.post("/login", data={"email": "admin@policypulse.com", "password": "Admin@123"})
    client.post("/admin/enrollments", data={"enrollment_id": "1", "status": "Active"})
    client.post("/logout")

    client.post("/login", data={"email": "claims@example.com", "password": "StrongPass1"})
    response = client.post("/customer/claims/new", data={
        "policy_id": "1", "claim_amount": "1000", "incident_date": "2026-12-20",
        "description": "Routine medical treatment",
    }, follow_redirects=True)
    assert b"Claim submitted successfully" in response.data


def test_admin_claim_review_and_role_protection(client):
    response = client.get("/admin/dashboard")
    assert response.status_code == 302
    response = client.post(
        "/login",
        data={"email": "admin@policypulse.com", "password": "Admin@123"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Operations dashboard" in response.data
    assert b"Operations dashboard" in client.get("/admin/dashboard").data
    assert b"Operations dashboard" in client.get("/admin").data
    policies_response = client.get("/admin/policies")
    assert policies_response.status_code == 200
    assert b"Policy management" in policies_response.data
    assert b'<label>Category<select name="category" required>' in policies_response.data
    assert b'<option>Health Insurance</option>' in policies_response.data
    assert b'<option>Life Insurance</option>' in policies_response.data
    assert b'<option>Vehicle Insurance</option>' in policies_response.data
    assert b'<option>Travel Insurance</option>' in policies_response.data
    added_policy = client.post("/admin/policies", data={
        "action": "add",
        "policy_name": "Pet Protection",
        "category": "Health Insurance",
        "description": "Coverage for eligible pets.",
        "premium_amount": "25",
        "coverage_amount": "5000",
        "duration": "365",
        "status": "Active",
    }, follow_redirects=True)
    assert b"Health Insurance" in added_policy.data


def test_cross_interface_shared_backend(client):
    app.config.update(WTF_CSRF_ENABLED=False)
    with app.app_context():
        from backend.app import register_customer
        register_customer(
            "Streamlit Customer", "streamlit-cross@example.com", "9876543212",
            "Shared Database Address", "StrongPass1", "StrongPass1",
        )
    response = client.post(
        "/login",
        data={"email": "streamlit-cross@example.com", "password": "StrongPass1"},
        follow_redirects=True,
    )
    assert b"Welcome, Streamlit Customer" in response.data


def test_streamlit_customer_ticket_opens_existing_dashboard_and_logs_out(client):
    from backend.app import authenticate, issue_streamlit_login_ticket, register_customer

    with app.app_context():
        register_customer(
            "Bridge Customer", "bridge@example.com", "9876543213",
            "Bridge Address", "StrongPass1", "StrongPass1",
        )
        register_customer(
            "Private Customer", "private@example.com", "9876543214",
            "Private Address", "StrongPass1", "StrongPass1",
        )
        user = authenticate("bridge@example.com", "StrongPass1")
        ticket = issue_streamlit_login_ticket(user["id"])

    response = client.get(f"/auth/streamlit/{ticket}", follow_redirects=True)
    assert response.status_code == 200
    assert b"Welcome, Bridge Customer" in response.data
    assert b"Private Customer" not in response.data
    with client.session_transaction() as session:
        assert session["role"] == "Customer"
        assert session["user_id"] == user["id"]
    assert client.get("/admin/dashboard").status_code == 302

    reused_ticket = client.get(f"/auth/streamlit/{ticket}", follow_redirects=True)
    assert b"already used" in reused_ticket.data
    client.get("/logout")
    assert client.get("/customer/dashboard").status_code == 302


def test_streamlit_admin_ticket_opens_existing_admin_dashboard(client):
    from backend.app import get_db, issue_streamlit_login_ticket

    with app.app_context():
        admin_id = get_db().execute(
            "SELECT id FROM users WHERE email=? AND role='Admin'",
            ("admin@policypulse.com",),
        ).fetchone()["id"]
        ticket = issue_streamlit_login_ticket(admin_id)

    response = client.get(f"/auth/streamlit/{ticket}", follow_redirects=True)
    assert response.status_code == 200
    assert b"Operations dashboard" in response.data
    assert b"Total customers" in response.data
    with client.session_transaction() as session:
        assert session["role"] == "Admin"
    assert client.get("/customer/dashboard").status_code == 302

    client.get("/logout")
    assert client.get("/admin/dashboard").status_code == 302

