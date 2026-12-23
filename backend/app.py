import hashlib
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from functools import wraps

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for, send_from_directory
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE = Path(os.environ.get("POLICYPULSE_DB", BASE_DIR / "policypulse.db"))
UPLOAD_FOLDER = BASE_DIR / "uploads"
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"), static_folder=str(BASE_DIR / "static"))
app.config.update(
    SECRET_KEY=os.environ.get("POLICYPULSE_SECRET", secrets.token_hex(32)),
    UPLOAD_FOLDER=str(UPLOAD_FOLDER),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
)
csrf = CSRFProtect(app)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('Customer','Admin')),
    created_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    address TEXT NOT NULL,
    created_date TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS policies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    policy_name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    premium_amount REAL NOT NULL CHECK(premium_amount >= 0),
    coverage_amount REAL NOT NULL CHECK(coverage_amount > 0),
    duration INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('Active','Inactive'))
);
CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    policy_id INTEGER NOT NULL,
    application_date TEXT NOT NULL,
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL CHECK(status IN ('Pending','Active','Rejected','Expired')),
    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE CASCADE,
    FOREIGN KEY(policy_id) REFERENCES policies(id) ON DELETE RESTRICT,
    UNIQUE(customer_id, policy_id)
);
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    policy_id INTEGER NOT NULL,
    claim_amount REAL NOT NULL CHECK(claim_amount > 0),
    incident_date TEXT NOT NULL,
    description TEXT NOT NULL,
    document_path TEXT,
    claim_status TEXT NOT NULL CHECK(claim_status IN ('Pending','Under Review','Approved','Rejected')),
    rejection_reason TEXT,
    created_date TEXT NOT NULL,
    updated_date TEXT NOT NULL,
    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE CASCADE,
    FOREIGN KEY(policy_id) REFERENCES policies(id) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS streamlit_login_tickets (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
"""


def init_db(db=None):
    close = db is None
    db = db or sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    sample_policies = db.execute("SELECT COUNT(*) FROM policies").fetchone()[0]
    if sample_policies == 0:
        db.executemany(
            "INSERT INTO policies (policy_name,category,description,premium_amount,coverage_amount,duration,status) VALUES (?,?,?,?,?,?,?)",
            [
                ("Essential Health", "Health Insurance", "Comprehensive everyday health coverage for individuals and families.", 249, 500000, 365, "Active"),
                ("LifeSecure Plus", "Life Insurance", "Long-term financial protection designed around your family's future.", 189, 1000000, 365, "Active"),
                ("AutoGuard Complete", "Vehicle Insurance", "Accident, theft and damage protection for everyday driving.", 329, 250000, 365, "Active"),
                ("TravelCare Global", "Travel Insurance", "International travel medical and trip disruption assistance.", 79, 100000, 30, "Active"),
            ],
        )
    admin = db.execute("SELECT id FROM users WHERE email = ?", ("admin@policypulse.com",)).fetchone()
    if not admin:
        db.execute(
            "INSERT INTO users (email,password_hash,role,created_date) VALUES (?,?,?,?)",
            ("admin@policypulse.com", generate_password_hash("Admin@123"), "Admin", datetime.now().isoformat()),
        )
    db.commit()
    if close:
        db.close()


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))
            if role and session.get("role") != role:
                flash("You do not have permission to access that page.", "danger")
                return redirect(url_for("customer_dashboard" if session.get("role") == "Customer" else "admin_dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def current_customer():
    if session.get("role") != "Customer":
        return None
    return get_db().execute("SELECT * FROM customers WHERE user_id = ?", (session["user_id"],)).fetchone()


def get_customer_dashboard_data(user_id):
    db = get_db()
    customer = db.execute(
        "SELECT id,full_name,email,phone,address,created_date FROM customers WHERE user_id=?",
        (user_id,),
    ).fetchone()
    if not customer:
        return None

    customer_id = customer["id"]
    stats = {
        "total": db.execute(
            "SELECT COUNT(*) FROM enrollments WHERE customer_id=?", (customer_id,)
        ).fetchone()[0],
        "active": db.execute(
            "SELECT COUNT(*) FROM enrollments WHERE customer_id=? AND status='Active'",
            (customer_id,),
        ).fetchone()[0],
        "claims": db.execute(
            "SELECT COUNT(*) FROM claims WHERE customer_id=?", (customer_id,)
        ).fetchone()[0],
        "pending": db.execute(
            "SELECT COUNT(*) FROM claims WHERE customer_id=? AND claim_status='Pending'",
            (customer_id,),
        ).fetchone()[0],
    }
    recent = [
        dict(row)
        for row in db.execute(
            "SELECT c.id,c.claim_amount,c.incident_date,c.claim_status,c.updated_date,p.policy_name "
            "FROM claims c JOIN policies p ON p.id=c.policy_id "
            "WHERE c.customer_id=? ORDER BY c.created_date DESC LIMIT 5",
            (customer_id,),
        ).fetchall()
    ]
    enrollments = [
        dict(row)
        for row in db.execute(
            "SELECT e.id,e.application_date,e.status,p.policy_name,p.category "
            "FROM enrollments e JOIN policies p ON p.id=e.policy_id "
            "WHERE e.customer_id=? ORDER BY e.application_date DESC LIMIT 4",
            (customer_id,),
        ).fetchall()
    ]
    return {
        "customer": dict(customer),
        "stats": stats,
        "recent": recent,
        "enrollments": enrollments,
    }


def valid_email(email):
    return "@" in email and "." in email.rsplit("@", 1)[-1]


def register_customer(full_name, email, phone, address, password, confirm_password):
    full_name, email, phone, address = (x.strip() if isinstance(x, str) else "" for x in (full_name, email, phone, address))
    if not all((full_name, email, phone, address, password, confirm_password)):
        raise ValueError("All fields are required.")
    if not valid_email(email):
        raise ValueError("Enter a valid email address.")
    if not phone.isdigit() or len(phone) < 7 or len(phone) > 15:
        raise ValueError("Enter a valid phone number containing 7 to 15 digits.")
    if len(password) < 8 or not any(c.isupper() for c in password) or not any(c.isdigit() for c in password):
        raise ValueError("Password must be at least 8 characters and include an uppercase letter and a number.")
    if password != confirm_password:
        raise ValueError("Passwords do not match.")
    db = get_db()
    if db.execute("SELECT id FROM users WHERE email = ?", (email.lower(),)).fetchone():
        raise ValueError("An account with this email already exists.")
    now = datetime.now().isoformat()
    cur = db.execute("INSERT INTO users (email,password_hash,role,created_date) VALUES (?,?,?,?)",
                      (email.lower(), generate_password_hash(password), "Customer", now))
    db.execute("INSERT INTO customers (user_id,full_name,email,phone,address,created_date) VALUES (?,?,?,?,?,?)",
               (cur.lastrowid, full_name, email.lower(), phone, address, now))
    db.commit()
    return cur.lastrowid


def authenticate(email, password):
    user = get_db().execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return None
    return user


def issue_streamlit_login_ticket(user_id):
    db = get_db()
    user = db.execute("SELECT id,role FROM users WHERE id=?", (user_id,)).fetchone()
    if not user or user["role"] not in ("Customer", "Admin"):
        raise ValueError("This account is no longer available. Please log in again.")

    now = datetime.now()
    expires_at = now + timedelta(minutes=5)
    ticket = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
    db.execute(
        "DELETE FROM streamlit_login_tickets WHERE expires_at<=?",
        (now.isoformat(),),
    )
    db.execute(
        "INSERT INTO streamlit_login_tickets (token_hash,user_id,expires_at) VALUES (?,?,?)",
        (token_hash, user["id"], expires_at.isoformat()),
    )
    db.commit()
    return ticket


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.before_request
def before_request():
    init_db(get_db())


@app.context_processor
def context():
    return {"now": datetime.now()}


@app.route("/")
def landing():
    policies = get_db().execute("SELECT * FROM policies WHERE status='Active' LIMIT 4").fetchall()
    return render_template("landing.html", policies=policies)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        try:
            register_customer(request.form.get("full_name"), request.form.get("email"), request.form.get("phone"),
                              request.form.get("address"), request.form.get("password"), request.form.get("confirm_password"))
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except (sqlite3.IntegrityError, ValueError) as exc:
            flash(str(exc), "danger")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = authenticate(request.form.get("email", ""), request.form.get("password", ""))
        if user:
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["email"] = user["email"]
            return redirect(url_for("admin_dashboard" if user["role"] == "Admin" else "customer_dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("auth.html", mode="login")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("landing"))


@app.route("/auth/streamlit/<ticket>")
def streamlit_login_bridge(ticket):
    db = get_db()
    token_hash = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
    now = datetime.now().isoformat()
    ticket_row = db.execute(
        "SELECT user_id FROM streamlit_login_tickets WHERE token_hash=?",
        (token_hash,),
    ).fetchone()
    updated = db.execute(
        "UPDATE streamlit_login_tickets SET consumed_at=? "
        "WHERE token_hash=? AND consumed_at IS NULL AND expires_at>?",
        (now, token_hash, now),
    ).rowcount
    if not ticket_row or updated != 1:
        db.rollback()
        flash("This sign-in link has expired or was already used. Please sign in again.", "warning")
        return redirect(url_for("login"))

    user = db.execute(
        "SELECT id,email,role FROM users WHERE id=?",
        (ticket_row["user_id"],),
    ).fetchone()
    if not user or user["role"] not in ("Customer", "Admin"):
        db.rollback()
        flash("This account is no longer available. Please sign in again.", "warning")
        return redirect(url_for("login"))

    db.commit()
    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["email"] = user["email"]
    return redirect(url_for("admin_dashboard" if user["role"] == "Admin" else "customer_dashboard"))


@app.route("/customer/dashboard")
@login_required("Customer")
def customer_dashboard():
    dashboard = get_customer_dashboard_data(session["user_id"])
    if dashboard is None:
        abort(404)
    return render_template("dashboard.html", **dashboard)


@app.route("/policies")
def policies():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    sql = "SELECT * FROM policies WHERE status='Active'"
    params = []
    if q:
        sql += " AND (policy_name LIKE ? OR description LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if category:
        sql += " AND category=?"
        params.append(category)
    sql += " ORDER BY policy_name"
    items = get_db().execute(sql, params).fetchall()
    categories = [r[0] for r in get_db().execute("SELECT DISTINCT category FROM policies WHERE status='Active'").fetchall()]
    return render_template("policies.html", policies=items, categories=categories, q=q, category=category)


@app.route("/policies/<int:policy_id>")
def policy_detail(policy_id):
    policy = get_db().execute("SELECT * FROM policies WHERE id=? AND status='Active'", (policy_id,)).fetchone()
    if not policy:
        flash("Policy not found or inactive.", "danger")
        return redirect(url_for("policies"))
    existing = None
    if "user_id" in session:
        customer = current_customer()
        if customer:
            existing = get_db().execute("SELECT id,status FROM enrollments WHERE customer_id=? AND policy_id=?",
                                        (customer["id"], policy_id)).fetchone()
    return render_template("policy_detail.html", policy=policy, existing=existing)


@app.route("/policies/<int:policy_id>/apply", methods=["POST"])
@login_required("Customer")
def apply_policy(policy_id):
    db = get_db()
    policy = db.execute("SELECT * FROM policies WHERE id=? AND status='Active'", (policy_id,)).fetchone()
    if not policy:
        flash("This policy is not available.", "danger")
        return redirect(url_for("policies"))
    customer = current_customer()
    if db.execute("SELECT id FROM enrollments WHERE customer_id=? AND policy_id=?", (customer["id"], policy_id)).fetchone():
        flash("You have already applied for this policy.", "warning")
        return redirect(url_for("policy_detail", policy_id=policy_id))
    db.execute("INSERT INTO enrollments (customer_id,policy_id,application_date,status) VALUES (?,?,?,?)",
               (customer["id"], policy_id, datetime.now().isoformat(), "Pending"))
    db.commit()
    flash("Policy application submitted.", "success")
    return redirect(url_for("my_policies"))


@app.route("/customer/policies")
@login_required("Customer")
def my_policies():
    customer = current_customer()
    items = get_db().execute(
        "SELECT e.*, p.policy_name,p.category,p.premium_amount,p.coverage_amount,p.duration "
        "FROM enrollments e JOIN policies p ON p.id=e.policy_id WHERE e.customer_id=? ORDER BY e.application_date DESC",
        (customer["id"],)).fetchall()
    return render_template("dashboard.html", view="my_policies", enrollments=items, customer=customer)


@app.route("/customer/claims/new", methods=["GET", "POST"])
@login_required("Customer")
def submit_claim():
    customer = current_customer()
    db = get_db()
    eligible = db.execute(
        "SELECT e.id,p.id AS policy_id,p.policy_name,p.coverage_amount FROM enrollments e "
        "JOIN policies p ON p.id=e.policy_id WHERE e.customer_id=? AND e.status='Active'",
        (customer["id"],)).fetchall()
    if request.method == "POST":
        policy_id = request.form.get("policy_id")
        try:
            amount = float(request.form.get("claim_amount", ""))
        except ValueError:
            flash("Enter a valid claim amount.", "danger")
            return render_template("claim_form.html", eligible=eligible)
        incident = request.form.get("incident_date", "")
        description = request.form.get("description", "").strip()
        policy = next((p for p in eligible if str(p["policy_id"]) == policy_id), None)
        if not policy:
            flash("Select an eligible active policy.", "danger")
        elif amount <= 0:
            flash("Claim amount must be greater than zero.", "danger")
        elif amount > policy["coverage_amount"]:
            flash("Claim amount exceeds the policy coverage limit.", "danger")
        elif not incident or not description:
            flash("Incident date and description are required.", "danger")
        else:
            try:
                if datetime.strptime(incident, "%Y-%m-%d").date() > date.today():
                    raise ValueError
            except ValueError:
                flash("Incident date cannot be invalid or in the future.", "danger")
                return render_template("claim_form.html", eligible=eligible)
            document_path = None
            file = request.files.get("document")
            if file and file.filename:
                if not allowed_file(file.filename):
                    flash("Only PDF, JPG, and PNG documents are allowed.", "danger")
                    return render_template("claim_form.html", eligible=eligible)
                UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
                filename = f"{secrets.token_hex(12)}_{secure_filename(file.filename)}"
                file.save(UPLOAD_FOLDER / filename)
                document_path = filename
            now = datetime.now().isoformat()
            db.execute(
                "INSERT INTO claims (customer_id,policy_id,claim_amount,incident_date,description,document_path,claim_status,created_date,updated_date) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (customer["id"], policy_id, amount, incident, description, document_path, "Pending", now, now))
            db.commit()
            flash("Claim submitted successfully.", "success")
            return redirect(url_for("my_claims"))
    return render_template("claim_form.html", eligible=eligible)


@app.route("/customer/claims")
@login_required("Customer")
def my_claims():
    customer = current_customer()
    items = get_db().execute(
        "SELECT c.*,p.policy_name FROM claims c JOIN policies p ON p.id=c.policy_id "
        "WHERE c.customer_id=? ORDER BY c.created_date DESC", (customer["id"],)).fetchall()
    return render_template("dashboard.html", view="my_claims", claims=items, customer=customer)


@app.route("/customer/profile", methods=["GET", "POST"])
@login_required("Customer")
def profile():
    customer = current_customer()
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        if not all((full_name, phone, address)):
            flash("Full name, phone and address are required.", "danger")
        elif not phone.isdigit() or len(phone) < 7 or len(phone) > 15:
            flash("Enter a valid phone number.", "danger")
        else:
            get_db().execute("UPDATE customers SET full_name=?,phone=?,address=? WHERE id=?",
                             (full_name, phone, address, customer["id"]))
            get_db().commit()
            flash("Profile updated.", "success")
            customer = current_customer()
    return render_template("dashboard.html", view="profile", customer=customer)


@app.route("/admin")
@app.route("/admin/dashboard")
@login_required("Admin")
def admin_dashboard():
    db = get_db()
    stats = {row[0]: row[1] for row in [
        ("customers", db.execute("SELECT COUNT(*) FROM customers").fetchone()[0]),
        ("policies", db.execute("SELECT COUNT(*) FROM policies").fetchone()[0]),
        ("enrollments", db.execute("SELECT COUNT(*) FROM enrollments").fetchone()[0]),
        ("claims", db.execute("SELECT COUNT(*) FROM claims").fetchone()[0]),
        ("pending_claims", db.execute("SELECT COUNT(*) FROM claims WHERE claim_status='Pending'").fetchone()[0]),
        ("approved_claims", db.execute("SELECT COUNT(*) FROM claims WHERE claim_status='Approved'").fetchone()[0]),
        ("rejected_claims", db.execute("SELECT COUNT(*) FROM claims WHERE claim_status='Rejected'").fetchone()[0]),
    ]}
    recent_claims = db.execute(
        "SELECT c.*,cu.full_name,p.policy_name FROM claims c JOIN customers cu ON cu.id=c.customer_id "
        "JOIN policies p ON p.id=c.policy_id ORDER BY c.created_date DESC LIMIT 5").fetchall()
    return render_template("admin.html", view="dashboard", stats=stats, recent_claims=recent_claims)


@app.route("/admin/customers")
@login_required("Admin")
def admin_customers():
    q = request.args.get("q", "").strip()
    sql = "SELECT c.*,u.created_date FROM customers c JOIN users u ON u.id=c.user_id"
    params = []
    if q:
        sql += " WHERE c.full_name LIKE ? OR c.email LIKE ?"
        params = [f"%{q}%", f"%{q}%"]
    sql += " ORDER BY c.full_name"
    customers = get_db().execute(sql, params).fetchall()
    return render_template("admin.html", view="customers", customers=customers, q=q)


@app.route("/admin/policies", methods=["GET", "POST"])
@login_required("Admin")
def admin_policies():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "delete":
            policy_id = request.form.get("policy_id")
            if db.execute("SELECT id FROM enrollments WHERE policy_id=?", (policy_id,)).fetchone():
                flash("Policy cannot be deleted because it has enrollment history.", "danger")
            else:
                db.execute("DELETE FROM policies WHERE id=?", (policy_id,))
                db.commit()
                flash("Policy deleted.", "success")
        else:
            policy_id = request.form.get("policy_id")
            fields = (request.form.get("policy_name","").strip(), request.form.get("category","").strip(),
                      request.form.get("description","").strip(), request.form.get("premium_amount",""),
                      request.form.get("coverage_amount",""), request.form.get("duration",""),
                      request.form.get("status","Active"))
            try:
                if not fields[0] or not fields[1] or not fields[2]:
                    raise ValueError("Policy name, category and description are required.")
                premium = float(fields[3]); coverage = float(fields[4]); duration = int(fields[5])
                if premium < 0 or coverage <= 0 or duration <= 0:
                    raise ValueError("Premium, coverage and duration must be positive.")
                if action == "add":
                    db.execute("INSERT INTO policies (policy_name,category,description,premium_amount,coverage_amount,duration,status) VALUES (?,?,?,?,?,?,?)",
                               (fields[0],fields[1],fields[2],premium,coverage,duration,fields[6]))
                    flash("Policy created.", "success")
                else:
                    db.execute("UPDATE policies SET policy_name=?,category=?,description=?,premium_amount=?,coverage_amount=?,duration=?,status=? WHERE id=?",
                               (fields[0],fields[1],fields[2],premium,coverage,duration,fields[6],policy_id))
                    flash("Policy updated.", "success")
                db.commit()
            except (ValueError, sqlite3.IntegrityError) as exc:
                flash(str(exc), "danger")
    policies = [
        dict(policy)
        for policy in db.execute("SELECT * FROM policies ORDER BY policy_name").fetchall()
    ]
    return render_template("admin.html", view="policies", policies=policies)


@app.route("/admin/enrollments", methods=["GET", "POST"])
@login_required("Admin")
def admin_enrollments():
    db = get_db()
    if request.method == "POST":
        enrollment_id = request.form.get("enrollment_id")
        status = request.form.get("status")
        if status not in ("Pending","Active","Rejected","Expired"):
            flash("Invalid enrollment status.", "danger")
        else:
            enrollment = db.execute("SELECT * FROM enrollments WHERE id=?", (enrollment_id,)).fetchone()
            if not enrollment:
                flash("Enrollment not found.", "danger")
            else:
                start = end = None
                if status == "Active":
                    policy = db.execute("SELECT duration FROM policies WHERE id=?", (enrollment["policy_id"],)).fetchone()
                    start = date.today().isoformat()
                    end = (date.today() + timedelta(days=policy["duration"])).isoformat()
                db.execute("UPDATE enrollments SET status=?,start_date=?,end_date=? WHERE id=?",
                           (status,start if status=="Active" else enrollment["start_date"],end if status=="Active" else enrollment["end_date"],enrollment_id))
                db.commit()
                flash("Enrollment status updated.", "success")
    items = db.execute(
        "SELECT e.*,c.full_name,c.email,p.policy_name FROM enrollments e "
        "JOIN customers c ON c.id=e.customer_id JOIN policies p ON p.id=e.policy_id ORDER BY e.application_date DESC").fetchall()
    return render_template("admin.html", view="enrollments", enrollments=items)


@app.route("/admin/claims", methods=["GET", "POST"])
@login_required("Admin")
def admin_claims():
    db = get_db()
    if request.method == "POST":
        claim_id = request.form.get("claim_id")
        status = request.form.get("status")
        reason = request.form.get("rejection_reason", "").strip()
        claim = db.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if not claim:
            flash("Claim not found.", "danger")
        elif status not in ("Pending","Under Review","Approved","Rejected"):
            flash("Invalid claim status.", "danger")
        elif status == "Rejected" and not reason:
            flash("A rejection reason is required.", "danger")
        elif claim["claim_status"] == "Approved" and status != "Approved":
            flash("An approved claim cannot be changed.", "danger")
        else:
            db.execute("UPDATE claims SET claim_status=?,rejection_reason=?,updated_date=? WHERE id=?",
                       (status, reason if status=="Rejected" else None, datetime.now().isoformat(), claim_id))
            db.commit()
            flash("Claim status updated.", "success")
    items = [
        dict(claim)
        for claim in db.execute(
        "SELECT c.*,cu.full_name,cu.email,p.policy_name,p.coverage_amount FROM claims c "
        "JOIN customers cu ON cu.id=c.customer_id JOIN policies p ON p.id=c.policy_id ORDER BY c.created_date DESC"
        ).fetchall()
    ]
    return render_template("admin.html", view="claims", claims=items)


@app.route("/uploads/<path:filename>")
@login_required()
def uploaded_file(filename):
    claim = get_db().execute("SELECT c.id FROM claims c JOIN customers cu ON cu.id=c.customer_id "
                             "JOIN users u ON u.id=cu.user_id WHERE c.document_path=?",
                             (filename,)).fetchone()
    if not claim:
        return "Not found", 404
    if session.get("role") == "Admin":
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)
    customer = current_customer()
    owned = get_db().execute("SELECT id FROM claims WHERE document_path=? AND customer_id=?", (filename, customer["id"])).fetchone()
    if not owned:
        return "Forbidden", 403
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.errorhandler(404)
def not_found(error):
    return render_template("auth.html", mode="404"), 404


@app.errorhandler(413)
def too_large(error):
    flash("The uploaded file exceeds the 5 MB size limit.", "danger")
    return redirect(request.referrer or url_for("submit_claim"))


if __name__ == "__main__":
    UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
    init_db()
    app.run(debug=True)
