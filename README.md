# Attendance Forecasting - HTML/CSS/JavaScript Frontend

This frontend replaces the Streamlit UI while keeping the existing FastAPI + XGBoost backend and prediction model structure unchanged.

## Quick start (both servers at once)

Every page (Overview, Students, Student Details, Data, Model Performance) calls
the backend at port 8000. If the backend is not running, pages that need live
data show **"Failed to fetch"**. The frontend (port 5500) and backend (port
8000) are separate processes, so both must be running at the same time —
follow the manual steps below to start each one.

## 1. Start the backend

From the project root:

```powershell
uvicorn backend.main:app --reload --port 8000
```

## 2. Start the frontend

Open a second PowerShell window and go into this frontend folder.

If Python is installed:

```powershell
python -m http.server 5500
```

Then open:

http://localhost:5500

Do not open `index.html` directly with `file://` because browser security rules can interfere with API requests.

## 3. What is included

- Overview dashboard
- Risk distribution chart
- All Students table
- Search/filter/sort
- CSV download
- Student details
- Six-month attendance chart with Month 6 forecast
- Prediction factors
- Model performance
- 5-fold CV table
- Feature importance chart
- Predicted vs actual chart
- CSV upload
- Loading/error states
- Backend health indicator

## 4. Backend is unchanged

The frontend calls:

- GET /health
- GET /students
- GET /forecast
- GET /forecast/{student_id}
- GET /overview
- GET /model-info
- POST /data/upload

No ML calculation is duplicated in JavaScript.

## Authentication and Faculty Groups

The project now includes a separate login and faculty registration flow.

- Admin: sees all students, all departments, model/data pages, and faculty accounts.
- Faculty: sees only the 1,000-student department range assigned during registration.
- CSE — Students 1-1000
- ECE — Students 1001-2000
- IT — Students 2001-3000
- EEE — Students 3001-4000
- Admin can delete faculty accounts from Account.
- Department and faculty-group labels are included in student/forecast responses.

### Default local accounts

- Admin: `admin` / `admin123`

Only the default admin account is created automatically. Faculty accounts are not seeded; they must be created manually through `frontend/register.html` (or by an administrator).

### Run

Backend:

```text
uvicorn backend.main:app --reload --port 8000
```

Frontend:

```text
cd frontend
python -m http.server 5500
```

Then open `http://localhost:5500/login.html`.

For deployment, set `AUTH_SECRET_KEY` to a long random value and change the default admin password.

## Troubleshooting "Failed to fetch"

This message means the browser could not reach `http://localhost:8000` at
all — it's not a login problem or a data problem, it's the backend process
not answering.

1. Check whether the backend is actually running: open a terminal in the
   project root and run `uvicorn backend.main:app --reload --port 8000`.
   Look for errors in that window (missing package, port already in use,
   etc).
2. Confirm it's reachable by opening `http://localhost:8000/health` in a new
   browser tab — it should return `{"status":"ok"}`. If that page also fails
   to load, the backend isn't running or is on a different port.
3. The sidebar's connection indicator (bottom-left) shows a green
   "Backend connected" dot when the backend answers `/health`, and a red
   "Backend unavailable" dot otherwise — use it to confirm connectivity
   before assuming a page-specific bug.
4. Make sure nothing else is already using port 8000 (`uvicorn` will fail to
   start if so) and that no browser extension or firewall is blocking
   requests to `localhost`.
5. Don't open `frontend/index.html` directly via `file://` — serve it with
   `python -m http.server 5500` (or the start script) as noted above.


## Reliable Windows startup

From the folder containing `backend`, `frontend`, `data`, `model`, and `requirements.txt`:

```powershell
pip install -r requirements.txt
python -m uvicorn backend.main:app --reload --port 8000
```

In a second terminal:

```powershell
cd frontend
python -m http.server 5500
```

Open `http://localhost:5500/login.html`. The backend now resolves its data/model/database paths from the project location, so it no longer depends on which directory the terminal starts in. The frontend also uses the same host that served the UI when connecting to port 8000.

### Faculty assignments

- Faculty 1: CSE, students 1-1000
- Faculty 2: ECE, students 1001-2000
- Faculty 3: IT, students 2001-3000
- Faculty 4: EEE, students 3001-4000

Admin can see all 4,000 students. Faculty accounts are created manually through registration; the old default `faculty` account is removed during database initialization.
