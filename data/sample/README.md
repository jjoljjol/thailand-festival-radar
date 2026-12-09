# Sample data (샘플 데이터)

These files are EXAMPLE values, not real data. They let `fetch.py --sample`
and `derive.py --sample` run with no key and no network. The live site shows
a "샘플 데이터" banner whenever `isSample` is true.

- `fetched.json` — one full `fetch.py` output in sample mode (layers + weather
  + air quality + holidays + news). Weather values are the real Open-Meteo
  values measured 2026-12-09; festival entries are illustrative.
- `festivals.json`, `weather.json`, `aq.json`, `news.json` — the per-layer
  pieces `fetched.json` is built from.
