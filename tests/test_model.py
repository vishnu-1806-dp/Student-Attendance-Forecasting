"""Tests for the trained model artifacts (assumes model/train_model.py has already been run)."""

import json
import os
import sys
import numpy as np
import pandas as pd
import pytest
import joblib

sys.path.append(".")
from common.features import FEATURE_COLUMNS

MODEL_PATH = "model/attendance_model.joblib"
FEATURES_PATH = "model/feature_columns.json"
REPORT_PATH = "model/eval_report.json"


def test_model_artifact_exists():
    assert os.path.exists(MODEL_PATH)


def test_feature_columns_artifact_exists_and_matches():
    assert os.path.exists(FEATURES_PATH)
    with open(FEATURES_PATH) as f:
        cols = json.load(f)
    assert cols == FEATURE_COLUMNS


def test_eval_report_exists():
    assert os.path.exists(REPORT_PATH)


def test_model_loads_successfully():
    model = joblib.load(MODEL_PATH)  # should not raise


def test_prediction_is_numeric_and_in_bounds():
    model = joblib.load(MODEL_PATH)
    # Feed a plausible feature row
    row = pd.DataFrame([{
        "month_1_attendance": 0.85, "month_2_attendance": 0.87,
        "month_3_attendance": 0.83, "month_4_attendance": 0.90,
        "month_5_attendance": 0.91, "overall_attendance": 0.872,
        "recent_attendance": 0.905, "attendance_trend": 0.01,
        "attendance_volatility": 0.03, "absence_count": 15,
        "absence_streak": 3, "days_observed": 100,
    }])[FEATURE_COLUMNS]
    pred = model.predict(row)[0]
    assert isinstance(float(pred), float)
    assert np.isfinite(pred)
    # Predictions should be within a sensible attendance range (allowing
    # slight overshoot since the raw model output isn't clipped here —
    # the backend clips to [0,1] before returning to clients).
    assert -0.5 <= pred <= 1.5


def test_eval_report_has_required_metrics():
    with open(REPORT_PATH) as f:
        report = json.load(f)
    m = report["test_set_metrics"]
    assert "mae" in m and "rmse" in m and "r2" in m
    assert m["mae"] >= 0
    assert m["rmse"] >= 0


def test_eval_report_has_cross_validation_results():
    with open(REPORT_PATH) as f:
        report = json.load(f)
    cv = report["cross_validation"]
    assert len(cv["mae_per_fold"]) == 5
    assert len(cv["r2_per_fold"]) == 5


def test_eval_report_has_feature_importance_for_all_features():
    with open(REPORT_PATH) as f:
        report = json.load(f)
    assert set(report["feature_importances"].keys()) == set(FEATURE_COLUMNS)


def test_no_month_6_leakage_in_feature_columns():
    """Month 6 (the target) must never appear as an input feature."""
    with open(FEATURES_PATH) as f:
        cols = json.load(f)
    assert not any("month_6" in c.lower() for c in cols)
    assert not any("target" in c.lower() for c in cols)