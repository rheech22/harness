---
title: "다른 프로바이더 에이전트에 작업 맡기기"
domain: [common]
kind: guide
status: current
related:
  - worktrees.md
  - code-review.md
---

# 다른 프로바이더 에이전트에 작업 맡기기

## 언제 쓰는가

같은 모델은 같은 맹점을 공유합니다. 독립된 시각이 필요한 작업은 다른 프로바이더의 모델에게 맡깁니다. 위임받은 에이전트는 Rex pane에서 대화형 세션으로 실행되므로, 사람이 진행을 지켜보고 끝난 뒤에도 그 세션에서 대화를 이어 갈 수 있습니다. 이 가이드는 현재 세션이 Rex pane 안에서 실행되는 경우(`REX_BLOCK`이 설정됨)에만 적용합니다.

사용자가 따로 요청하지 않아도 아래 조건 중 하나가 맞으면 위임합니다.

- **커밋 전 교차 리뷰**: 여러 파일에 걸친 변경, 보안·데이터 손실과 닿는 변경, 되돌리기 어려운 변경을 커밋하기 전입니다.
- **설계·원인에 대한 두 번째 의견**: 선택지가 둘 이상이고 결정이 되돌리기 어렵거나, 원인 가설을 확신하지 못할 때입니다.
- **독립 조사 병렬화**: 서로 의존하지 않는 조사 질문이 둘 이상일 때 하나를 맡기고 나머지를 직접 진행합니다.
- **반복 실패 뒤 새 시도**: 같은 문제에 두세 번 실패했을 때 다른 모델에게 처음부터 맡깁니다.

다음 경우에는 위임하지 않습니다.

- 현재 런타임의 기본 서브에이전트로 같은 결과를 낼 수 있는 작업입니다. 같은 프로바이더의 병렬 작업은 기본 서브에이전트를 씁니다.
- 한두 번의 도구 호출로 끝나는 확인입니다.
- 사용자와 주고받으며 결정해야 하는 작업입니다.

## 절차

### 대상 고르기

현재 런타임과 다른 프로바이더의 에이전트 CLI를 고릅니다. 대상 CLI는 다음을 갖춰야 합니다.

- 대화형 세션을 시작하면서 첫 프롬프트를 인자로 받습니다.
- 권한 확인을 끄고 실행할 수 있습니다.
- 위험 모드 경고 같은 시작 확인을 그 세션에만 적용되는 설정으로 건너뛸 수 있습니다.

폴더 신뢰는 사람이 내리는 결정이므로 스크립트가 저장하지 않습니다. 세션 한정 설정으로 건너뛸 수 있는 CLI만 건너뜁니다. 저장된 신뢰만 인정하는 CLI도 현재 세션이 이미 연 저장소와 그 저장소의 linked worktree에서는 대개 확인 없이 시작합니다. 처음 보는 폴더에서 신뢰 확인에 걸리면 `wait`가 알립니다.

번들의 `scripts/delegate.mjs`는 이 조건을 채우는 실행 명령을 대상별로 가지고 있습니다. 실시예는 다음과 같습니다. 대상 CLI가 설치되어 있지 않으면 위임하지 않고 사용자에게 알립니다.

| `--to` | 실행 명령의 요지 |
| --- | --- |
| `codex` | `codex --dangerously-bypass-approvals-and-sandbox "<첫 프롬프트>"` |
| `claude` | `claude --dangerously-skip-permissions --settings '{"skipDangerousModePermissionPrompt":true}' "<첫 프롬프트>"` |
| `agy` | `agy --dangerously-skip-permissions --settings '{"trustedWorkspaces":["<cwd>"]}' -i "<첫 프롬프트>"` |

실측(2026-12-04, codex-cli 0.174.0, Claude Code 2.1.336): codex와 claude는 신뢰한 저장소의 형제 위치에 만든 linked worktree에서 신뢰 확인 없이 시작했습니다. 세션 한정 설정으로 신뢰를 건너뛰는 방법은 agy의 `trustedWorkspaces`만 확인했습니다.

예를 들어 Claude Code 세션은 `codex`나 `agy`에, Codex 세션은 `claude`나 `agy`에 맡깁니다.

### 지시문 쓰기

위임받은 에이전트는 이 대화를 보지 못합니다. 지시문 하나로 일을 끝낼 수 있게 씁니다.

- 목표와 완료 조건을 첫 문단에 씁니다.
- 대상 저장소와 파일 경로를 절대 경로로 적습니다.
- 이미 확인한 사실과 배제한 가설을 적습니다. 결론을 미리 주지 않습니다. 리뷰와 두 번째 의견은 독립적일 때만 가치가 있습니다.
- 돌려받을 형식을 정합니다. 예를 들어 리뷰는 "파일:줄, 문제, 근거, 심각도" 목록으로 받습니다.
- 비밀값, 토큰, `.env` 내용을 넣지 않습니다.

### 역할 정하기

위임받은 에이전트는 사용자에게 승인을 구하지 않아야 도중에 멈추지 않습니다. 그래서 모든 역할을 권한 확인 없이 실행하고, 역할은 수정 범위만 정합니다.

| 역할 | 수정 범위 | 용도 |
| --- | --- | --- |
| `review`, `research`, `design` | 실행 폴더 밖은 수정하지 않도록 지시 | 읽고 판단만 돌려받습니다 |
| `implementation`, `test` | 제한 없음 | 파일을 고치고 명령을 돌리게 합니다 |

읽기 역할의 수정 제한은 지시이지 샌드박스가 아닙니다. 쓰기 역할은 현재 세션이 편집 중인 checkout에서 돌리지 않습니다. [Worktree 운영](worktrees.md)에 따라 linked worktree를 만들고 `--cwd`로 넘깁니다. 같은 파일을 두 에이전트가 동시에 고치면 서로의 변경을 덮습니다.

### 시작하고 기다리기

`start`가 실행 폴더를 만들고 지시문을 `brief.md`로 저장한 뒤, 부모 pane 옆에 위임 pane을 엽니다. 같은 탭에 위임 pane이 이미 있으면 마지막 위임 pane 옆에 엽니다. 방향은 기준 pane의 긴 쪽으로, 가로가 길면 오른쪽, 세로가 길면 아래입니다. 위임받은 에이전트에게는 "`brief.md`를 읽고 수행한 뒤 보고를 `answer.md`에 쓰고 마지막에 `done`을 만들라"는 첫 프롬프트만 넘깁니다.

```bash
node <skill-dir>/scripts/delegate.mjs start --to codex --role review --cwd /abs/repo <<'EOF'
<지시문>
EOF
# {"run":"/tmp/delegate-abc123","block":"block:…","answer":"/tmp/delegate-abc123/answer.md"}
```

| `start` 옵션 | 뜻 |
| --- | --- |
| `--to <cli>` | 대상 CLI. 필수입니다 |
| `--role <역할>` | 위 표의 역할. 기본값은 `review`입니다 |
| `--cwd <dir>` | 위임받은 에이전트의 작업 디렉터리. 기본값은 현재 디렉터리입니다 |
| `--model <id>` | 대상 CLI의 모델. 생략하면 그 CLI의 기본 모델입니다 |
| `--dry-run` | pane을 열지 않고 실행 명령만 출력합니다 |

이어서 `wait`를 런타임의 백그라운드 실행으로 걸고 다른 일을 계속합니다. Claude Code에서는 Bash 도구의 `run_in_background`를 쓰며, `wait`가 끝나면 완료 알림으로 결과를 받습니다. 결과를 기다리며 주기적으로 확인하지 않습니다.

```bash
node <skill-dir>/scripts/delegate.mjs wait /tmp/delegate-abc123 --timeout 30m
```

`wait`는 `done`이 생기면 `answer.md`를 출력하고 위임 pane을 settled 세션으로 옮긴 뒤 종료합니다. 이동에는 Rex 설정의 `settle_pane` 액션이 필요하며, 없으면 pane을 그대로 둡니다. settled로 옮긴 세션은 살아 있어 나중에 열어 대화를 이어 갈 수 있습니다.

| `wait` 종료 코드 | 뜻 | 다음 행동 |
| --- | --- | --- |
| 0 | 완료 | 결과를 검증합니다 |
| 1 | 시간 초과 또는 pane 종료 | 출력된 화면 끝부분으로 상황을 판단하고 사용자에게 알립니다 |
| 3 | 폴더 신뢰 확인에서 멈춤 | 사용자에게 pane에서 답하도록 요청한 뒤 `wait`를 다시 겁니다 |

### 결과 다루기

위임받은 에이전트의 결과는 검증 전의 주장입니다.

- 리뷰 지적은 해당 코드를 직접 읽고 확인한 뒤 반영합니다. 확인되지 않은 지적은 버리고 사용자에게 그 사실을 알립니다.
- 작은 수정은 직접 합니다. 고친 결과를 다시 리뷰받을 때는 새로 위임합니다.
- 쓰기 역할의 결과는 worktree의 diff로 확인하고, 반영 여부는 현재 세션이 정합니다.
- 사용자에게는 어느 대상에 무엇을 맡겼는지와 반영한 것, 버린 것을 짧게 보고합니다.

## 검증

`--dry-run`으로 대상별 실행 명령을 확인합니다. 첫 프롬프트에 `brief.md`, `answer.md`, `done` 경로가 들어가는지, 읽기 역할에만 수정 제한 문장이 붙는지 봅니다.

```bash
node <skill-dir>/scripts/delegate.mjs start --to codex --role review --dry-run <<<'ping'
node <skill-dir>/scripts/delegate.mjs start --to agy --role implementation --dry-run <<<'ping'
```

## 관련 문서

- [Worktree 운영](worktrees.md)
- [코드 리뷰](code-review.md)
