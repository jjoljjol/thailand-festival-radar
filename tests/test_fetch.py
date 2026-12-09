"""Tests for scripts/fetch.py — response-code robustness, location parsing,
L3 validation, RSS parsing, sample mode."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import fetch  # noqa: E402


def test_tat_ok_int_200():
    assert fetch.tat_ok({"response_code": 200, "result": {"lists": []}}) is True


def test_tat_ok_str_200():
    assert fetch.tat_ok({"response_code": "200", "result": {}}) is True


def test_tat_ok_str_success():
    assert fetch.tat_ok({"response_code": "Success", "result": {}}) is True


def test_tat_ok_missing_code_with_result():
    # #11 lesson: a present result with no usable code still counts.
    assert fetch.tat_ok({"result": {"lists": []}}) is True


def test_tat_ok_failure_codes():
    assert fetch.tat_ok({"response_code": 404}) is False
    assert fetch.tat_ok({"response_code": "00"}) is False
    assert fetch.tat_ok({}) is False
    assert fetch.tat_ok("not a dict") is False


def test_parse_location_valid():
    lat, lon = fetch.parse_location("17.9011726, 101.7036666")
    assert lat == 17.9011726 and lon == 101.7036666


def test_parse_location_missing_or_bad():
    assert fetch.parse_location(None) == (None, None)
    assert fetch.parse_location("") == (None, None)
    assert fetch.parse_location("no coords here") == (None, None)
    assert fetch.parse_location("999, 999") == (None, None)  # out of range


def test_fee_text():
    assert fetch.fee_text({"TICKETPRICEADULTTH": "100"}) == "100"
    assert fetch.fee_text({"TICKETPRICEADULTTH": None,
                           "TICKETPRICEADULTNONTH": "500"}) == "500"
    assert fetch.fee_text({}) is None


def test_l3_requires_source_url_and_verified_at(tmp_path):
    root = tmp_path
    curated = root / "data" / "curated"
    curated.mkdir(parents=True)
    doc = {"items": [
        {"nameEn": "Good", "city": "bangkok", "startDate": "2027-04-13",
         "endDate": "2027-04-15", "sourceUrl": "https://example.com",
         "verifiedAt": "2026-12-09"},
        {"nameEn": "NoUrl", "city": "bangkok", "startDate": "2027-04-13",
         "endDate": "2027-04-15", "verifiedAt": "2026-12-09"},
        {"nameEn": "NoDate", "city": "bangkok", "startDate": "2027-04-13",
         "endDate": "2027-04-15", "sourceUrl": "https://example.com"},
    ]}
    (curated / "festivals.th.json").write_text(json.dumps(doc), encoding="utf-8")
    status: dict = {}
    from datetime import date
    out = fetch.fetch_l3(str(root), date(2026, 12, 9), status)
    assert len(out) == 1
    assert out[0]["nameEn"] == "Good"
    assert status["L3"]["skipped"] == 2


def test_l4_rss_keyword_filter():
    rss = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>Bangkok Music Festival opens</title>
        <link>https://example.com/1</link><pubDate>Wed, 09 Dec 2026 10:00:00 +0000</pubDate></item>
      <item><title>New visa rules announced</title>
        <link>https://example.com/2</link><pubDate>Wed, 09 Dec 2026 09:00:00 +0000</pubDate></item>
      <item><title>Chiang Mai countdown 2027</title>
        <link>https://example.com/3</link><pubDate>Tue, 08 Dec 2026 09:00:00 +0000</pubDate></item>
    </channel></rss>"""
    import unittest.mock as mock
    status: dict = {}
    with mock.patch.object(fetch, "http_get", return_value=rss.encode()):
        out = fetch.fetch_l4(status)
    assert status["L4"]["ok"] is True
    assert len(out) == 2
    assert out[0]["title"] == "Bangkok Music Festival opens"
    assert out[1]["title"] == "Chiang Mai countdown 2027"


def test_l2_thai_slug_is_quoted(tmp_path):
    """Regression: Thai slugs in get_detail URLs must be percent-encoded —
    unquoted they raised 'ascii codec can't encode characters' (live
    2026-12-09: 4 slugs failed)."""
    import urllib.parse
    import unittest.mock as mock
    slug = "งานปีใหม่-กาชาดจังหวัดตราด-3"
    assert urllib.parse.quote(slug, safe="") == (
        "%E0%B8%87%E0%B8%B2%E0%B8%99%E0%B8%9B%E0%B8%B5%E0%B9%83%E0%B8%AB%E0%B8%A1%E0%B9%88"
        "-%E0%B8%81%E0%B8%B2%E0%B8%8A%E0%B8%B2%E0%B8%94%E0%B8%88%E0%B8%B1%E0%B8%87%E0%B8%AB%E0%B8%A7%E0%B8%B1%E0%B8%94%E0%B8%95%E0%B8%A3%E0%B8%B2%E0%B8%94-3")
    # fetch_l2 must pass an ASCII-only URL to get_with_retries.
    captured: list[str] = []
    list_payload = {"response_code": 200, "result": {"lists": [
        {"slug": slug, "name": "Thai Event"}]}}
    detail_payload = {"response_code": 200, "result": {
        "name": "Thai Event", "destination": {"name": "Bangkok"},
        "event_start_date": "2026-12-12", "event_end_date": "2026-12-13",
        "latitude": 13.75, "longitude": 100.5,
        "contact": {"phones": [], "urls": []}, "banner_images": [],
        "introduction": "x", "is_pin": False, "location": "Bangkok"}}

    def fake_get(url, tries=3, base_delay=1.0):
        captured.append(url)
        return detail_payload if "get_detail" in url else list_payload

    status: dict = {}
    with mock.patch.object(fetch, "get_with_retries", side_effect=fake_get):
        with mock.patch.object(fetch.time, "sleep"):
            out = fetch.fetch_l2(str(tmp_path), __import__("datetime").date(2026, 12, 9), status)
    assert all(u.isascii() for u in captured), captured
    assert status["L2"]["ok"] is True
    assert len(out) == 1 and out[0]["city"] == "bangkok"


def test_load_sample_structure():
    root = os.path.join(os.path.dirname(__file__), "..")
    doc = fetch.load_sample(root)
    assert doc["isSample"] is True
    assert len(doc["events"]) == 6
    assert "bangkok" in doc["weather"] and "chiangmai" in doc["weather"]
    assert "bangkok" in doc["aq"] and "chiangmai" in doc["aq"]
    assert len(doc["holidays"]) > 0
    assert all("sourceUrl" in e and "fetchedAt" in e for e in doc["events"])
