"""Authentication and role-based access control backed by PostgreSQL."""
import os
import datetime
import hashlib
import hmac
import base64

from dotenv import load_dotenv

load_dotenv()

import jwt
import psycopg
from psycopg.rows import dict_row
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is required. Set it to your PostgreSQL connection string "
        "before starting the API."
    )

SECRET_KEY = os.environ.get(
    "AUTH_SECRET_KEY",
    "dev-secret-key-change-in-production-6f8a1c2d9e",
)
ALGORITHM = "HS256"
TOKEN_EXPIRY_HOURS = 8
VALID_ROLES = {"admin", "faculty"}
MIN_PASSWORD_LENGTH = 6
security = HTTPBearer()

FACULTY_ASSIGNMENTS = {
    "CSE_1_1000": {
        "department": "CSE", "student_start": 1, "student_end": 1000,
        "label": "CSE — Students 1-1000",
    },
    "ECE_1001_2000": {
        "department": "ECE", "student_start": 1001, "student_end": 2000,
        "label": "ECE — Students 1001-2000",
    },
    "IT_2001_3000": {
        "department": "IT", "student_start": 2001, "student_end": 3000,
        "label": "IT — Students 2001-3000",
    },
    "EEE_3001_4000": {
        "department": "EEE", "student_start": 3001, "student_end": 4000,
        "label": "EEE — Students 3001-4000",
    },
}


def get_db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    """Create the PostgreSQL users table and seed the default admin."""
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGSERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL,
                full_name TEXT,
                department TEXT,
                student_start INTEGER,
                student_end INTEGER
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_role
            ON users(role)
        """)
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_faculty_student_range
            ON users(student_start, student_end)
            WHERE role = 'faculty'
        """)

        # Migrate legacy faculty ranges if this database ever contains
        # accounts from the old 50-student scheme.
        legacy_to_new = {
            (1, 50): ("CSE", 1, 1000),
            (51, 100): ("ECE", 1001, 2000),
            (101, 150): ("IT", 2001, 3000),
            (151, 200): ("EEE", 3001, 4000),
        }
        for (old_start, old_end), (department, new_start, new_end) in legacy_to_new.items():
            conn.execute(
                """
                UPDATE users
                SET department=%s, student_start=%s, student_end=%s
                WHERE role='faculty'
                  AND student_start=%s AND student_end=%s
                """,
                (department, new_start, new_end, old_start, old_end),
            )

        # Remove invalid faculty ranges while preserving valid assignments.
        valid_ranges = {
            (a["student_start"], a["student_end"])
            for a in FACULTY_ASSIGNMENTS.values()
        }
        rows = conn.execute(
            """
            SELECT id, student_start, student_end
            FROM users
            WHERE role='faculty' AND student_start IS NOT NULL
            """
        ).fetchall()
        for row in rows:
            if (row["student_start"], row["student_end"]) not in valid_ranges:
                conn.execute("DELETE FROM users WHERE id=%s", (row["id"],))

        # Remove the old built-in demo faculty account.
        conn.execute(
            "DELETE FROM users WHERE username=%s AND role='faculty'",
            ("faculty",),
        )

        count = conn.execute(
            "SELECT COUNT(*) AS n FROM users"
        ).fetchone()["n"]

        if count == 0:
            create_user(
                "admin",
                "admin123",
                "admin",
                "System Administrator",
                conn=conn,
            )
            print("Default admin: admin / admin123")


def hash_password(password: str) -> str:
    iterations = 310_000
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, password_hash: str) -> bool:
    try:
        scheme, iterations, salt_b64, digest_b64 = password_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iterations)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_user(
    username: str,
    password: str,
    role: str,
    full_name: str = "",
    assignment_key: str | None = None,
    conn=None,
):
    username = username.strip()
    full_name = full_name.strip() or username

    if role not in VALID_ROLES:
        raise ValueError(f"role must be one of {sorted(VALID_ROLES)}")
    if not username:
        raise ValueError("Username is required.")

    department = None
    student_start = None
    student_end = None

    if role == "faculty":
        if assignment_key not in FACULTY_ASSIGNMENTS:
            raise ValueError("A valid faculty assignment is required.")
        assignment = FACULTY_ASSIGNMENTS[assignment_key]
        department = assignment["department"]
        student_start = assignment["student_start"]
        student_end = assignment["student_end"]

    if conn is None:
        with get_db() as conn:
            return create_user(
                username, password, role, full_name, assignment_key, conn=conn
            )

    if role == "faculty":
        taken = conn.execute(
            """
            SELECT 1 FROM users
            WHERE role='faculty' AND student_start=%s AND student_end=%s
            LIMIT 1
            """,
            (student_start, student_end),
        ).fetchone()
        if taken:
            raise ValueError("faculty assignment already exists")

    conn.execute(
        """
        INSERT INTO users (
            username, password_hash, role, created_at,
            full_name, department, student_start, student_end
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            username,
            hash_password(password),
            role,
            datetime.datetime.utcnow().isoformat(),
            full_name,
            department,
            student_start,
            student_end,
        ),
    )

    return {
        "username": username,
        "full_name": full_name,
        "role": role,
        "department": department,
        "student_start": student_start,
        "student_end": student_end,
    }


def update_password(username: str, new_password: str) -> bool:
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE users SET password_hash=%s WHERE username=%s",
            (hash_password(new_password), username),
        )
        return cur.rowcount > 0


def delete_user(username: str) -> bool:
    with get_db() as conn:
        cur = conn.execute(
            "DELETE FROM users WHERE username=%s AND role='faculty'",
            (username,),
        )
        return cur.rowcount > 0


def list_users() -> list:
    with get_db() as conn:
        rows = conn.execute("""
            SELECT username, full_name, role, department,
                   student_start, student_end, created_at
            FROM users
            ORDER BY CASE WHEN role='admin' THEN 0 ELSE 1 END, created_at ASC
        """).fetchall()

    result = []
    for row in rows:
        item = dict(row)
        item["assignment"] = None
        if item["student_start"] is not None:
            item["assignment"] = (
                f"{item['department']} — Students "
                f"{item['student_start']}-{item['student_end']}"
            )
        result.append(item)
    return result


def authenticate_user(username: str, password: str):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username=%s",
            (username.strip(),),
        ).fetchone()

    if row is None or not verify_password(password, row["password_hash"]):
        return None

    return {
        "id": row["id"],
        "username": row["username"],
        "full_name": row["full_name"] or row["username"],
        "role": row["role"],
        "department": row["department"],
        "student_start": row["student_start"],
        "student_end": row["student_end"],
    }


def create_access_token(user: dict) -> str:
    now = datetime.datetime.utcnow()
    payload = {
        "sub": user["username"],
        "role": user["role"],
        "iat": now,
        "exp": now + datetime.timedelta(hours=TOKEN_EXPIRY_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired — please log in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid authentication token.")


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    payload = decode_access_token(credentials.credentials)
    username = payload.get("sub")

    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username=%s",
            (username,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=401, detail="Account no longer exists.")

    return {
        "id": row["id"],
        "username": row["username"],
        "full_name": row["full_name"] or row["username"],
        "role": row["role"],
        "department": row["department"],
        "student_start": row["student_start"],
        "student_end": row["student_end"],
    }


def require_role(*roles):
    def dependency(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "This action requires one of the following roles: "
                    + ", ".join(roles)
                    + "."
                ),
            )
        return user
    return dependency
