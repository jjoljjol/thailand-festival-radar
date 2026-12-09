# 태국 축제레이더 (BKK · CNX Festival Radar)

방콕·치앙마이 주말 축제를 날씨·미세먼지로 골라 주는 정적 PWA. (TAT 공공데이터 + Open-Meteo)

- 목표 라이브 URL: <https://jjoljjol.github.io/thailand-festival-radar/>
- 대상 도시: 방콕 (13.7563, 100.5018) · 치앙마이 (18.7883, 98.9853)
- 시간대: `Asia/Bangkok` (UTC+7)
- 운영 형태: GitHub Actions가 매일 스냅샷을 만들어 GitHub Pages에 정적 배포 (서버 없음)

## 계획

태스크 이슈: <https://github.com/jjoljjol/jjoljjol-agent-cowork/issues/12>

| Phase | 담당 | 내용 |
|---|---|---|
| 1 | Buffy | 레포·Pages·CI 세팅 (이 파일들이 그 결과) |
| 2 | Muse.ai | `scripts/fetch.py`·`scripts/derive.py` + `site/` PWA, `muse/mvp` PR |
| 3 | 파티글 | 리뷰·머지·라이브 검증·런칭 |

## 예정 구조

```
scripts/fetch.py      # L1 TAT 오픈데이터, L2 TAT explore API, L3 큐레이션, L4 TAT 뉴스, 공휴일
scripts/derive.py     # PM2.5 일집계, 주말 날씨, 병합·중복제거, 점수 산출
site/                 # 정적 PWA (KO/EN, manifest, 서비스워커)
data/sample/          # 샘플 폴백 데이터
.github/workflows/    # snapshot.yml (배포), gitleaks.yml (비밀값 스캔)
```

## 규칙

- 비밀값을 만들지도, 커밋하지도 않는다. 이 앱의 소스는 키가 필요 없다.
- 확인되지 않은 축제 날짜를 확정처럼 쓰지 않는다 (`sourceUrl` + `verifiedAt` 필수).
- 공공데이터 값은 원본 그대로 두고, 자체 점수는 별도 필드로 표기한다.
