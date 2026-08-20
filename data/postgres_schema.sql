-- PostgreSQL schema for Student Attendance Forecasting
-- The FastAPI backend also creates this table automatically at startup.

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
);

CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

CREATE UNIQUE INDEX IF NOT EXISTS idx_faculty_student_range
ON users(student_start, student_end)
WHERE role = 'faculty';
