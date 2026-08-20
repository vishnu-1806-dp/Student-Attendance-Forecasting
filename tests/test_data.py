"""Tests for the generated attendance dataset."""

import pandas as pd
import pytest

DATA_PATH = "data/attendance_raw.csv"


@pytest.fixture(scope="module")
def df():
    return pd.read_csv(DATA_PATH, parse_dates=["date"])


def test_exactly_4000_students(df):
    assert df["student_id"].nunique() == 4000


def test_student_ids_are_stu0001_to_stu4000(df):
    expected = {f"STU{i:04d}" for i in range(1, 4001)}
    actual = set(df["student_id"].unique())
    assert actual == expected


def test_no_duplicate_student_date_rows(df):
    dup_count = df.duplicated(subset=["student_id", "date"]).sum()
    assert dup_count == 0


def test_present_column_is_binary(df):
    assert set(df["present"].unique()).issubset({0, 1})


def test_dates_are_weekdays_only(df):
    weekday_names = set(df["date"].dt.day_name().unique())
    assert weekday_names.issubset({"Monday", "Tuesday", "Wednesday", "Thursday", "Friday"})


def test_dates_are_chronological_and_valid(df):
    assert df["date"].notna().all()
    assert df["date"].min() < df["date"].max()


def test_every_student_has_sufficient_records(df):
    # 6 months total (5 historical + 1 target), expect a reasonable
    # minimum number of school days per student over that span.
    counts = df.groupby("student_id").size()
    assert counts.min() >= 80, f"Student with fewest records has only {counts.min()} rows"


def test_no_missing_values_in_key_columns(df):
    assert df[["student_id", "date", "present"]].notna().all().all()