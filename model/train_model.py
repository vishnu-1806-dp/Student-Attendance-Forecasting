"""
Trains the Month-6 attendance prediction model.

TASK
----
For each student: given Months 1-5 attendance, predict Month 6
attendance (a continuous rate, 0-1). This is fundamentally different
from a rolling weekly-window model — here, each STUDENT produces
exactly ONE training example (not many overlapping windows), because
we're predicting one specific future month per student.

MODEL
-----
XGBoost's XGBRegressor. This is the project's original gradient-boosting
model family and is kept unchanged so the prediction/model-performance
structure remains consistent with the original project.

AVOIDING DATA LEAKAGE
----------------------
1. Month 6 is NEVER used to compute any input feature — only Months 1-5
   feed into common.features.compute_student_features(). Month 6 is
   used exclusively as the training/evaluation target.
2. Train/test split is done BY STUDENT (train_test_split on the student
   list, not on rows), which matters here because... actually, since
   each student contributes exactly one row, a random row split IS a
   student-level split in this design. We still do it explicitly by
   student ID (rather than by row index) and document it, so the
   reasoning is auditable even if the row-granularity changes later
   (e.g. if you add multiple synthetic samples per student).
3. Cross-validation (K-Fold) is also performed at the student level for
   the same reason, to get a more robust estimate than a single split.

Run:
    python model/train_model.py

Outputs (consumed by the backend):
    model/attendance_model.joblib - trained scikit-learn model
    model/feature_columns.json    - ordered feature list the model expects
    model/eval_report.json        - MAE, RMSE, R2, CV results, feature importance,
                                     predicted-vs-actual sample, sample counts
"""

import json
import sys
import numpy as np
import pandas as pd
import joblib
from xgboost import XGBRegressor
from sklearn.model_selection import train_test_split, KFold, cross_val_score
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

sys.path.append(".")
from common.features import (
    compute_student_features, FEATURE_COLUMNS, classify_risk,
    RISK_THRESHOLD_AT_RISK, N_HISTORICAL_MONTHS,
)

RAW_PATH = "data/attendance_raw.csv"
MODEL_PATH = "model/attendance_model.joblib"
FEATURES_PATH = "model/feature_columns.json"
REPORT_PATH = "model/eval_report.json"

RANDOM_STATE = 42


def build_model():
    return XGBRegressor(
        n_estimators=400,
        max_depth=4,
        learning_rate=0.06,
        subsample=0.9,
        colsample_bytree=0.9,
        reg_lambda=0.3,
        objective="reg:squarederror",
        random_state=RANDOM_STATE,
        n_jobs=1,
    )


def load_data():
    df = pd.read_csv(RAW_PATH, parse_dates=["date"])
    return df.sort_values(["student_id", "date"]).reset_index(drop=True)


def split_into_months(g, n_months=N_HISTORICAL_MONTHS + 1):
    """Split one student's chronological rows into n_months equal-ish
    calendar chunks by simply dividing the observed school days into
    n_months contiguous blocks in date order. This mirrors how the data
    generator assigned calendar months, without needing to re-derive
    month boundaries from the date column here."""
    present = g["present"].values
    n = len(present)
    # Divide into n_months as-equal-as-possible contiguous chunks
    boundaries = np.linspace(0, n, n_months + 1).astype(int)
    chunks = [present[boundaries[i]:boundaries[i + 1]] for i in range(n_months)]
    return chunks


def build_training_table(df):
    """One row per student: features from months 1-5, target = month 6 rate."""
    rows = []
    skipped = []
    for sid, g in df.groupby("student_id"):
        g = g.sort_values("date").reset_index(drop=True)
        chunks = split_into_months(g, n_months=N_HISTORICAL_MONTHS + 1)

        if any(len(c) == 0 for c in chunks):
            skipped.append(sid)
            continue

        historical_months = chunks[:N_HISTORICAL_MONTHS]  # months 1-5
        target_month = chunks[N_HISTORICAL_MONTHS]         # month 6 (target ONLY)

        feat = compute_student_features(historical_months)
        if feat is None:
            skipped.append(sid)
            continue

        feat["student_id"] = sid
        feat["target_month_6_attendance"] = float(np.mean(target_month))
        rows.append(feat)

    table = pd.DataFrame(rows)
    return table, skipped


def train():
    df = load_data()
    table, skipped = build_training_table(df)
    if skipped:
        print(f"Skipped {len(skipped)} student(s) with insufficient monthly data: {skipped}")

    n_total_students = table["student_id"].nunique()
    print(f"Built {len(table)} training examples from {n_total_students} students "
          f"(1 example per student: months 1-5 -> month 6).")

    X = table[FEATURE_COLUMNS]
    y = table["target_month_6_attendance"]

    # ------------------------------------------------------------------
    # Train/test split BY STUDENT. Since each student contributes exactly
    # one row in this design, splitting the student ID list and splitting
    # the row index are equivalent here — but we split on student IDs
    # explicitly so the logic stays correct if the row granularity ever
    # changes (e.g. multiple synthetic samples per student in the future).
    # ------------------------------------------------------------------
    all_student_ids = table["student_id"].astype(str).tolist()
    train_ids, test_ids = train_test_split(
        all_student_ids, test_size=0.2, random_state=RANDOM_STATE
    )
    train_ids, test_ids = set(train_ids), set(test_ids)
    train_mask = table["student_id"].astype(str).isin(train_ids)
    test_mask = table["student_id"].astype(str).isin(test_ids)

    X_train, X_test = X[train_mask], X[test_mask]
    y_train, y_test = y[train_mask], y[test_mask]

    model = build_model()
    model.fit(X_train, y_train)

    preds_test = np.clip(model.predict(X_test), 0, 1)
    mae = mean_absolute_error(y_test, preds_test)
    rmse = float(np.sqrt(mean_squared_error(y_test, preds_test)))
    r2 = r2_score(y_test, preds_test)

    risk_acc = (
        (y_test < RISK_THRESHOLD_AT_RISK).astype(int)
        == (preds_test < RISK_THRESHOLD_AT_RISK).astype(int)
    ).mean()

    # ------------------------------------------------------------------
    # Cross-validation on the FULL dataset (5-fold), for a more robust
    # accuracy estimate than a single train/test split. Each fold is a
    # different subset of students, so this is also student-level CV
    # (same reasoning as above: one row per student).
    # ------------------------------------------------------------------
    kf = KFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    cv_model = build_model()
    cv_mae_scores = -cross_val_score(cv_model, X, y, cv=kf, scoring="neg_mean_absolute_error")
    cv_r2_scores = cross_val_score(cv_model, X, y, cv=kf, scoring="r2")

    # XGBoost exposes native feature importances directly.
    importances = np.asarray(model.feature_importances_, dtype=float)
    total = importances.sum() or 1.0
    feature_importances = dict(zip(FEATURE_COLUMNS, [float(x) for x in importances / total]))

    # Predicted-vs-actual sample for the report (first 15 test students)
    pred_vs_actual = pd.DataFrame({
        "student_id": table.loc[test_mask, "student_id"].values,
        "actual_month_6": y_test.values,
        "predicted_month_6": preds_test,
    }).head(15)

    joblib.dump(model, MODEL_PATH)
    with open(FEATURES_PATH, "w") as f:
        json.dump(FEATURE_COLUMNS, f, indent=2)

    report = {
        "task": "Predict Month 6 attendance rate from Months 1-5",
        "model": "XGBRegressor (XGBoost)",
        "split_strategy": (
            "Train/test split by student ID (80/20), test_size=0.2, "
            "random_state=42. Each student contributes exactly one "
            "training example, so this is equivalent to a student-level "
            "split at the row level, preventing any student's data from "
            "appearing in both train and test."
        ),
        "n_students_total": int(n_total_students),
        "n_students_skipped": len(skipped),
        "n_train_samples": int(train_mask.sum()),
        "n_test_samples": int(test_mask.sum()),
        "test_set_metrics": {
            "mae": round(float(mae), 4),
            "rmse": round(float(rmse), 4),
            "r2": round(float(r2), 4),
            "at_risk_flag_agreement": round(float(risk_acc), 4),
        },
        "cross_validation": {
            "method": "5-Fold KFold (shuffled, random_state=42)",
            "mae_per_fold": [round(float(s), 4) for s in cv_mae_scores],
            "mae_mean": round(float(cv_mae_scores.mean()), 4),
            "mae_std": round(float(cv_mae_scores.std()), 4),
            "r2_per_fold": [round(float(s), 4) for s in cv_r2_scores],
            "r2_mean": round(float(cv_r2_scores.mean()), 4),
            "r2_std": round(float(cv_r2_scores.std()), 4),
        },
        "feature_importances": feature_importances,
        "predicted_vs_actual_sample": pred_vs_actual.to_dict(orient="records"),
    }
    with open(REPORT_PATH, "w") as f:
        json.dump(report, f, indent=2)

    print(f"\nTest set  -> MAE: {mae:.4f} | RMSE: {rmse:.4f} | R2: {r2:.4f} | "
          f"At-risk flag agreement: {risk_acc:.4f}")
    print(f"5-Fold CV -> MAE: {cv_mae_scores.mean():.4f} (+/- {cv_mae_scores.std():.4f}) | "
          f"R2: {cv_r2_scores.mean():.4f} (+/- {cv_r2_scores.std():.4f})")
    print(f"\nModel saved to {MODEL_PATH}")
    print(f"Evaluation report saved to {REPORT_PATH}")


if __name__ == "__main__":
    train()
