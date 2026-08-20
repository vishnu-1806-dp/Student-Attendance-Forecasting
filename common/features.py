
import numpy as np

FEATURE_COLUMNS = [
    "month_1_attendance", "month_2_attendance", "month_3_attendance",
    "month_4_attendance", "month_5_attendance",
    "overall_attendance", "recent_attendance",
    "attendance_trend", "attendance_volatility",
    "absence_count", "absence_streak", "days_observed",
]

N_HISTORICAL_MONTHS = 5


def _monthly_rate(present_arr):
    """Attendance rate for a single month's array of 0/1 values."""
    if len(present_arr) == 0:
        return np.nan
    return float(np.mean(present_arr))


def _longest_absence_streak(present_arr):
    """Longest run of consecutive 0s (absences) in the array, in
    chronological day order."""
    longest = current = 0
    for v in present_arr:
        if v == 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def _linear_trend(monthly_rates):
    """Least-squares slope of monthly rates vs month index (1..5).
    Positive = improving over the 5 months, negative = declining."""
    x = np.arange(1, len(monthly_rates) + 1)
    y = np.array(monthly_rates)
    if len(y) < 2 or np.all(np.isnan(y)):
        return 0.0
    slope = np.polyfit(x, y, 1)[0]
    return float(slope)


def compute_student_features(monthly_present_lists):
    """
    Compute the full feature dict for one student from their Months 1-5
    daily present/absent values.

    Parameters
    ----------
    monthly_present_lists : list of 5 arrays/lists
        monthly_present_lists[i] = the 0/1 present values for month i+1
        (i.e. index 0 = month 1, ..., index 4 = month 5). Must contain
        exactly N_HISTORICAL_MONTHS (5) entries.

    Returns
    -------
    dict with all FEATURE_COLUMNS populated, or None if any month has
    zero observed school days (insufficient data to compute a rate).
    """
    if len(monthly_present_lists) != N_HISTORICAL_MONTHS:
        raise ValueError(
            f"Expected {N_HISTORICAL_MONTHS} months of data, got {len(monthly_present_lists)}"
        )

    monthly_rates = [_monthly_rate(m) for m in monthly_present_lists]
    if any(np.isnan(r) for r in monthly_rates):
        return None  # a month with zero observed days — can't compute a rate

    all_days = np.concatenate([np.asarray(m) for m in monthly_present_lists])

    feat = {
        "month_1_attendance": monthly_rates[0],
        "month_2_attendance": monthly_rates[1],
        "month_3_attendance": monthly_rates[2],
        "month_4_attendance": monthly_rates[3],
        "month_5_attendance": monthly_rates[4],
        "overall_attendance": float(np.mean(monthly_rates)),
        "recent_attendance": float(np.mean(monthly_rates[-2:])),
        "attendance_trend": _linear_trend(monthly_rates),
        "attendance_volatility": float(np.std(monthly_rates)),
        "absence_count": int(np.sum(all_days == 0)),
        "absence_streak": _longest_absence_streak(all_days),
        "days_observed": int(len(all_days)),
    }
    return feat


# ---------------------------------------------------------------------
# Risk classification — thresholds defined ONCE, here.
# ---------------------------------------------------------------------

RISK_THRESHOLD_HIGH_RISK = 0.60   # predicted Month 6 attendance < 60%  -> High Risk
RISK_THRESHOLD_AT_RISK = 0.75     # predicted Month 6 attendance < 75%  -> At Risk
                                   # predicted Month 6 attendance >= 75% -> On Track


def classify_risk(predicted_month6_rate):
    if predicted_month6_rate < RISK_THRESHOLD_HIGH_RISK:
        return "High Risk"
    if predicted_month6_rate < RISK_THRESHOLD_AT_RISK:
        return "At Risk"
    return "On Track"