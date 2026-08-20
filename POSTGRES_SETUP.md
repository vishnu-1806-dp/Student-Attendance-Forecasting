# PostgreSQL setup

This project now uses PostgreSQL only. SQLite is no longer used by the application.

## Local

1. Install PostgreSQL and create a database named `student_attendance`.
2. Copy `.env.example` to `.env` (or set environment variables in your shell).
3. Set `DATABASE_URL` to your local PostgreSQL connection string.
4. Install dependencies:
   `pip install -r requirements.txt`
5. Start the API:
   `uvicorn backend.main:app --reload --port 8000`

The API creates the `users` table automatically and seeds the default admin only when the table is empty:
`admin / admin123`

## Cloud

Set the same PostgreSQL database URL as `DATABASE_URL` in the cloud backend environment.
Set a strong `AUTH_SECRET_KEY` and use the same value for every backend instance
that needs to validate the same JWTs.

The frontend automatically uses localhost when opened from localhost/127.0.0.1 and
uses the configured Render API when deployed.
