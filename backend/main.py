import io
import sys
import json
from pathlib import Path
import re
import psycopg
import numpy as np
import pandas as pd
import joblib
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from common.features import (
    compute_student_features, FEATURE_COLUMNS, classify_risk, N_HISTORICAL_MONTHS,
)
from backend.auth import (
    init_db, authenticate_user, create_access_token, get_current_user, require_role,
    create_user, update_password, delete_user, list_users, VALID_ROLES,
    FACULTY_ASSIGNMENTS, MIN_PASSWORD_LENGTH,
)

DATA_PATH = PROJECT_ROOT / "data" / "attendance_raw.csv"
MODEL_PATH = PROJECT_ROOT / "model" / "attendance_model.joblib"
REPORT_PATH = PROJECT_ROOT / "model" / "eval_report.json"
FORECAST_CACHE_PATH = PROJECT_ROOT / "data" / "forecast_cache.json"

app = FastAPI(
    title="Student Attendance Prediction API",
    description="Predicts a student's Month 6 attendance from Months 1-5 history.",
    version="1.1",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
init_db()
_state = {"df": None, "model": None, "forecast_cache": None, "use_static_cache": True}


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterFacultyRequest(BaseModel):
    full_name: str
    username: str
    password: str
    assignment_key: str


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: str
    full_name: str = ""
    assignment_key: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ResetPasswordRequest(BaseModel):
    new_password: str


def student_number(student_id: str):
    match = re.fullmatch(r"STU(\d+)", str(student_id).upper())
    return int(match.group(1)) if match else None


def get_student_department(student_id: str):
    n = student_number(student_id)
    if n is None: return "Unknown"
    if 1 <= n <= 1000: return "CSE"
    if 1001 <= n <= 2000: return "ECE"
    if 2001 <= n <= 3000: return "IT"
    if 3001 <= n <= 4000: return "EEE"
    return "Unknown"


def get_student_group(student_id: str):
    n = student_number(student_id)
    if n is None: return "Unknown"
    if 1 <= n <= 1000: return "CSE — Students 1-1000"
    if 1001 <= n <= 2000: return "ECE — Students 1001-2000"
    if 2001 <= n <= 3000: return "IT — Students 2001-3000"
    if 3001 <= n <= 4000: return "EEE — Students 3001-4000"
    return "Unknown"


def apply_faculty_scope(df, current_user):
    if current_user["role"] == "admin":
        return df
    start, end = current_user.get("student_start"), current_user.get("student_end")
    if start is None or end is None:
        raise HTTPException(status_code=403, detail="This faculty account has not been assigned a student group yet.")
    mask = df["student_id"].map(lambda sid: (n := student_number(sid)) is not None and start <= n <= end)
    return df[mask].copy()


def enrich_forecast(result):
    if result is not None:
        result["department"] = get_student_department(result["student_id"])
        result["faculty_group"] = get_student_group(result["student_id"])
    return result


# ---------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------

@app.get("/auth/faculty-slots")
def faculty_slots():
    users = list_users()
    taken = {(u["student_start"], u["student_end"]) for u in users if u["role"] == "faculty" and u["student_start"] is not None}
    return {"slots": [
        {
            "key": key,
            "label": a["label"],
            "department": a["department"],
            "student_start": a["student_start"],
            "student_end": a["student_end"],
            "available": (a["student_start"], a["student_end"]) not in taken,
        }
        for key, a in FACULTY_ASSIGNMENTS.items()
    ]}


@app.post("/auth/login")
def login(payload: LoginRequest):
    user = authenticate_user(payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    return {
        "access_token": create_access_token(user), "token_type": "bearer",
        "username": user["username"], "full_name": user["full_name"], "role": user["role"],
        "department": user["department"], "student_start": user["student_start"], "student_end": user["student_end"],
    }


@app.post("/auth/register")
def register_faculty(payload: RegisterFacultyRequest):
    if len(payload.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if payload.assignment_key not in FACULTY_ASSIGNMENTS:
        raise HTTPException(status_code=400, detail="Invalid faculty assignment.")
    try:
        return create_user(payload.username, payload.password, "faculty", payload.full_name, payload.assignment_key)
    except (psycopg.errors.UniqueViolation, ValueError):
        raise HTTPException(status_code=409, detail="This faculty ID already exists or this student group has already been assigned to another faculty account.")


@app.get("/auth/me")
def me(current_user: dict = Depends(get_current_user)):
    return current_user


@app.post("/auth/users")
def add_user(payload: CreateUserRequest, current_user: dict = Depends(require_role("admin"))):
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"role must be one of {sorted(VALID_ROLES)}")
    if len(payload.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if payload.role == "faculty" and not payload.assignment_key:
        raise HTTPException(status_code=400, detail="Faculty accounts require a student group.")
    try:
        return create_user(payload.username, payload.password, payload.role, payload.full_name, payload.assignment_key)
    except (psycopg.errors.UniqueViolation, ValueError) as e:
        raise HTTPException(status_code=409 if isinstance(e, psycopg.errors.UniqueViolation) else 400, detail=str(e))


@app.get("/auth/users")
def get_users(current_user: dict = Depends(require_role("admin"))):
    return {"users": list_users()}


@app.delete("/auth/users/{username}")
def remove_faculty(username: str, current_user: dict = Depends(require_role("admin"))):
    if username == current_user["username"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own admin account.")
    if not delete_user(username):
        raise HTTPException(status_code=404, detail="Faculty account not found.")
    return {"status": "ok", "message": f"Faculty account '{username}' deleted."}


@app.post("/auth/change-password")
def change_password(payload: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    if authenticate_user(current_user["username"], payload.current_password) is None:
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if len(payload.new_password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"New password must be at least {MIN_PASSWORD_LENGTH} characters.")
    update_password(current_user["username"], payload.new_password)
    return {"status": "ok"}


@app.post("/auth/users/{username}/reset-password")
def admin_reset_password(username: str, payload: ResetPasswordRequest, current_user: dict = Depends(require_role("admin"))):
    if len(payload.new_password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"New password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if not update_password(username, payload.new_password):
        raise HTTPException(status_code=404, detail=f"Unknown username: {username}")
    return {"status": "ok"}


# ---------------------------------------------------------------------
# Model/data helpers
# ---------------------------------------------------------------------

def get_model():
    if _state["model"] is None:
        _state["model"] = joblib.load(MODEL_PATH)
    return _state["model"]


def get_data():
    if _state["df"] is None:
        _state["df"] = pd.read_csv(DATA_PATH, parse_dates=["date"]).sort_values(["student_id", "date"])
    return _state["df"]


def split_into_months(present_arr, n_months):
    n = len(present_arr)
    boundaries = np.linspace(0, n, n_months + 1).astype(int)
    return [present_arr[boundaries[i]:boundaries[i + 1]] for i in range(n_months)]


def predict_student(sid, df, model):
    g = df[df["student_id"] == sid].sort_values("date")
    present = g["present"].values
    chunks = split_into_months(present, N_HISTORICAL_MONTHS)
    if any(len(c) == 0 for c in chunks): return None
    feat = compute_student_features(chunks)
    if feat is None: return None
    row = pd.DataFrame([feat])[FEATURE_COLUMNS]
    pred = float(np.clip(model.predict(row)[0], 0, 1))
    return {
        "student_id": sid,
        "month_1_attendance": round(feat["month_1_attendance"], 4),
        "month_2_attendance": round(feat["month_2_attendance"], 4),
        "month_3_attendance": round(feat["month_3_attendance"], 4),
        "month_4_attendance": round(feat["month_4_attendance"], 4),
        "month_5_attendance": round(feat["month_5_attendance"], 4),
        "overall_attendance": round(feat["overall_attendance"], 4),
        "recent_attendance": round(feat["recent_attendance"], 4),
        "attendance_trend": round(feat["attendance_trend"], 4),
        "attendance_volatility": round(feat["attendance_volatility"], 4),
        "absence_count": feat["absence_count"],
        "absence_streak": feat["absence_streak"],
        "predicted_month_6_attendance": round(pred, 4),
        "risk_level": classify_risk(pred),
    }


# ---------------------------------------------------------------------
# Cached forecast helpers
# ---------------------------------------------------------------------

def build_forecast_cache():
    """Load the bundled forecast cache when available; otherwise generate it."""
    if _state["forecast_cache"] is not None:
        return _state["forecast_cache"]

    # The bundled cache makes the application independent of local
    # scikit-learn/model-runtime differences during normal startup.
    if _state.get("use_static_cache", True) and FORECAST_CACHE_PATH.exists():
        try:
            with open(FORECAST_CACHE_PATH, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if isinstance(cached, list) and len(cached) == 4000:
                _state["forecast_cache"] = cached
                return cached
        except Exception:
            pass

    df, model = get_data(), get_model()
    rows = []
    for sid, group in df.groupby("student_id", sort=True):
        present = group.sort_values("date")["present"].to_numpy()
        chunks = split_into_months(present, N_HISTORICAL_MONTHS)
        if any(len(c) == 0 for c in chunks):
            continue
        feat = compute_student_features(chunks)
        if feat is not None:
            rows.append((sid, feat))

    if not rows:
        return []

    feature_frame = pd.DataFrame([feat for _, feat in rows])[FEATURE_COLUMNS]
    predictions = np.clip(model.predict(feature_frame), 0, 1)
    results = []
    for (sid, feat), pred in zip(rows, predictions):
        result = {
            "student_id": sid,
            "month_1_attendance": round(feat["month_1_attendance"], 4),
            "month_2_attendance": round(feat["month_2_attendance"], 4),
            "month_3_attendance": round(feat["month_3_attendance"], 4),
            "month_4_attendance": round(feat["month_4_attendance"], 4),
            "month_5_attendance": round(feat["month_5_attendance"], 4),
            "overall_attendance": round(feat["overall_attendance"], 4),
            "recent_attendance": round(feat["recent_attendance"], 4),
            "attendance_trend": round(feat["attendance_trend"], 4),
            "attendance_volatility": round(feat["attendance_volatility"], 4),
            "absence_count": feat["absence_count"],
            "absence_streak": feat["absence_streak"],
            "predicted_month_6_attendance": round(float(pred), 4),
            "risk_level": classify_risk(float(pred)),
        }
        enrich_forecast(result)
        results.append(result)

    _state["forecast_cache"] = results
    return results


def visible_forecasts(current_user):
    results = build_forecast_cache()
    if current_user["role"] == "admin":
        return results
    start, end = current_user.get("student_start"), current_user.get("student_end")
    if start is None or end is None:
        raise HTTPException(status_code=403, detail="This faculty account has not been assigned a student group yet.")
    return [r for r in results if start <= (student_number(r["student_id"]) or -1) <= end]


# ---------------------------------------------------------------------
# Data endpoints
# ---------------------------------------------------------------------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/students")
def list_students(current_user: dict = Depends(get_current_user)):
    visible = apply_faculty_scope(get_data(), current_user)
    ids = sorted(visible["student_id"].unique().tolist())
    return {
        "student_ids": ids,
        "students": [{"student_id": sid, "department": get_student_department(sid), "faculty_group": get_student_group(sid)} for sid in ids],
        "count": len(ids),
    }


@app.get("/forecast/{student_id}")
def forecast_one(student_id: str, current_user: dict = Depends(get_current_user)):
    df, model = get_data(), get_model()
    if student_id not in df["student_id"].values:
        raise HTTPException(status_code=404, detail=f"Unknown student_id: {student_id}")
    visible = apply_faculty_scope(df, current_user)
    if student_id not in visible["student_id"].values:
        raise HTTPException(status_code=404, detail="Student not available for this faculty account.")
    result = predict_student(student_id, df, model)
    if result is None:
        raise HTTPException(status_code=422, detail="Not enough historical data (need 5 non-empty months) to predict this student.")
    return enrich_forecast(result)


@app.get("/forecast")
def forecast_all(current_user: dict = Depends(get_current_user)):
    results = visible_forecasts(current_user)
    return {"count": len(results), "forecasts": results}


@app.get("/overview")
def overview(current_user: dict = Depends(get_current_user)):
    forecasts = visible_forecasts(current_user)
    if not forecasts:
        raise HTTPException(status_code=500, detail="No forecasts could be generated.")
    fdf = pd.DataFrame(forecasts)
    risk_counts = fdf["risk_level"].value_counts().to_dict()
    return {
        "n_students": len(fdf),
        "avg_historical_attendance_pct": round(float(fdf["overall_attendance"].mean() * 100), 2),
        "avg_predicted_month_6_pct": round(float(fdf["predicted_month_6_attendance"].mean() * 100), 2),
        "high_risk_count": int(risk_counts.get("High Risk", 0)),
        "at_risk_count": int(risk_counts.get("At Risk", 0)),
        "on_track_count": int(risk_counts.get("On Track", 0)),
    }


@app.get("/model-info")
def model_info(current_user: dict = Depends(get_current_user)):
    try:
        with open(REPORT_PATH) as f: return json.load(f)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Run model/train_model.py first.")


@app.post("/data/upload")
async def upload_data(file: UploadFile = File(...), current_user: dict = Depends(require_role("admin"))):
    content = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(content), parse_dates=["date"])
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not parse CSV: {e}")
    required = {"student_id", "date", "present"}
    if not required.issubset(df.columns):
        raise HTTPException(status_code=400, detail=f"CSV missing required columns: {required - set(df.columns)}")
    if not set(df["present"].unique()).issubset({0, 1}):
        raise HTTPException(status_code=400, detail="'present' column must only contain 0 or 1.")
    _state["df"] = df.sort_values(["student_id", "date"])
    _state["forecast_cache"] = None
    _state["use_static_cache"] = False
    return {"status": "ok", "rows_loaded": len(df), "n_students": int(df["student_id"].nunique())}
