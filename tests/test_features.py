"""Tests for common/features.py — monthly feature computation and risk classification."""

import sys
import numpy as np
import pytest

sys.path.append(".")
from common.features import (
    compute_student_features, classify_risk, FEATURE_COLUMNS,
    RISK_THRESHOLD_AT_RISK, RISK_THRESHOLD_HIGH_RISK, N_HISTORICAL_MONTHS,
    _monthly_rate, _longest_absence_streak, _linear_trend,
)


def test_monthly_rate_all_present():
    assert _monthly_rate([1, 1, 1, 1]) == 1.0


def test_monthly_rate_all_absent():
    assert _monthly_rate([0, 0, 0, 0]) == 0.0


def test_monthly_rate_mixed():
    assert _monthly_rate([1, 0, 1, 0]) == 0.5


def test_monthly_rate_empty_returns_nan():
    assert np.isnan(_monthly_rate([]))


def test_longest_absence_streak_basic():
    assert _longest_absence_streak([1, 0, 0, 0, 1, 0]) == 3


def test_longest_absence_streak_no_absences():
    assert _longest_absence_streak([1, 1, 1]) == 0


def test_longest_absence_streak_all_absent():
    assert _longest_absence_streak([0, 0, 0]) == 3


def test_linear_trend_improving():
    # monotonically increasing monthly rates -> positive slope
    slope = _linear_trend([0.5, 0.6, 0.7, 0.8, 0.9])
    assert slope > 0


def test_linear_trend_declining():
    slope = _linear_trend([0.9, 0.8, 0.7, 0.6, 0.5])
    assert slope < 0


def test_linear_trend_flat():
    slope = _linear_trend([0.8, 0.8, 0.8, 0.8, 0.8])
    assert abs(slope) < 1e-9


def test_compute_student_features_returns_all_columns():
    months = [np.ones(20, dtype=int) for _ in range(N_HISTORICAL_MONTHS)]
    feat = compute_student_features(months)
    assert set(feat.keys()) == set(FEATURE_COLUMNS)


def test_compute_student_features_perfect_attendance():
    months = [np.ones(20, dtype=int) for _ in range(N_HISTORICAL_MONTHS)]
    feat = compute_student_features(months)
    assert feat["overall_attendance"] == 1.0
    assert feat["absence_count"] == 0
    assert feat["absence_streak"] == 0


def test_compute_student_features_zero_attendance():
    months = [np.zeros(20, dtype=int) for _ in range(N_HISTORICAL_MONTHS)]
    feat = compute_student_features(months)
    assert feat["overall_attendance"] == 0.0
    assert feat["absence_count"] == 100
    assert feat["absence_streak"] == 100


def test_compute_student_features_wrong_month_count_raises():
    months = [np.ones(20, dtype=int) for _ in range(3)]  # wrong count
    with pytest.raises(ValueError):
        compute_student_features(months)


def test_compute_student_features_empty_month_returns_none():
    months = [np.ones(20, dtype=int) for _ in range(N_HISTORICAL_MONTHS)]
    months[2] = np.array([])  # one empty month
    feat = compute_student_features(months)
    assert feat is None


def test_days_observed_matches_total_input_length():
    months = [np.ones(15, dtype=int) for _ in range(N_HISTORICAL_MONTHS)]
    feat = compute_student_features(months)
    assert feat["days_observed"] == 75


# --- Risk classification ---

def test_classify_risk_high_risk_below_threshold():
    assert classify_risk(RISK_THRESHOLD_HIGH_RISK - 0.01) == "High Risk"


def test_classify_risk_at_risk_boundary():
    assert classify_risk(RISK_THRESHOLD_HIGH_RISK) == "At Risk"
    assert classify_risk(RISK_THRESHOLD_AT_RISK - 0.01) == "At Risk"


def test_classify_risk_on_track_boundary():
    assert classify_risk(RISK_THRESHOLD_AT_RISK) == "On Track"
    assert classify_risk(1.0) == "On Track"