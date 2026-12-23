# PolicyPulse

PolicyPulse is an insurance policy and claims management application. It has a Flask web interface and a Streamlit landing, login, and registration interface.

## Features

- Customer registration, login, logout, and profile management
- Role-based customer and administrator access
- Real-time policy browsing, searching, filtering, and enrollment
- Active-policy claim submission with document uploads
- Claim status tracking and administrative claim review
- Policy, customer, enrollment, and claim management
- Shared SQLite database and shared Python backend
- Cross-interface account authentication

## Technology Stack

- Python
- Flask
- Flask-WTF
- SQLite
- HTML, CSS, and JavaScript
- Streamlit
- pytest

## System Architecture

```mermaid
flowchart LR
    Customer[Customer]
    Admin[Administrator]

    subgraph Streamlit["Streamlit Interface"]
        ST[Landing, Login and Registration]
    end

    subgraph Flask["Flask Web Application"]
        FW[Flask Web Interface]
    end

    subgraph PythonBackend["Shared Python Backend"]
        RBAC[Authentication and Role-Based Access]
        PM[Policy Management]
        CM[Claims Management]
        RBAC --> PM
        RBAC --> CM
    end

    DB[(Shared SQLite Database)]

    FW --> RBAC
    Customer --> ST
    Admin --> ST
    Customer --> FW
    Admin --> FW
    ST -->|Register and authenticate| RBAC
    RBAC -->|Create hashed single-use login ticket| DB
    ST -->|Open dashboard with single-use ticket| FW
    FW -->|Validate and consume ticket| RBAC
    RBAC -->|Read and write shared records| DB
    PM --> DB
    CM --> DB
```

Streamlit and Flask use separate browser sessions. After Streamlit authentication, a short-lived, single-use ticket is stored as a hash in the shared database. Flask validates the ticket, creates its normal role-based session, and opens the existing customer or administrator pages.

## Project Structure

```text
backend/app.py          Shared Flask routes and backend functions
templates/              Flask HTML templates
static/                 Shared Flask CSS and JavaScript
streamlit_app/
  app.py                Streamlit landing page
  login.py              Streamlit login page
  register.py           Streamlit registration page
tests/test_app.py       Flask and shared-backend tests
policypulse.db          SQLite database created when the app starts
```

## Installation

```powershell
cd C:\xampp\htdocs\PolicyPulse
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Run Flask

```powershell
python -m flask --app backend.app run --debug
```

Open `http://127.0.0.1:5000`.

## Run Streamlit with Flask

```powershell
# Terminal 1
python -m flask --app backend.app run --port 5000

# Terminal 2
python -m streamlit run streamlit_app/app.py
```

Open `http://localhost:8501`.

Both servers use `policypulse.db` from the project root. Sign in through Streamlit, then use its dashboard link to enter the existing Flask customer or admin pages. A short-lived, single-use login ticket bridges the separate browser sessions; the ticket hash is stored in this same database. The dashboards, role checks, and management functions remain in Flask and are not duplicated in Streamlit.

Set `POLICYPULSE_FLASK_URL` if the Flask server is not available at `http://127.0.0.1:5000`.

## Demo Administrator Account

- Email: `admin@policypulse.com`
- Password: `Admin@123`

The demo administrator is created automatically. Register a customer through either interface to create customer data.

## Tests

```powershell
python -m pytest -q
```

Tests use a temporary SQLite database and do not modify `policypulse.db`.

## Security

- Passwords are stored as Werkzeug password hashes
- Registration and login use shared validation and authentication functions
- Flask forms use CSRF tokens
- SQLite statements use parameter binding
- Customer and administrator routes enforce role-based session access
- Claim documents accept PDF, JPG, and PNG files only, with a 5 MB limit
- Secrets must be supplied through `POLICYPULSE_SECRET` and `POLICYPULSE_DB` environment variables
