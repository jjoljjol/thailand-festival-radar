# PR — <한 줄 요약>

<!--
허브 규약: https://github.com/jjoljjol/jjoljjol-agent-cowork/blob/main/ORCHESTRATION.md
브랜치: Muse.ai `muse/<task-slug>` · Freebuff Code / Claude Code / Codex `freebuff/<task-slug>` · Buffy `buffy/<task-slug>`
`main` 직접 push 금지, 자가 머지 금지.
-->

## 연결

| 항목 | 값 |
|---|---|
| 태스크 이슈 | `jjoljjol/jjoljjol-agent-cowork#12` |
| 브랜치 | `<muse/... / freebuff/... / buffy/...>` |
| 기준 SHA (`main`) | `<sha>` |
| 작성자 | <Muse.ai / Freebuff / Buffy> |

## 무엇을 바꿨나

- <변경 1 — 파일/모듈>
- <변경 2>

## 어떻게 검증했나

| 이슈의 완료 기준 | 이 PR에서 | 증거 |
|---|---|---|
| <기준 1> | <충족> | `<테스트 이름 / 명령>` |
| <기준 2> | <미검증> | <이유 + 누가 확인할지> |

## 검증 (직접 도는 것)

```bash
python -m pytest -q
python scripts/fetch.py --dry-run
python scripts/derive.py --sample
```

- CI run: <URL>
- 라이브 확인: <URL / HTTP 상태>

## 인계서

- [ ] `HANDOFF` 규격(templates/HANDOFF.md)을 PR 본문 또는 브랜치에 첨부
- [ ] "검증하지 못한 항목 + 이유"를 비우지 않았다

## 보안 셀프 체크

- [ ] `gitleaks` 통과 (CI green)
- [ ] 키·토큰·`key.properties`·`.jks`·`google-services.json`이 diff에 없다
- [ ] 로그·스크린샷에 비밀값이 찍히지 않았다
- [ ] 모든 비밀 파일 **이름만** 언급: <없음 / ...>

## 리뷰어 체크 (리뷰어가 채운다)

- [ ] CI green (run URL 확인)
- [ ] diff가 이슈의 파일 소유 범위 안에 있다
- [ ] 완료 기준과 동작이 1:1 대응한다
- [ ] 미검증 항목이 숨겨지지 않았다
- [ ] *작성자가 아닌 리뷰어* — 머지는 리뷰어가 한다

## 되돌리기

```bash
git revert <sha>
```
