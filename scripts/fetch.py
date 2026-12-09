#!/usr/bin/env python3
"""fetch.py — Thailand Festival Radar collection step.

Four layers + holidays + weather/air quality. No API key is needed anywhere
(all sources are keyless), so there is nothing secret to leak.

  L1  TAT open data activity.json (60.6MB, 20,334 records) via CKAN API.
      last_modified is checked first; no re-download when unchanged (cache).
  L2  TAT explore API get_list / get_detail (the tourismthailand.org
      homepage's own API — NOT a documented Open API, so best-effort).
      1s between requests, 3 retries with backoff, then skip.
  L3  data/curated/festivals.th.json (curated recurring festivals, data).
  L4  TAT newsroom RSS, keyword-filtered.
  AUX Bank of Thailand holidays (data/holidays.th.json).
  WX  Open-Meteo forecast (7d) + air quality hourly PM2.5 (5d), per city.

Each layer runs in its own try/except — one layer dying must not break the
build; sourceStatus records success/failure per layer.

#11 Phase 5 lesson applied here:
  (a) Never assume a response-code format. TAT returns response_code as an
      INT 200 (verified live 2026-12-09); accept int 200, str "200"/"Success",
      or a present result object with no code at all.
  (b) Coordinates / area codes may be missing (TAT LOCATION exists in only
      32% of records). Missing coords must not break the build: the record
      stays, with lat/lon None and no map link.

Output: data/fetched.json (derive.py input). Raw cache in data/raw/
(gitignored, never committed). Stdlib only.

Usage:
  python scripts/fetch.py [--out data/fetched.json] [--base-date YYYY-MM-DD]
  python scripts/fetch.py --dry-run     # plan only, no network, exit 0
  python scripts/fetch.py --sample      # build from data/sample/*, no network
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

# ---------------------------------------------------------------- constants

CITIES = {
    "bangkok": {
        "lat": 13.7563, "lon": 100.5018,
        "dest_id": 219,
        "province_th": "กรุงเทพมหานคร",
        "name_en": "Bangkok", "name_th": "กรุงเทพมหานคร",
    },
    "chiangmai": {
        "lat": 18.7883, "lon": 98.9853,
        "dest_id": 101,
        "province_th": "เชียงใหม่",
        "name_en": "Chiang Mai", "name_th": "เชียงใหม่",
    },
}

CKAN_PACKAGE = "https://datacatalog.tat.or.th/api/3/action/package_show?id=458dcb66-2093-4b29-adc7-82284b4c3ae6"
ACTIVITY_URL = ("https://datacatalog.tat.or.th/dataset/458dcb66-2093-4b29-adc7-82284b4c3ae6"
                "/resource/fa7a2cd7-0057-4152-a8df-78728515dcfe/download/activity.json")
EXPLORE_LIST = "https://api.tourismthailand.org/api/explore/get_list"
EXPLORE_DETAIL = "https://api.tourismthailand.org/api/explore/get_detail"
TATNEWS_FEED = "https://www.tatnews.org/feed/"
OPENMETEO_FORECAST = "https://api.open-meteo.com/v1/forecast"
OPENMETEO_AQ = "https://air-quality-api.open-meteo.com/v1/air-quality"

NEWS_KEYWORDS = re.compile(
    r"festival|fair|concert|countdown|celebration|expo|bangkok|chiang mai",
    re.IGNORECASE,
)

UA = {"User-Agent": "Mozilla/5.0 (Thailand Festival Radar; +https://jjoljjol.github.io/thailand-festival-radar/)"}
TIMEOUT = 60

ICT = timezone(timedelta(hours=7))


# ---------------------------------------------------------------- helpers

def today_ict(base: date | None = None) -> date:
    if base is not None:
        return base
    return datetime.now(ICT).date()


def parse_date(value) -> date | None:
    """Parse YYYY-MM-DD (also accepts 'YYYY-MM-DD HH:MM:SS')."""
    if not value:
        return None
    s = str(value).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def parse_location(value) -> tuple[float | None, float | None]:
    """TAT LOCATION is a 'lat, lon' string; only 32% of records have it."""
    if not value:
        return None, None
    parts = str(value).split(",")
    if len(parts) != 2:
        return None, None
    try:
        lat, lon = float(parts[0].strip()), float(parts[1].strip())
    except ValueError:
        return None, None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    return lat, lon


def http_get(url: str, timeout: int = TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_get_json(url: str, timeout: int = TIMEOUT):
    return json.loads(http_get(url, timeout=timeout).decode("utf-8"))


def get_with_retries(url: str, tries: int = 3, base_delay: float = 1.0):
    """GET with backoff; raises the last error after `tries` attempts."""
    last: Exception | None = None
    for attempt in range(tries):
        try:
            return http_get_json(url)
        except Exception as exc:  # noqa: BLE001 - retried, then re-raised
            last = exc
            if attempt < tries - 1:
                time.sleep(base_delay * (2 ** attempt))
    raise last  # type: ignore[misc]


def tat_ok(payload) -> bool:
    """TAT explore API success check.

    #11 lesson: never assume the code format. Verified live 2026-12-09:
    response_code is an INT 200. Accept int 200, str "200"/"Success", or a
    present result object with no usable code.
    """
    if not isinstance(payload, dict):
        return False
    code = payload.get("response_code", payload.get("responseCode"))
    if code is None:
        return isinstance(payload.get("result"), (dict, list))
    if isinstance(code, int):
        return code == 200
    if isinstance(code, str):
        return code.strip() in ("200", "Success", "success", "OK")
    return False


def norm_text(value) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def to_float(value) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def fee_text(rec: dict) -> str | None:
    """Prefer Thai adult price, then foreign adult price."""
    for key in ("TICKETPRICEADULTTH", "TICKETPRICEADULTNONTH"):
        v = rec.get(key)
        if v is not None and str(v).strip() not in ("", "0"):
            return str(v).strip()
    return None


# ---------------------------------------------------------------- L1: TAT open data

def fetch_l1(root: str, base: date, status: dict) -> list[dict]:
    """Download (cached) activity.json, filter Bangkok/Chiang Mai + window."""
    raw_dir = os.path.join(root, "data", "raw")
    os.makedirs(raw_dir, exist_ok=True)
    raw_path = os.path.join(raw_dir, "activity.json")
    meta_path = os.path.join(raw_dir, "l1_meta.json")

    win_start = base - timedelta(days=90)
    win_end = base + timedelta(days=365)

    try:
        ckan = http_get_json(CKAN_PACKAGE, timeout=30)
        resources = ckan.get("result", {}).get("resources", []) if isinstance(ckan, dict) else []
        last_modified = None
        for res in resources:
            if res.get("size") and int(res["size"]) > 10_000_000:
                last_modified = res.get("last_modified")
                break
        cached_meta = {}
        if os.path.exists(meta_path):
            with open(meta_path, encoding="utf-8") as f:
                cached_meta = json.load(f)
        if (last_modified and cached_meta.get("last_modified") == last_modified
                and os.path.exists(raw_path)):
            status["L1"] = {"ok": True, "cached": True, "note": "last_modified unchanged"}
        else:
            print("[fetch] L1: downloading activity.json (60.6MB)...", flush=True)
            data = http_get(ACTIVITY_URL, timeout=300)
            with open(raw_path, "wb") as f:
                f.write(data)
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump({"last_modified": last_modified, "size": len(data)}, f)
            status["L1"] = {"ok": True, "cached": False, "bytes": len(data)}
        with open(raw_path, encoding="utf-8") as f:
            doc = json.load(f)
        keys = list(doc.keys())
        if len(keys) != 1:
            raise ValueError(f"L1: expected 1 top-level key, got {len(keys)}")
        records = doc[keys[0]]
    except Exception as exc:  # noqa: BLE001 - layer isolated, recorded
        status["L1"] = {"ok": False, "error": str(exc)[:200]}
        return []

    provinces = {c["province_th"]: city for city, c in CITIES.items()}
    out: list[dict] = []
    kept = 0
    for rec in records:
        city = provinces.get(rec.get("PROVINCE"))
        if city is None:
            continue
        start = parse_date(rec.get("STARTDATE"))
        end = parse_date(rec.get("ENDDATE")) or start
        if start is None or end is None:
            continue
        if end < win_start or start > win_end:
            continue
        kept += 1
        lat, lon = parse_location(rec.get("LOCATION"))
        fee = fee_text(rec)
        out.append({
            "name": norm_text(rec.get("NAME")) or norm_text(rec.get("NAME_EN")) or "Untitled",
            "nameTh": norm_text(rec.get("NAME")),
            "nameEn": norm_text(rec.get("NAME_EN")),
            "nameKo": None,
            "city": city,
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "place": norm_text(rec.get("TATEVENTPLACEDETAIL")),
            "lat": lat, "lon": lon,
            "phone": norm_text(rec.get("PHONE")),
            "website": norm_text(rec.get("WEBSITE")),
            "feeThb": fee,
            "free": None if fee is None else (fee == "0"),
            "indoor": None,
            "highlight": str(rec.get("TAT_HIGHLIGHT", "")).strip().upper() == "TRUE",
            "type": norm_text(rec.get("TATEVENTTYPENAME")),
            "description": norm_text(rec.get("DESCRIPTION_EN")) or norm_text(rec.get("DESCRIPTION")),
            "descriptionEn": norm_text(rec.get("DESCRIPTION_EN")),
            "source": "L1", "sourceLabel": "TAT 공식",
            "sourceUrl": "https://datacatalog.tat.or.th/dataset/458dcb66-2093-4b29-adc7-82284b4c3ae6",
            "fetchedAt": base.isoformat(),
            "status": "confirmed",
            "image": None,
        })
    status["L1"]["records"] = len(records)
    status["L1"]["kept"] = kept
    return out


# ---------------------------------------------------------------- L2: TAT explore API

def fetch_l2(root: str, base: date, status: dict) -> list[dict]:
    """get_list (all + per city) then get_detail for new slugs only."""
    raw_dir = os.path.join(root, "data", "raw")
    os.makedirs(raw_dir, exist_ok=True)
    seen_path = os.path.join(raw_dir, "l2_seen.json")
    seen: set[str] = set()
    if os.path.exists(seen_path):
        try:
            with open(seen_path, encoding="utf-8") as f:
                seen = set(json.load(f))
        except (OSError, ValueError):
            seen = set()

    try:
        lists: list[dict] = []
        for dest in (None, 219, 101):
            q = ("?Language=en&menu=event&page=1&perpage=50"
                 "&sort_by=datetime_updated_desc")
            if dest:
                q += f"&destination_id={dest}"
            payload = get_with_retries(EXPLORE_LIST + q, tries=3)
            if not tat_ok(payload):
                raise ValueError(f"L2 get_list response_code={payload.get('response_code')!r}")
            lists.extend(payload.get("result", {}).get("lists", []))
        by_slug: dict[str, dict] = {}
        for item in lists:
            slug = item.get("slug")
            if slug:
                by_slug.setdefault(slug, item)
        new_slugs = [s for s in by_slug if s not in seen]
        out: list[dict] = []
        for slug in new_slugs:
            time.sleep(1.0)  # 1s between requests
            try:
                # Slugs may contain Thai script — percent-encode, or
                # urllib raises "'ascii' codec can't encode characters"
                # (verified live 2026-12-09: 4 Thai slugs failed unquoted).
                qslug = urllib.parse.quote(slug, safe="")
                payload = get_with_retries(
                    EXPLORE_DETAIL + f"?Language=en&slug={qslug}&menu=event", tries=3)
                if not tat_ok(payload):
                    raise ValueError(f"L2 get_detail response_code={payload.get('response_code')!r}")
                det = payload.get("result", {})
            except Exception as exc:  # noqa: BLE001 - skip this slug, keep others
                print(f"[fetch] L2: detail failed for {slug}: {exc}", flush=True)
                continue
            dest = det.get("destination") or {}
            dest_name = dest.get("name", "") if isinstance(dest, dict) else ""
            city = None
            if "Bangkok" in dest_name:
                city = "bangkok"
            elif "Chiang Mai" in dest_name:
                city = "chiangmai"
            if city is None:
                # Keep only Bangkok / Chiang Mai events.
                continue
            start = parse_date(det.get("event_start_date"))
            end = parse_date(det.get("event_end_date")) or start
            if start is None:
                continue
            lat = to_float(det.get("latitude"))
            lon = to_float(det.get("longitude"))
            contact = det.get("contact") or {}
            phones = contact.get("phones") or []
            urls = contact.get("urls") or []
            images = det.get("banner_images") or []
            out.append({
                "name": norm_text(det.get("name")) or slug,
                "nameTh": None,
                "nameEn": norm_text(det.get("name")),
                "nameKo": None,
                "city": city,
                "startDate": start.isoformat(),
                "endDate": (end or start).isoformat(),
                "place": norm_text(det.get("location")),
                "lat": lat, "lon": lon,
                "phone": phones[0] if phones else None,
                "website": urls[0] if urls else None,
                "feeThb": None,
                "free": None,
                "indoor": None,
                "highlight": bool(det.get("is_pin")),
                "type": None,
                "description": norm_text(det.get("introduction")),
                "descriptionEn": norm_text(det.get("introduction")),
                "source": "L2", "sourceLabel": "TAT",
                "sourceUrl": ("https://api.tourismthailand.org/api/explore/"
                              f"get_detail?slug={urllib.parse.quote(slug, safe='')}"),
                "fetchedAt": base.isoformat(),
                "status": "confirmed",
                "image": images[0] if images else None,
            })
            seen.add(slug)
        with open(seen_path, "w", encoding="utf-8") as f:
            json.dump(sorted(seen), f)
        status["L2"] = {"ok": True, "listed": len(by_slug), "new": len(new_slugs),
                        "kept": len(out)}
        return out
    except Exception as exc:  # noqa: BLE001 - layer isolated, recorded
        status["L2"] = {"ok": False, "error": str(exc)[:200]}
        return []


# ---------------------------------------------------------------- L3: curated

def fetch_l3(root: str, base: date, status: dict) -> list[dict]:
    """Load data/curated/festivals.th.json (data, not code)."""
    path = os.path.join(root, "data", "curated", "festivals.th.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        items = doc.get("items", [])
        out: list[dict] = []
        skipped = 0
        for it in items:
            if not it.get("sourceUrl") or not it.get("verifiedAt"):
                skipped += 1
                continue
            start = parse_date(it.get("startDate"))
            end = parse_date(it.get("endDate")) or start
            if start is None or it.get("city") not in CITIES:
                skipped += 1
                continue
            out.append({
                "name": it.get("nameEn") or it.get("name"),
                "nameTh": it.get("nameTh"),
                "nameEn": it.get("nameEn"),
                "nameKo": it.get("nameKo"),
                "city": it["city"],
                "startDate": start.isoformat(),
                "endDate": (end or start).isoformat(),
                "place": it.get("place"),
                "lat": to_float(it.get("lat")),
                "lon": to_float(it.get("lon")),
                "phone": it.get("phone"),
                "website": it.get("website"),
                "feeThb": it.get("feeThb"),
                "free": it.get("free"),
                "indoor": it.get("indoor"),
                "highlight": bool(it.get("highlight")),
                "type": it.get("type"),
                "description": it.get("descriptionEn") or it.get("description"),
                "descriptionEn": it.get("descriptionEn"),
                "source": "L3", "sourceLabel": "AIorSI 편집",
                "sourceUrl": it["sourceUrl"],
                "fetchedAt": it["verifiedAt"],
                "status": it.get("status", "tentative"),
                "image": None,
            })
        status["L3"] = {"ok": True, "kept": len(out), "skipped": skipped}
        return out
    except Exception as exc:  # noqa: BLE001 - layer isolated, recorded
        status["L3"] = {"ok": False, "error": str(exc)[:200]}
        return []


# ---------------------------------------------------------------- L4: TAT newsroom RSS

def fetch_l4(status: dict) -> list[dict]:
    """Parse tatnews.org RSS, keyword-filter to festival news."""
    try:
        raw = http_get(TATNEWS_FEED, timeout=30)
        root = ET.fromstring(raw)
        items: list[dict] = []
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            if not title or not NEWS_KEYWORDS.search(title):
                continue
            d = parse_date(pub[5:16] if len(pub) >= 16 else pub)
            items.append({
                "title": title, "link": link,
                "date": d.isoformat() if d else None,
                "source": "TAT 뉴스",
            })
        status["L4"] = {"ok": True, "kept": len(items)}
        return items
    except Exception as exc:  # noqa: BLE001 - layer isolated, recorded
        status["L4"] = {"ok": False, "error": str(exc)[:200]}
        return []


# ---------------------------------------------------------------- holidays / weather / AQ

def load_holidays(root: str, status: dict) -> list[dict]:
    path = os.path.join(root, "data", "holidays.th.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        holidays = doc.get("holidays", [])
        status["holidays"] = {"ok": True, "kept": len(holidays)}
        return holidays
    except Exception as exc:  # noqa: BLE001 - layer isolated, recorded
        status["holidays"] = {"ok": False, "error": str(exc)[:200]}
        return []


def fetch_weather(status: dict) -> dict:
    """Open-Meteo forecast (7d) + air-quality hourly PM2.5 (5d), per city."""
    weather: dict = {}
    aq: dict = {}
    for city, cfg in CITIES.items():
        try:
            url = (f"{OPENMETEO_FORECAST}?latitude={cfg['lat']}&longitude={cfg['lon']}"
                   "&daily=weather_code,precipitation_probability_max,precipitation_sum,"
                   "uv_index_max,temperature_2m_max,temperature_2m_min,apparent_temperature_max"
                   "&timezone=Asia%2FBangkok&forecast_days=7")
            weather[city] = http_get_json(url, timeout=30)
        except Exception as exc:  # noqa: BLE001 - recorded, derive handles missing
            weather[city] = None
            status.setdefault("weather", {})[city] = {"ok": False, "error": str(exc)[:200]}
        else:
            status.setdefault("weather", {})[city] = {"ok": True}
        try:
            url = (f"{OPENMETEO_AQ}?latitude={cfg['lat']}&longitude={cfg['lon']}"
                   "&hourly=pm2_5,pm10,us_aqi&timezone=Asia%2FBangkok&forecast_days=5")
            aq[city] = http_get_json(url, timeout=30)
        except Exception as exc:  # noqa: BLE001 - recorded, derive handles missing
            aq[city] = None
            status.setdefault("aq", {})[city] = {"ok": False, "error": str(exc)[:200]}
        else:
            status.setdefault("aq", {})[city] = {"ok": True}
    return {"weather": weather, "aq": aq}


# ---------------------------------------------------------------- sample mode

def load_sample(root: str) -> dict:
    """Build a fetched.json-shaped dict from data/sample/* (no network)."""
    sample_dir = os.path.join(root, "data", "sample")
    with open(os.path.join(sample_dir, "festivals.json"), encoding="utf-8") as f:
        events = json.load(f)["events"]
    with open(os.path.join(sample_dir, "weather.json"), encoding="utf-8") as f:
        weather = json.load(f)
    with open(os.path.join(sample_dir, "aq.json"), encoding="utf-8") as f:
        aq = json.load(f)
    with open(os.path.join(sample_dir, "news.json"), encoding="utf-8") as f:
        news = json.load(f)["news"]
    holidays = load_holidays(root, {})
    return {
        "generatedAt": datetime.now(ICT).isoformat(),
        "baseDate": today_ict().isoformat(),
        "isSample": True,
        "sourceStatus": {
            "L1": {"ok": True, "sample": True},
            "L2": {"ok": True, "sample": True},
            "L3": {"ok": True, "sample": True},
            "L4": {"ok": True, "sample": True},
            "holidays": {"ok": True, "sample": True},
            "weather": {"bangkok": {"ok": True, "sample": True},
                        "chiangmai": {"ok": True, "sample": True}},
            "aq": {"bangkok": {"ok": True, "sample": True},
                   "chiangmai": {"ok": True, "sample": True}},
        },
        "events": events,
        "weather": weather,
        "aq": aq,
        "holidays": holidays,
        "news": news,
    }


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch Thailand Festival Radar data")
    ap.add_argument("--out", default="data/fetched.json")
    ap.add_argument("--base-date", default=None, help="YYYY-MM-DD (ICT, default today)")
    ap.add_argument("--dry-run", action="store_true", help="print plan, no network")
    ap.add_argument("--sample", action="store_true", help="build from data/sample/*")
    args = ap.parse_args(argv)

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    base = parse_date(args.base_date) if args.base_date else today_ict()
    if base is None:
        print("invalid --base-date", file=sys.stderr)
        return 2

    if args.dry_run:
        print("[fetch] dry-run plan (no network):")
        print("  L1: TAT activity.json via CKAN last_modified check -> data/raw/")
        print("  L2: get_list (all + dest 219/101) -> get_detail (new slugs, 1s gap)")
        print("  L3: data/curated/festivals.th.json")
        print("  L4: tatnews.org RSS, keyword filter")
        print("  AUX: data/holidays.th.json")
        print("  WX: Open-Meteo forecast (7d) + air-quality hourly (5d), BKK + CNX")
        print(f"  out: {args.out}  base-date: {base.isoformat()} (ICT)")
        return 0

    if args.sample:
        doc = load_sample(root)
        doc["baseDate"] = base.isoformat()
        out_path = os.path.join(root, args.out)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print(f"[fetch] sample mode: {len(doc['events'])} events -> {args.out}")
        return 0

    status: dict = {}
    events: list[dict] = []
    events += fetch_l1(root, base, status)
    events += fetch_l2(root, base, status)
    events += fetch_l3(root, base, status)
    news = fetch_l4(status)
    holidays = load_holidays(root, status)
    wx = fetch_weather(status)

    doc = {
        "generatedAt": datetime.now(ICT).isoformat(),
        "baseDate": base.isoformat(),
        "isSample": False,
        "sourceStatus": status,
        "events": events,
        "weather": wx["weather"],
        "aq": wx["aq"],
        "holidays": holidays,
        "news": news,
    }
    out_path = os.path.join(root, args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"[fetch] {len(events)} events, {len(news)} news -> {args.out}")
    for key, val in status.items():
        print(f"  {key}: {val}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
