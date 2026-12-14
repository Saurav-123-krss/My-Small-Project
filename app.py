import os
import psycopg
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

from flask import Flask, render_template, request, url_for, redirect, send_from_directory
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = "/tmp/passport_uploads"

#Database configuration
DATABASE_URL = os.environ.get("DATABASE_URL")

def get_db_connection():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL environment variable is not set")
    return psycopg.connect(DATABASE_URL)

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10MB max upload

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

PAGE_SIZES = {
    "A4": {"width_mm": 210, "height_mm": 297},
    "Letter": {"width_mm": 216, "height_mm": 279},
    "4x6": {"width_mm": 102, "height_mm": 152},
    "5x7": {"width_mm": 127, "height_mm": 178},
}

#Create user
def create_user(name, email, password):
    hashed_password = generate_password_hash(password)

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users
                (name, email, password, created_at)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    name,
                    email.lower(),
                    hashed_password,
                    datetime.utcnow().isoformat()
                )
            )
        
#Test database connection    
def test_db_connection():
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version();")
                version = cur.fetchone()

                print("PostgreSQL Connected Successfully!")
                print(version[0])
                
    except Exception as e:
        print("Database Connection Failed!")
        print(e)

# Get user
def get_user_by_email(email):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, password
                FROM users
                WHERE email = %s
                """,
                (email.lower(),)
            )
            return cur.fetchone()

#Log Visitor
def log_visit():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO visits (visited_at)
                VALUES (%s)
                """,
                (datetime.utcnow().isoformat(),)
            )

#Count Visitor
def get_visit_count():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM visits")
            return cur.fetchone()[0]

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/css/<path:filename>")
def public_css(filename):
    return send_from_directory(
        os.path.join(BASE_DIR, "public", "css"),
        filename
    )

@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        filename
    )


@app.route("/", methods=["GET"])
def home():
    log_visit()
    visitor_count = get_visit_count()
    return render_template(
        "index.html",
        visitor_count=visitor_count,
        uploaded_image=None,
        selected_prints=4,
        selected_page_size="A4",
        page_sizes=PAGE_SIZES.keys(),
    )


@app.route("/profile", methods=["GET"])
def profile():
    return render_template(
        "profile.html",
        page_title="Profile",
        heading="Your Profile",
        subtitle="Manage your account details and workflow preferences.",
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    message = None
    error = None

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        if not email or not password:
            error = "Please provide both email and password."
        else:
            user = get_user_by_email(email)
            if not user:
                error = "Account not found. Please create an account first."
            elif not check_password_hash(user[3], password):
                error = "Incorrect password."
            else:
                return redirect(url_for("home"))

    return render_template(
        "login.html",
        page_title="Login",
        heading="Welcome Back",
        subtitle="Login to continue managing passport photo print workflows.",
        message=message,
        error=error,
    )


@app.route("/create-account", methods=["GET", "POST"])
def create_account():
    message = None
    error = None

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        if not name or not email or not password:
            error = "All fields are required."
        elif "@" not in email:
            error = "Please enter a valid email address."
        else:
            try:
                create_user(name, email, password)
                return redirect(url_for("home"))
            except psycopg.errors.UniqueViolation:
                error = "This email is already registered. Please login instead."

    return render_template(
        "create_account.html",
        page_title="Create Account",
        heading="Create Your Account",
        subtitle="Set up your account to save customer workflows.",
        message=message,
        error=error,
    )


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        return redirect(url_for("home"))

    return render_template(
        "signup.html",
        page_title="Sign Up",
        heading="Sign Up",
        subtitle="Quick registration for new users.",
    )


@app.route("/process", methods=["POST"])
def process():
    log_visit()
    visitor_count = get_visit_count()

    prints = int(request.form.get("prints", 4))
    page_size = request.form.get("page_size", "A4")

    file = request.files.get("photo")
    if not file or file.filename == "":
        return render_template(
            "index.html",
            visitor_count=visitor_count,
            error="Please upload a photo first.",
            uploaded_image=None,
            selected_prints=prints,
            selected_page_size=page_size,
            page_sizes=PAGE_SIZES.keys(),
        )

    if not allowed_file(file.filename):
        return render_template(
            "index.html",
            visitor_count=visitor_count,
            error="Invalid file type. Please upload PNG/JPG/JPEG/WEBP.",
            uploaded_image=None,
            selected_prints=prints,
            selected_page_size=page_size,
            page_sizes=PAGE_SIZES.keys(),
        )

    filename = secure_filename(file.filename)

    timestamped_name = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{filename}"

    save_path = os.path.join(app.config["UPLOAD_FOLDER"], timestamped_name)

    file.save(save_path)

    uploaded_image = url_for(
      "uploaded_file",
       filename=timestamped_name
)

    return render_template(
        "index.html",
        visitor_count=visitor_count,
        uploaded_image=uploaded_image,
        selected_prints=prints,
        selected_page_size=page_size,
        page_sizes=PAGE_SIZES.keys(),
        page_meta=PAGE_SIZES.get(page_size, PAGE_SIZES["A4"]),
    )


os.makedirs(UPLOAD_FOLDER, exist_ok=True)

if __name__ == "__main__":
    test_db_connection()
    app.run(debug=True)
