---
title: "대화를 새 Rex pane으로 fork하기"
domain: [common]
kind: guide
status: current
related:
  - delegation.md
  - worktrees.md
---

# 대화를 새 Rex pane으로 fork하기

## 언제 쓰는가

사용자가 지금 대화에서 갈라져 나온 세션을 원할 때 씁니다. 다른 접근을 따로 시도하거나, 곁가지 질문을 원래 대화를 흐리지 않고 이어 가거나, 작업을 다른 에이전트 CLI에 넘겨 계속하는 경우입니다. 새 세션은 원래 세션 옆에 Rex pane으로 열리고, 원래 세션은 그대로 남습니다. 이 가이드는 현재 세션이 Rex pane 안에서 실행되는 경우(`REX_BLOCK`이 설정됨)에만 적용합니다.

결과를 돌려받아야 하는 일은 fork가 아니라 [위임](delegation.md)입니다. fork한 세션은 원래 세션에 보고하지 않습니다.

## 절차

### 방식 고르기

번들의 `scripts/fork.mjs`가 대상 CLI와 현재 CLI를 보고 방식을 정합니다.

| 경우 | 방식 | 새 세션이 받는 것 |
| --- | --- | --- |
| 같은 CLI로 fork하고, 그 CLI에 네이티브 fork가 있음 | 네이티브 fork | 지금까지의 대화 기록 전체 |
| 다른 CLI로 넘기거나, 네이티브 fork가 없음 | 핸드오프 | 현재 세션이 쓴 핸드오프 문서 |

네이티브 fork는 CLI가 셸에 넘겨주는 현재 세션 ID로 대화를 복제합니다. 실시예는 다음과 같습니다.

| CLI | 현재 세션 ID | 네이티브 fork |
| --- | --- | --- |
| Claude Code | `CLAUDE_CODE_SESSION_ID` | `claude --resume <ID> --fork-session` |
| Codex | `CODEX_THREAD_ID` | `codex fork <ID>` |
| Antigravity(`agy`) | 없음 | 없음. 같은 `agy`로 핸드오프합니다 |

한 셸에 두 CLI의 세션 ID가 함께 보이면(한 CLI 안에서 다른 CLI를 띄운 경우) 스크립트는 추측하지 않고 `--from`을 요구합니다.

### 핸드오프 문서 쓰기

핸드오프를 받는 세션은 이 대화를 보지 못합니다. 문서 하나로 일을 이어 갈 수 있게 다음을 씁니다.

- 목표와 완료 조건
- 내린 결정과 그 이유, 버린 선택지
- 현재 상태: 끝난 것, 진행 중인 것, 검증한 것과 검증하지 않은 것
- 바꾼 파일과 저장소 경로(절대 경로), 커밋하지 않은 변경
- 다음 단계
- 사용자에게 물어야 할 남은 질문

비밀값, 토큰, `.env` 내용은 넣지 않습니다.

### 열기

```bash
# 같은 CLI로 네이티브 fork. 첫 지시는 선택입니다.
node <skill-dir>/scripts/fork.mjs "다른 방식으로 다시 시도해 줘"

# 다른 CLI로 핸드오프. 문서는 stdin으로 넘깁니다.
node <skill-dir>/scripts/fork.mjs --to codex "다음 단계부터 이어서 해 줘" <<'EOF'
<핸드오프 문서>
EOF
```

| 옵션 | 뜻 |
| --- | --- |
| `--to <cli>` | 대상 CLI. 생략하면 현재 CLI입니다 |
| `--from <cli>` | 현재 CLI. 세션 ID가 둘 이상 보일 때만 필요합니다 |
| `--handoff` | 같은 CLI라도 네이티브 fork 대신 핸드오프 문서를 넘깁니다 |
| `--cwd <dir>` | 새 세션의 작업 디렉터리. 기본값은 현재 디렉터리입니다 |
| `--model <id>` | 대상 CLI의 모델 |
| `--no-focus` | 새 pane으로 포커스를 옮기지 않습니다. 기본은 옮깁니다 |
| `--dry-run` | pane을 열지 않고 방식과 실행 명령만 출력합니다 |

새 pane은 현재 pane의 긴 쪽을 나눠 엽니다. 가로가 길면 오른쪽, 세로가 길면 아래입니다. 새 세션은 권한 확인 없이 실행되며 [위임](delegation.md)과 같은 실행 명령을 씁니다. 네이티브 fork는 원래 세션과 같은 디렉터리에서 엽니다. Claude Code는 다른 디렉터리에서는 대화 기록을 찾지 못하고, Codex는 어느 디렉터리를 쓸지 묻는 화면에서 멈춥니다. `--cwd`를 바꾸지 않습니다.

여러 세션이 같은 checkout의 파일을 고치면 서로의 변경을 덮습니다. fork한 세션이 파일을 고칠 거라면 [Worktree 운영](worktrees.md)에 따라 linked worktree를 만들고 `--cwd`로 넘깁니다. 이 경우 Claude Code는 네이티브 fork 대신 `--handoff`를 씁니다.

사용자에게는 어느 CLI를 어떤 방식으로 열었는지와, 원래 세션은 그대로 남아 있다는 것을 알립니다.

## 검증

`--dry-run`으로 방식과 실행 명령을 확인합니다.

```bash
node <skill-dir>/scripts/fork.mjs --dry-run "ping"
node <skill-dir>/scripts/fork.mjs --to agy --dry-run <<<'handoff'
```

## 관련 문서

- [다른 프로바이더 에이전트에 작업 맡기기](delegation.md)
- [Worktree 운영](worktrees.md)
