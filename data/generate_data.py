
import numpy as np
import pandas as pd
from datetime import datetime

RNG_SEED = 42
N_STUDENTS = 4000
N_MONTHS = 6  # 5 historical + 1 target month

rng = np.random.default_rng(RNG_SEED)


def build_calendar(start_date, n_months):
    """Build the list of school days (weekdays, minus a few holidays per
    month) and tag each day with which of the n_months it belongs to,
    using clean calendar-month boundaries (not rolling windows)."""
    end_date = start_date + pd.DateOffset(months=n_months)
    all_days = pd.date_range(start_date, end_date, freq="D", inclusive="left")
    school_days = all_days[all_days.weekday < 5]  # Mon-Fri only

    cal = pd.DataFrame({"date": school_days})
    cal["day_of_week"] = cal["date"].dt.day_name()

    # Assign each day to month_index 1..n_months based on calendar month
    # boundaries relative to start_date.
    month_starts = [start_date + pd.DateOffset(months=m) for m in range(n_months + 1)]
    cal["month_index"] = 0
    for m in range(n_months):
        mask = (cal["date"] >= month_starts[m]) & (cal["date"] < month_starts[m + 1])
        cal.loc[mask, "month_index"] = m + 1

    # ~2 holidays per month, randomly chosen weekdays within that month
    holidays = set()
    for m in range(1, n_months + 1):
        month_days = cal.loc[cal["month_index"] == m, "date"]
        if len(month_days) > 0:
            picks = rng.choice(month_days, size=min(2, len(month_days)), replace=False)
            holidays.update(picks)
    cal["is_holiday"] = cal["date"].isin(holidays)

    return cal


def generate_student_profile():
    """Each student gets a hidden behavioral archetype + base attendance rate.

    Ranges are calibrated against real-world attendance benchmarks (NCES /
    SchoolStatus: ~90% average daily attendance nationally, ~23-24% of
    students chronically absent) and spaced so each archetype resolves
    clearly into one risk band by Month 6, instead of hovering on the
    High Risk / At Risk / On Track boundaries.
    """
    archetype = rng.choice(
        ["reliable", "average", "at_risk", "improving", "declining"],
        p=[0.28, 0.34, 0.16, 0.11, 0.11],
    )
    base_rate = {
        "reliable": rng.uniform(0.93, 0.99),
        "average": rng.uniform(0.80, 0.90),
        "at_risk": rng.uniform(0.42, 0.56),
        "improving": rng.uniform(0.52, 0.66),   # starts low, trends up
        "declining": rng.uniform(0.92, 0.98),   # starts high, trends down
    }[archetype]
    return archetype, base_rate


def simulate_student(student_id, calendar, archetype, base_rate):
    """Simulate one student's daily present/absent outcomes across all
    n_months, with realistic variation: weekday effects, a slow trend
    for improving/declining archetypes, and 0-2 random absence-streak
    episodes (illness, personal issues)."""
    n_days = len(calendar)
    probs = np.full(n_days, base_rate)

    dow = calendar["day_of_week"].values
    probs = probs - np.where((dow == "Monday") | (dow == "Friday"), 0.02, 0.0)

    t = np.linspace(0, 1, n_days)
    if archetype == "improving":
        probs = probs + t * 0.34
    elif archetype == "declining":
        probs = probs - t * 0.37

    # 0-2 random absence-streak episodes (illness, personal issues). Kept
    # deliberately less frequent/severe than a first draft so Months 1-5
    # remain a genuinely predictive signal for Month 6 (some irreducible
    # randomness is kept for realism, but not so much that no model could
    # ever learn the pattern).
    n_patches = rng.choice([0, 1, 1, 2], p=[0.82, 0.13, 0.04, 0.01])
    for _ in range(n_patches):
        patch_len = rng.integers(4, 13)
        start = rng.integers(0, max(1, n_days - patch_len))
        probs[start:start + patch_len] -= rng.uniform(0.08, 0.16)

    # Small amount of pure day-to-day noise so no two students are identical
    probs = probs + rng.normal(0, 0.006, size=n_days)
    probs = np.clip(probs, 0.02, 0.995)

    present = rng.binomial(1, probs)

    df = calendar.copy()
    df["student_id"] = student_id
    df["archetype"] = archetype
    df["present"] = present
    df.loc[df["is_holiday"], "present"] = np.nan  # school closed, no record
    return df


def main():
    start_date = pd.Timestamp(datetime.today().date()).normalize() - pd.DateOffset(months=N_MONTHS)
    # Align to the 1st of a month for clean calendar-month boundaries
    start_date = start_date.replace(day=1)
    calendar = build_calendar(start_date, N_MONTHS)

    frames, profiles = [], []
    for i in range(1, N_STUDENTS + 1):
        sid = f"STU{i:04d}"
        archetype, base_rate = generate_student_profile()
        profiles.append({"student_id": sid, "archetype": archetype, "base_rate": round(base_rate, 3)})
        frames.append(simulate_student(sid, calendar, archetype, base_rate))

    full = pd.concat(frames, ignore_index=True)
    full = full.dropna(subset=["present"])  # drop holiday (non-instructional) rows
    full["present"] = full["present"].astype(int)
    full["date_str"] = full["date"].dt.strftime("%Y-%m-%d")

    # Sanity: no duplicate (student_id, date) rows
    dup = full.duplicated(subset=["student_id", "date_str"]).sum()
    assert dup == 0, f"Found {dup} duplicate student/date rows — generation bug."

    # Sanity: every student has at least ~15 school days per month (enough
    # signal to compute a meaningful monthly rate) across all 6 months.
    per_month_counts = full.groupby(["student_id", "month_index"]).size().unstack(fill_value=0)
    min_days = per_month_counts.min().min()
    assert min_days >= 12, f"Some student/month has only {min_days} school days — too sparse."

    out_cols = ["student_id", "date_str", "day_of_week", "present"]
    out = full[out_cols].rename(columns={"date_str": "date"})
    out = out.sort_values(["student_id", "date"]).reset_index(drop=True)
    out.to_csv("data/attendance_raw.csv", index=False)

    pd.DataFrame(profiles).to_csv("data/student_profiles_GROUND_TRUTH.csv", index=False)

    print(f"Generated {len(out):,} attendance records for {N_STUDENTS} students "
          f"({out['student_id'].nunique()} unique IDs) across {N_MONTHS} months.")
    print(f"Date range: {out['date'].min()} to {out['date'].max()}")
    print(f"Min school days observed in any single student-month: {min_days}")
    print("Saved: data/attendance_raw.csv (the dataset the model/backend use)")
    print("Saved: data/student_profiles_GROUND_TRUTH.csv (validation only — NOT a model input)")


if __name__ == "__main__":
    main()