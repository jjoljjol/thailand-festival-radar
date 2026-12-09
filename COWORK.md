# COWORK.md — <프로젝트> 작업 규약 (허브 포인터)

> **이 파일은 규약이 아닙니다. 허브를 가리키는 포인터다.**
> 규칙 원본은 허브 `jjoljjol/jjoljjol-agent-cowork`의 [`ORCHESTRATION.md`](https://github.com/jjoljjol/jjoljjol-agent-cowork/blob/main/ORCHESTRATION.md) 하나뿐이다. 이 레포에 규칙을 복사하지 않는다.

| 항목 | 값 |
|---|---|
| 규약 원본 | https://github.com/jjoljjol/jjoljjol-agent-cowork/blob/main/ORCHESTRATION.md |
| 태스크 보드 | https://github.com/jjoljjol/jjoljjol-agent-cowork/issues (Issue #1 = 전체 목차) |
| 이 레포 | `jjoljjol/thailand-festival-radar` (public) · 기본 브랜치 `main` |
| 이 레포 태스크 | `jjoljjol/jjoljjol-agent-cowork#12` |

## 이 레포에서 일하는 방법 (요약)

1. **이슈는 허브에서만 만든다.** 이 레포에는 이슈 보드를 만들지 않는다.
2. **브랜치**: Muse.ai는 `muse/<task-slug>`, Freebuff Code는 `freebuff/<task-slug>`, Buffy는 `buffy/<task-slug>`. `main` 직접 push 금지.
3. **PR**: `.github/PULL_REQUEST_TEMPLATE.md` 규격 + HANDOFF 규격(templates/HANDOFF.md). 작성자는 머지하지 않는다.
4. **비밀**: `.jks`·`key.properties`·`google-services.json`·`.env`는 커밋 금지, 이름만 금지. 금지 목록은 ORCHESTRATION §8.
5. **상태는 허브 이슈의 마지막 상태 코멘트**가 진실이다. 이 레포의 옛 보드는 일기 전용이다.
