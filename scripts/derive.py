#!/usr/bin/env python3
"""derive.py — Thailand Festival Radar derivation step.

Reads data/fetched.json (fetch.py output) and produces data/events.json +
data/summary.json for the static PWA.

  - PM2.5: Open-Meteo hourly -> daily 24h mean/max, Thai AQI bands (PCD 2023).
  - Weather: weekend (Sat/Sun) max precipitation probability, max apparent
    temperature, max UV, per city.
  - Merge / dedup (issue 1-1): normalized key (name lower, spaces/punct
    removed + STARTDATE); coordinates within 3 km + overlapping dates =
    same event; priority L2 > L1 > L3 (fill empty fields from lower layers).
  - Score (transparent, per-item breakdown in scoreNote):
        score = 100 - 0.5*precip% - 1.0*max(0, PM2.5_24h-25)
                - 8*max(0, apparentMax-38) - 10*(holiday adjacent)
                + 5*(TAT_HIGHLIGHT)   -> clamped 0-100
  - Congestion: there is NO congestion forecast for Thailand. Only the
    holiday/type proxy is used — stated on screen and in docs.

#11 Phase 5 lessons applied here:
  (a) Never assume a response format. Open-Meteo has NO response_code field
      at all (plain daily/hourly objects) — read the actual fields and fall
      back to None when a field is absent. Missing forecast/AQ for a date
      means "unknown", never 0.
  (b) Missing coordinates / area codes must not break the build. Events
      without coords keep their data and simply get no map link; region
      filtering treats them as "no region".

Usage:
  python scripts/derive.py [--in data/fetched.json] [--out data/events.json]
  python scripts/derive.py --sample [--base-date YYYY-MM-DD]
  python scripts/derive.py --sample --base-date 2026-12-09
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

ICT = timezone(timedelta(hours=7))

CITIES = ("bangkok", "chiangmai")

# Thai AQI bands (PCD 2023 announcement), 24h PM2.5 mean, ug/m3.
# band index, name (EN/TH/KO), color, upper bound (inclusive).
AQI_BANDS = [
    (0, "Blue", "파랑", "#3b82f6", 15.0),
    (1, "Green", "초록", "#22c55e", 25.0),
    (2, "Yellow", "노랑", "#eab308", 37.5),
    (3, "Orange", "주황", "#f97316", 75.0),
    (4, "Red", "빨강", "#ef4444", float("inf")),
]
AQI_LEGAL_LIMIT = 37.5

CONGESTION_NOTE = "혼잡도 예측 데이터 없음 — 공휴일·행사 유형 프록시만 사용"


def today_ict(base: date | None = None) -> date:
    if base is not None:
        return base
    return datetime.now(ICT).date()


def parse_date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def daterange(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def next_weekend(base: date) -> tuple[date, date]:
    """Saturday and Sunday of the upcoming weekend (this weekend if today
    is Sat/Sun)."""
    days_to_sat = (5 - base.weekday()) % 7
    sat = base + timedelta(days=days_to_sat)
    return sat, sat + timedelta(days=1)


# ---------------------------------------------------------------- PM2.5 / weather

def pm25_daily(aq: dict | None) -> dict[str, dict]:
    """Hourly pm2_5 -> {date: {mean, max}} (24h aggregates)."""
    out: dict[str, dict] = {}
    if not isinstance(aq, dict):
        return out
    hourly = aq.get("hourly") or {}
    times = hourly.get("time") or []
    values = hourly.get("pm2_5") or []
    per_day: dict[str, list[float]] = {}
    for t, v in zip(times, values):
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        per_day.setdefault(str(t)[:10], []).append(fv)
    for day, vals in per_day.items():
        out[day] = {"mean": round(sum(vals) / len(vals), 1),
                    "max": round(max(vals), 1),
                    "hours": len(vals)}
    return out


def aqi_band(mean: float | None) -> dict | None:
    """Thai AQI band for a 24h PM2.5 mean. None -> unknown (no data)."""
    if mean is None:
        return None
    for idx, name_en, name_ko, color, upper in AQI_BANDS:
        if mean <= upper:
            return {"index": idx, "nameEn": name_en, "nameKo": name_ko,
                    "color": color, "mean": mean}
    return None


def daily_series(weather: dict | None) -> dict[str, dict]:
    """Open-Meteo daily object -> {date: {precip, apparentMax, uvMax, ...}}.

    Reads the actual fields; any missing field becomes None (unknown),
    never 0 — the #11 lesson (a missing forecast must not read as 0% rain).
    """
    out: dict[str, dict] = {}
    if not isinstance(weather, dict):
        return out
    daily = weather.get("daily") or {}
    times = daily.get("time") or []
    n = len(times)
    def col(key: str):
        vals = daily.get(key) or []
        return [vals[i] if i < len(vals) else None for i in range(n)]
    for i, day in enumerate(times):
        def num(vals, idx):
            v = vals[idx]
            try:
                return float(v) if v is not None else None
            except (TypeError, ValueError):
                return None
        out[str(day)[:10]] = {
            "precipProb": num(col("precipitation_probability_max"), i),
            "precipSum": num(col("precipitation_sum"), i),
            "apparentMax": num(col("apparent_temperature_max"), i),
            "uvMax": num(col("uv_index_max"), i),
            "tempMax": num(col("temperature_2m_max"), i),
            "tempMin": num(col("temperature_2m_min"), i),
            "weatherCode": col("weather_code")[i],
        }
    return out


# ---------------------------------------------------------------- merge / dedup

_PUNCT = re.compile(r"[\s\-_.,;:!?()\[\]{}'\"/\\|·•]+")


def norm_key(name: str | None, start: str | None) -> str:
    """Normalized key: name lower, spaces/punct removed + STARTDATE.
    Empty name -> empty key (never matches: two nameless records on the
    same date are NOT the same event)."""
    if not name or not str(name).strip():
        return ""
    n = str(name).lower()
    n = _PUNCT.sub("", n)
    return f"{n}|{start or ''}"


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def merge_events(events: list[dict]) -> list[dict]:
    """Dedup by normalized key, then by (coords within 3 km + date overlap).
    Priority L2 > L1 > L3: the higher layer wins; lower layers only fill
    empty fields."""
    priority = {"L2": 0, "L1": 1, "L3": 2, "L4": 3}
    ordered = sorted(events, key=lambda e: priority.get(e.get("source", "L4"), 3))
    merged: list[dict] = []
    for ev in ordered:
        match = None
        key = norm_key(ev.get("nameEn") or ev.get("name"), ev.get("startDate"))
        key_th = norm_key(ev.get("nameTh"), ev.get("startDate"))
        for cand in merged:
            ckey = norm_key(cand.get("nameEn") or cand.get("name"), cand.get("startDate"))
            ckey_th = norm_key(cand.get("nameTh"), cand.get("startDate"))
            if key and key in (ckey, ckey_th) or (key_th and key_th in (ckey, ckey_th)):
                match = cand
                break
            # Coordinate + date-overlap rule (only when both have coords).
            if (ev.get("lat") is not None and ev.get("lon") is not None
                    and cand.get("lat") is not None and cand.get("lon") is not None):
                s1, e1 = parse_date(ev.get("startDate")), parse_date(ev.get("endDate"))
                s2, e2 = parse_date(cand.get("startDate")), parse_date(cand.get("endDate"))
                if s1 and e1 and s2 and e2 and s1 <= e2 and s2 <= e1:
                    if haversine_km(ev["lat"], ev["lon"], cand["lat"], cand["lon"]) <= 3.0:
                        match = cand
                        break
        if match is None:
            merged.append(dict(ev))
            continue
        # Fill empty fields from the lower-priority record.
        for k, v in ev.items():
            if match.get(k) in (None, "", []):
                match[k] = v
        # Keep the higher-priority source label; record the merge.
        match.setdefault("mergedFrom", []).append(ev.get("source"))
    return merged


# ---------------------------------------------------------------- scoring

def holiday_adjacent(start: date, end: date, holidays: list[date]) -> bool:
    """True if any event day is a holiday or adjacent to one (+/-1 day)."""
    for h in holidays:
        if start - timedelta(days=1) <= h <= end + timedelta(days=1):
            return True
    return False


def score_event(ev: dict, wx: dict, pm: dict, holiday_dates: list[date]) -> dict:
    """Score an event. Missing forecast/AQ data -> no deduction (unknown),
    recorded in scoreNote. Never treat missing as 0 (the #11 lesson)."""
    city = ev.get("city")
    start = parse_date(ev.get("startDate"))
    end = parse_date(ev.get("endDate")) or start
    note: list[str] = []
    score = 100.0

    # Precipitation: max over the event's days within the 7-day forecast.
    precip = None
    apparent = None
    uv = None
    if city and start and end:
        series = wx.get(city, {})
        pvals = [series[d.isoformat()]["precipProb"]
                 for d in daterange(start, end)
                 if d.isoformat() in series and series[d.isoformat()]["precipProb"] is not None]
        avals = [series[d.isoformat()]["apparentMax"]
                 for d in daterange(start, end)
                 if d.isoformat() in series and series[d.isoformat()]["apparentMax"] is not None]
        uvals = [series[d.isoformat()]["uvMax"]
                 for d in daterange(start, end)
                 if d.isoformat() in series and series[d.isoformat()]["uvMax"] is not None]
        precip = max(pvals) if pvals else None
        apparent = max(avals) if avals else None
        uv = max(uvals) if uvals else None
    if precip is not None:
        ded = 0.5 * precip
        score -= ded
        note.append(f"강수확률 {precip:g}% → -{ded:.1f}")
    else:
        note.append("강수 예보 없음 → 감점 없음 (예보 범위 밖)")
    # PM2.5: max of the daily 24h means over the event's days (5-day window).
    pm25 = None
    if city and start and end:
        daily = pm.get(city, {})
        mvals = [daily[d.isoformat()]["mean"]
                 for d in daterange(start, end)
                 if d.isoformat() in daily]
        pm25 = max(mvals) if mvals else None
    if pm25 is not None:
        ded = 1.0 * max(0.0, pm25 - 25.0)
        score -= ded
        note.append(f"PM2.5 24h 평균 {pm25:.1f} → -{ded:.1f}")
    else:
        note.append("PM2.5 예보 없음 → 감점 없음 (예보 범위 밖)")
    if apparent is not None:
        ded = 8.0 * max(0.0, apparent - 38.0)
        score -= ded
        note.append(f"체감최고 {apparent:g}°C → -{ded:.1f}")
    else:
        note.append("체감온도 예보 없음 → 감점 없음")
    if start and end and holiday_adjacent(start, end, holiday_dates):
        score -= 10.0
        note.append("공휴일·연휴 인접 → -10")
    if ev.get("highlight"):
        score += 5.0
        note.append("TAT 하이라이트 → +5")
    score = max(0.0, min(100.0, round(score, 1)))
    out = dict(ev)
    out["score"] = score
    out["scoreNote"] = note
    out["precipProb"] = precip
    out["pm25Mean"] = pm25
    out["pm25Band"] = aqi_band(pm25)
    out["apparentMax"] = apparent
    out["uvMax"] = uv
    out["holidayAdjacent"] = bool(
        start and end and holiday_adjacent(start, end, holiday_dates))
    return out


# ---------------------------------------------------------------- main

def load_sample(root: str) -> dict:
    """Build a fetched.json-shaped dict from data/sample/* (no network)."""
    sys.path.insert(0, os.path.join(root, "scripts"))
    import fetch  # noqa: WPS433 - same-directory helper, stdlib only
    return fetch.load_sample(root)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Derive Thailand Festival Radar events")
    ap.add_argument("--in", dest="inp", default="data/fetched.json")
    ap.add_argument("--out", default="data/events.json")
    ap.add_argument("--summary-out", default="data/summary.json")
    ap.add_argument("--base-date", default=None, help="YYYY-MM-DD (ICT, default today)")
    ap.add_argument("--sample", action="store_true", help="use data/sample/*, no network")
    args = ap.parse_args(argv)

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    base = parse_date(args.base_date) if args.base_date else today_ict()
    if base is None:
        print("invalid --base-date", file=sys.stderr)
        return 2

    if args.sample:
        sample_path = os.path.join(root, "data", "sample", "fetched.json")
        if os.path.exists(sample_path):
            with open(sample_path, encoding="utf-8") as f:
                doc = json.load(f)
        else:
            doc = load_sample(root)
        doc["baseDate"] = base.isoformat()
        doc["isSample"] = True
    else:
        in_path = os.path.join(root, args.inp)
        if not os.path.exists(in_path):
            print(f"missing {args.inp} — run fetch.py first (or --sample)", file=sys.stderr)
            return 2
        with open(in_path, encoding="utf-8") as f:
            doc = json.load(f)

    sat, sun = next_weekend(base)
    window_end = base + timedelta(days=45)

    holidays = [parse_date(h.get("date")) for h in doc.get("holidays", [])]
    holiday_dates = [h for h in holidays if h is not None]

    wx: dict[str, dict] = {}
    pm: dict[str, dict] = {}
    for city in CITIES:
        wx[city] = daily_series((doc.get("weather") or {}).get(city))
        pm[city] = pm25_daily((doc.get("aq") or {}).get(city))

    # Weekend weather summary per city (Sat/Sun max).
    city_summary: dict[str, dict] = {}
    for city in CITIES:
        series = wx[city]
        days = [series[d.isoformat()] for d in (sat, sun) if d.isoformat() in series]
        pvals = [d["precipProb"] for d in days if d["precipProb"] is not None]
        avals = [d["apparentMax"] for d in days if d["apparentMax"] is not None]
        uvals = [d["uvMax"] for d in days if d["uvMax"] is not None]
        pm_vals = [pm[city][d.isoformat()]["mean"]
                   for d in (sat, sun) if d.isoformat() in pm[city]]
        pm_mean = max(pm_vals) if pm_vals else None
        city_summary[city] = {
            "precipMax": max(pvals) if pvals else None,
            "apparentMax": max(avals) if avals else None,
            "uvMax": max(uvals) if uvals else None,
            "pm25Mean": pm_mean,
            "pm25Band": aqi_band(pm_mean),
        }

    merged = merge_events(doc.get("events", []))
    kept: list[dict] = []
    dropped_out = 0
    for ev in merged:
        start = parse_date(ev.get("startDate"))
        end = parse_date(ev.get("endDate")) or start
        if start is None or end is None:
            dropped_out += 1
            continue
        if end < base or start > window_end:
            dropped_out += 1
            continue
        kept.append(score_event(ev, wx, pm, holiday_dates))
    kept.sort(key=lambda e: (-e["score"], e.get("startDate", ""), e.get("nameEn") or ""))

    drop_summary = {
        "rain70": sum(1 for e in kept if (e.get("precipProb") or 0) >= 70),
        "pm25Orange": sum(1 for e in kept
                          if e.get("pm25Band") and e["pm25Band"]["index"] >= 3),
        "tentativeOnly": sum(1 for e in kept if e.get("status") == "tentative"),
    }

    events_doc = {
        "generatedAt": datetime.now(ICT).isoformat(),
        "baseDate": base.isoformat(),
        "weekend": {"sat": sat.isoformat(), "sun": sun.isoformat()},
        "isSample": bool(doc.get("isSample")),
        "congestionNote": CONGESTION_NOTE,
        "total": len(kept),
        "passed": len(kept),
        "dropped": {"rain": 0, "crowd": 0, "other": dropped_out,
                    "outOfWindow": dropped_out},
        "dropSummary": drop_summary,
        "cities": city_summary,
        "festivals": kept,
        "news": doc.get("news", []),
        "sourceStatus": doc.get("sourceStatus", {}),
    }
    summary_doc = {
        "generatedAt": events_doc["generatedAt"],
        "baseDate": base.isoformat(),
        "weekend": events_doc["weekend"],
        "isSample": bool(doc.get("isSample")),
        "congestionNote": CONGESTION_NOTE,
        "total": len(kept),
        "dropSummary": drop_summary,
        "cities": city_summary,
    }

    out_path = os.path.join(root, args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(events_doc, f, ensure_ascii=False, indent=1)
    sum_path = os.path.join(root, args.summary_out)
    os.makedirs(os.path.dirname(sum_path), exist_ok=True)
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(summary_doc, f, ensure_ascii=False, indent=1)

    size_kb = os.path.getsize(out_path) / 1024
    print(f"[derive] weekend {sat} ~ {sun} | total {len(kept)} | "
          f"dropped out-of-window {dropped_out} | sample={bool(doc.get('isSample'))} | "
          f"{args.out} {size_kb:.1f}KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
