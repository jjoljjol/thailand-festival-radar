# Festival Radar Thailand (태국 축제레이더 · BKK · CNX)

A static PWA that picks weekend festivals in Bangkok and Chiang Mai that are
neither rainy nor smoggy. (TAT public data + Open-Meteo, no API key needed.)

방콕·치앙마이 주말 축제를 날씨·미세먼지로 골라 주는 정적 PWA. (TAT 공공데이터 + Open-Meteo)

- Live URL (목표): <https://jjoljjol.github.io/thailand-festival-radar/>
- Cities (대상 도시): Bangkok (13.7563, 100.5018) · Chiang Mai (18.7883, 98.9853)
- Timezone (시간대): `Asia/Bangkok` (UTC+7)
- Ops (운영 형태): GitHub Actions builds a daily snapshot and deploys it to
  GitHub Pages as a static site (no server). 매일 스냅샷을 만들어 GitHub Pages에
  정적 배포 (서버 없음).

## Task / 계획

Task issue: <https://github.com/jjoljjol/jjoljjol-agent-cowork/issues/12>

| Phase | Owner | Scope |
|---|---|---|
| 1 | Buffy | Repo · Pages · CI setup (these files) / 레포·Pages·CI 세팅 |
| 2 | Muse.ai | `scripts/fetch.py` · `scripts/derive.py` + `templates/` PWA, `muse/mvp` PR |
| 3 | 파티글 | Review · merge · live verification · launch / 리뷰·머지·라이브 검증·런칭 |

## How it works / 동작 방식

1. **Fetch** (`scripts/fetch.py`, stdlib only, no keys): four layers + holidays
   + weather.
   - **L1** — TAT open data `activity.json` (60.6 MB, 20,334 records) via CKAN
     `last_modified` cache check. Filtered to Bangkok / Chiang Mai
     (Thai `PROVINCE` + coordinate boxes) and the last 90 days → next 12 months.
   - **L2** — TAT explore API `get_list` / `get_detail` (the
     tourismthailand.org homepage's own API — undocumented, best-effort).
     1 s between requests, 3 retries with backoff, then skip.
   - **L3** — `data/curated/festivals.th.json` (curated recurring festivals;
     every item needs `sourceUrl` + `verifiedAt`).
   - **L4** — TAT newsroom RSS (`tatnews.org/feed`), keyword-filtered.
   - **Holidays** — `data/holidays.th.json` (Bank of Thailand, 2026–2027).
   - **Weather / AQ** — Open-Meteo forecast (7 d) + air-quality hourly PM2.5
     (5 d), per city. CC BY 4.0 (attribution required).
   - Each layer is isolated with its own try/except; one failing layer never
     breaks the build (`sourceStatus` records per-layer success/failure).
2. **Derive** (`scripts/derive.py`): PM2.5 hourly → daily 24 h mean/max,
   Thai AQI bands (blue 0–15 / green 15.1–25 / yellow 25.1–37.5 / orange
   37.6–75 / red 75.1+ µg/m³, legal limit 37.5), weekend max rain chance /
   feels-like / UV, merge + dedup (normalized key, 3 km + date-overlap rule,
   priority L2 > L1 > L3), then the score:
   `100 − 0.5×rain% − 1.0×max(0, PM2.5−25) − 8×max(0, feelsLike−38) − 10×(holiday-adjacent) + 5×(TAT highlight)`,
   clamped 0–100, with a per-item breakdown in `scoreNote`.
   **There is no congestion forecast for Thailand** — the app says so on screen
   and in the docs; only the holiday / event-type proxy is used.
   `python scripts/derive.py --sample` works with no key and no network.
3. **PWA** (`templates/`): city tabs (Bangkok | Chiang Mai), base date (ICT),
   weekend weather summary, festival cards with score / PM2.5 band / source
   badge, filters (this weekend / next 7 days / this month · indoor ·
   free/paid · highlight), drop summary, detail view (dates · place · coords
   with Google Maps link · phone · website · fee THB · intro EN/TH · source ·
   base date). KO/EN toggle via `i18n/ko.json` + `en.json` (no hardcoded
   strings). `manifest.json` + service worker (stale-while-revalidate) +
   offline notice, dark/light, no overflow at 390 px.
   **Zero ads / tracking scripts** — non-commercial, so the Open-Meteo free
   terms hold.

## Structure / 구조

```
scripts/fetch.py      # L1 TAT open data, L2 TAT explore API, L3 curation, L4 TAT news, holidays
scripts/derive.py     # PM2.5 daily aggregation, weekend weather, merge/dedup, scoring
templates/            # static PWA (index/sources/disclaimer/privacy, app.js, styles.css, sw.js, manifest.json)
i18n/                 # ko.json, en.json (all UI strings — no hardcoding)
data/curated/         # festivals.th.json (curated data, not code)
data/holidays.th.json # Bank of Thailand holidays 2026–2027
data/sample/          # sample fallback data (fetch --sample / derive --sample)
tests/                # pytest: merge/dedup, score formula, PM2.5 aggregation, holidays, sample fallback
.github/workflows/    # snapshot.yml (daily deploy), gitleaks.yml (secret scan)
```

## Local development / 로컬 실행

```bash
python -m pytest tests/ -q
python scripts/fetch.py --sample   # or: python scripts/fetch.py   (live, ~1 min)
python scripts/derive.py --sample
# assemble + serve
rm -rf _site && mkdir -p _site/data
cp templates/* _site/ && cp -r i18n _site/i18n
cp data/events.json data/summary.json _site/data/
python -m http.server 8000 --directory _site
# → http://localhost:8000/
```

## Data notes (verified live 2026-12-09) / 데이터 현황

- **L1 is an archive, not a live feed.** `activity.json` (20,334 records,
  last modified 2026-06-11, updated yearly) has only 25 not-yet-ended records
  nationwide and **0 upcoming Bangkok/Chiang Mai events**. Upcoming events
  therefore come from L2 + L3. (TAT 데이터는 연 1회 갱신되는 아카이브라,
  당장 방콕·치앙마이 예정 행사는 L2 실시간 API + L3 큐레이션에서 옵니다.)
- **L2 lists very few events.** The live API returns 7 events nationally and
  **0 for Bangkok (219) / Chiang Mai (101)** at the moment.
- The curated layer (L3) currently carries the product: 10 items, 2 inside
  the 45-day window (Bangkok Countdown 2027, Bo Sang Umbrella Festival 2027).
- Thai slugs in L2 detail URLs are percent-encoded (unquoted they crashed
  with an ASCII-codec error — fixed, regression test included).

## Rules / 규칙

- No secrets are created or committed. Every source here is keyless.
  비밀값을 만들지도, 커밋하지도 않는다. 이 앱의 소스는 키가 필요 없다.
- Never present an unconfirmed festival date as confirmed (L3 items need
  `sourceUrl` + `verifiedAt`; unconfirmed dates are `status: "tentative"`).
  확인되지 않은 축제 날짜를 확정처럼 쓰지 않는다 (`sourceUrl` + `verifiedAt` 필수).
- Public-data values are kept as-is; our own scores are separate fields.
  공공데이터 값은 원본 그대로 두고, 자체 점수는 별도 필드로 표기한다.
