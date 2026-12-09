"""Tests for scripts/derive.py — PM2.5 aggregation, AQI bands, merge/dedup,
score formula, holidays, sample fallback, missing-coords safety."""

import json
import os
import subprocess
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import derive  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
# 로컬 .venv가 있으면 그 인터프리터를, 없으면(CI 등) 현재 인터프리터를 쓴다.
VENV_PY = os.path.join(ROOT, ".venv", "bin", "python")
if not os.path.exists(VENV_PY):
    VENV_PY = sys.executable


def test_pm25_daily_aggregation():
    aq = {"hourly": {
        "time": ["2026-12-12T00:00", "2026-12-12T01:00", "2026-12-12T02:00",
                 "2026-12-13T00:00", "2026-12-13T01:00"],
        "pm2_5": [10.0, 20.0, 30.0, 40.0, 50.0],
    }}
    out = derive.pm25_daily(aq)
    assert out["2026-12-12"]["mean"] == 20.0
    assert out["2026-12-12"]["max"] == 30.0
    assert out["2026-12-12"]["hours"] == 3
    assert out["2026-12-13"]["mean"] == 45.0


def test_pm25_daily_missing():
    assert derive.pm25_daily(None) == {}
    assert derive.pm25_daily({}) == {}


def test_aqi_band_boundaries():
    assert derive.aqi_band(15.0)["index"] == 0      # blue
    assert derive.aqi_band(15.1)["index"] == 1      # green
    assert derive.aqi_band(25.0)["index"] == 1
    assert derive.aqi_band(25.1)["index"] == 2      # yellow
    assert derive.aqi_band(37.5)["index"] == 2
    assert derive.aqi_band(37.6)["index"] == 3      # orange
    assert derive.aqi_band(75.0)["index"] == 3
    assert derive.aqi_band(75.1)["index"] == 4      # red
    assert derive.aqi_band(None) is None
    assert derive.aqi_band(37.5)["nameKo"] == "노랑"


def test_daily_series_missing_fields_are_none():
    # #11 lesson: a missing forecast field is unknown, never 0.
    wx = derive.daily_series({
        "daily": {"time": ["2026-12-12", "2026-12-13"],
                  "precipitation_probability_max": [45, None],
                  "apparent_temperature_max": [39.0]}})
    assert wx["2026-12-12"]["precipProb"] == 45.0
    assert wx["2026-12-12"]["apparentMax"] == 39.0
    assert wx["2026-12-13"]["precipProb"] is None
    assert wx["2026-12-13"]["uvMax"] is None
    assert derive.daily_series(None) == {}


def test_merge_dedup_same_name_and_date():
    evs = [
        {"nameEn": "Songkran", "nameTh": None, "startDate": "2027-04-13",
         "endDate": "2027-04-15", "source": "L1", "lat": None, "lon": None},
        {"nameEn": "Songkran", "nameTh": "สงกรานต์", "startDate": "2027-04-13",
         "endDate": "2027-04-15", "source": "L2", "lat": 13.75, "lon": 100.5},
    ]
    out = derive.merge_events(evs)
    assert len(out) == 1
    # L2 wins (higher priority); L1 fills nothing, L2 coords kept.
    assert out[0]["source"] == "L2"
    assert out[0]["lat"] == 13.75
    assert out[0]["nameTh"] == "สงกรานต์"


def test_merge_dedup_coords_3km_and_overlap():
    evs = [
        {"nameEn": "River Fair A", "startDate": "2026-12-12",
         "endDate": "2026-12-13", "source": "L1", "lat": 13.7563, "lon": 100.5018},
        {"nameEn": "River Fair B", "startDate": "2026-12-12",
         "endDate": "2026-12-12", "source": "L2", "lat": 13.7570, "lon": 100.5020},
        {"nameEn": "Far Away Fair", "startDate": "2026-12-12",
         "endDate": "2026-12-12", "source": "L2", "lat": 18.7883, "lon": 98.9853},
    ]
    out = derive.merge_events(evs)
    assert len(out) == 2  # A+B merged (same weekend, <3 km), Far Away separate


def test_merge_keeps_different_dates_separate():
    evs = [
        {"nameEn": "Same Name", "startDate": "2026-12-12",
         "endDate": "2026-12-12", "source": "L1", "lat": None, "lon": None},
        {"nameEn": "Same Name", "startDate": "2027-01-15",
         "endDate": "2027-01-15", "source": "L1", "lat": None, "lon": None},
    ]
    assert len(derive.merge_events(evs)) == 2


def test_score_formula_exact():
    wx = {"bangkok": {
        "2026-12-12": {"precipProb": 40.0, "apparentMax": 40.0, "uvMax": 7.0},
        "2026-12-13": {"precipProb": 20.0, "apparentMax": 39.0, "uvMax": 6.5},
    }}
    pm = {"bangkok": {
        "2026-12-12": {"mean": 35.0, "max": 50.0, "hours": 24},
        "2026-12-13": {"mean": 30.0, "max": 45.0, "hours": 24},
    }}
    ev = {"nameEn": "Test", "city": "bangkok", "startDate": "2026-12-12",
          "endDate": "2026-12-13", "highlight": True}
    out = derive.score_event(ev, wx, pm, [date(2026, 12, 12)])
    # 100 - 0.5*40 - 1.0*max(0, 35-25) - 8*max(0, 40-38) - 10 + 5
    # = 100 - 20 - 10 - 16 - 10 + 5 = 49
    assert out["score"] == 49.0
    assert out["precipProb"] == 40.0
    assert out["pm25Mean"] == 35.0
    assert out["pm25Band"]["index"] == 2
    assert out["holidayAdjacent"] is True
    assert len(out["scoreNote"]) == 5


def test_score_missing_forecast_no_deduction():
    # #11 lesson: no forecast -> unknown -> no deduction, not 0.
    ev = {"nameEn": "Far Future", "city": "bangkok", "startDate": "2027-04-13",
          "endDate": "2027-04-15", "highlight": False}
    out = derive.score_event(ev, {}, {}, [])
    assert out["score"] == 100.0
    assert out["precipProb"] is None
    assert out["pm25Mean"] is None
    assert any("예보 범위 밖" in n for n in out["scoreNote"])


def test_score_clamps():
    wx = {"bangkok": {"2026-12-12": {"precipProb": 100.0, "apparentMax": 45.0,
                                      "uvMax": 10.0}}}
    pm = {"bangkok": {"2026-12-12": {"mean": 200.0, "max": 220.0, "hours": 24}}}
    ev = {"nameEn": "Worst", "city": "bangkok", "startDate": "2026-12-12",
          "endDate": "2026-12-12", "highlight": False}
    out = derive.score_event(ev, wx, pm, [date(2026, 12, 12)])
    assert out["score"] == 0.0  # 100-50-175-56-10 < 0 -> clamped


def test_holiday_adjacent():
    holidays = [date(2026, 12, 10)]
    assert derive.holiday_adjacent(date(2026, 12, 9), date(2026, 12, 9), holidays)
    assert derive.holiday_adjacent(date(2026, 12, 11), date(2026, 12, 11), holidays)
    assert not derive.holiday_adjacent(date(2026, 12, 12), date(2026, 12, 13), holidays)
    assert derive.holiday_adjacent(date(2026, 12, 12), date(2026, 12, 12),
                                   [date(2026, 12, 12)])


def test_missing_coords_do_not_break_scoring():
    ev = {"nameEn": "No Coords", "city": "chiangmai", "startDate": "2026-12-12",
          "endDate": "2026-12-12", "lat": None, "lon": None, "highlight": False}
    out = derive.score_event(ev, {}, {}, [])
    assert out["score"] == 100.0
    assert out["lat"] is None


def test_sample_pipeline_end_to_end(tmp_path):
    out = tmp_path / "events.json"
    summ = tmp_path / "summary.json"
    r = subprocess.run(
        [VENV_PY, os.path.join(ROOT, "scripts", "derive.py"), "--sample",
         "--base-date", "2026-12-09", "--out", str(out),
         "--summary-out", str(summ)],
        capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["isSample"] is True
    assert doc["weekend"] == {"sat": "2026-12-12", "sun": "2026-12-13"}
    assert doc["total"] >= 5
    assert doc["congestionNote"].startswith("혼잡도 예측 데이터 없음")
    assert all("score" in f and "scoreNote" in f for f in doc["festivals"])
    sdoc = json.loads(summ.read_text(encoding="utf-8"))
    assert sdoc["cities"]["bangkok"]["precipMax"] == 45.0  # weekend max, sample wx
    assert sdoc["cities"]["chiangmai"]["precipMax"] == 4.0
    assert sdoc["cities"]["bangkok"]["pm25Band"]["index"] >= 2
