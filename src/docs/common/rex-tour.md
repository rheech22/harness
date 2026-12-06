---
title: "Rex에서 Neovim 코드 투어 진행하기"
domain: [common]
kind: guide
status: current
related:
  - prose-style.md
  - rex-diff.md
  - code-review.md
---

# Rex에서 Neovim 코드 투어 진행하기

## 언제 쓰는가

현재 세션이 Rex pane 안에서 실행 중(`REX_BLOCK`이 설정됨)이고, 사용자가 코드 실행 흐름이나 변경 내역을 **Neovim 안에서 단계별로 따라가며 설명**받고 싶을 때 씁니다. 예를 들어 "이 코드 흐름을 nvim에서 단계별로 설명해 줘", "실행 순서대로 nvim으로 짚어줘", "이 diff를 nvim 투어로 같이 보자" 같은 요청과, 이미 열린 Neovim 투어 창에서 사용자가 보낸 `[rex-tour ...]` 질문·`[rex-tour done ...]` 확인 완료 메시지에 응답할 때입니다.

- 단순 diff 열람이나 인라인 diff 코멘트는 `rex-diff`(`hunk`), 채팅·HTML 아티클 설명은 `explain`, 결함 검토는 `code-review`가 맡습니다.
- `REX_BLOCK`이 없거나 `nvim`이 설치되어 있지 않으면 투어 pane을 열지 않고 이유를 알린 뒤 채팅으로 답합니다.

## 동작 구조 (하이브리드)

1. 에이전트가 먼저 코드를 읽고 **실행 흐름 순서대로** 스텝 배열 JSON을 만들어 `scripts/tour.mjs start --stdin`으로 넘깁니다.
2. 스크립트가 Best Fit 새 Rex split(`right` 또는 `below`)에 `nvim --listen <sock>`을 띄우고 `rex-tour.lua` 플러그인을 로드해, 1번 스텝의 파일·줄 범위 하이라이트(`▎` 사인 + 배경 강조), 인라인 설명 카드(`virt_lines`), 상단 `winbar`를 표시합니다.
3. 사용자는 `nvim` 안에서 지연 없이 스텝을 넘기며 LSP(`gd`)·스크롤·검색으로 코드를 직접 확인하고, 궁금한 지점에서 키 하나로 에이전트 pane에 질문이나 확인 완료 신호를 보냅니다.
4. 에이전트는 채팅으로 답하면서 필요하면 `tour.mjs jump`(한 곳 잠시 짚어주기)나 `tour.mjs insert --stdin`(현재 스텝 뒤에 하위 분기 스텝 끼워 넣기)으로 같은 `nvim` 창을 실시간 이동시킵니다.

## 투어 설계 원칙

- **실행 흐름 순서**: 파일 이름순이 아니라 진입점 -> 핵심 분기 -> 부수효과/종료 순서로 배치합니다.
- **실측 줄 번호**: `start_line`과 `end_line`은 반드시 파일을 직접 읽고 확인한 실제 줄 번호로 적습니다. 추측하지 않습니다.
- **짧고 핵심적인 노트**: 각 스텝의 `note`는 1~3문장으로 의도·데이터 변환·분기 이유에 집중합니다. 한 스텝의 줄 범위는 화면에 들어오는 1~25줄 안팎이 읽기 좋습니다.
- **노트 문체([산문 문체 기준](prose-style.md))**: 독자에게 직접 안내하는 `합니다체`로 통일합니다. 구현 세부보다 목적이나 막으려는 문제를 앞에 두고, 한 문장에 주장을 하나만 담아 좁은 카드 폭에서도 바로 읽히게 씁니다. `이것`·`이 과정` 같은 모호한 지시어와 번역투(이중 피동, `~에 의해`, 문두 `또한`/`따라서`)는 피합니다.
- **보통 3~7스텝**: 너무 길어지면 핵심 경로만 먼저 투어로 띄우고, 깊은 분기는 사용자가 질문하거나 `<leader>xd`를 누를 때 `insert`로 확장합니다.

## 명령어 (`scripts/tour.mjs`)

### 1. 투어 시작 (또는 열린 투어 창 재로드)

```bash
node <skill-dir>/scripts/tour.mjs start --cwd /abs/path/to/repo --stdin <<'EOF'
{
  "title": "로그인 토큰 갱신 흐름",
  "steps": [
    {
      "file": "src/auth/middleware.ts",
      "start_line": 18,
      "end_line": 31,
      "title": "요청 진입과 만료 임박 판별",
      "note": "요청을 막지 않고 토큰을 갱신하기 위해 만료 5분 전 시점을 먼저 검사합니다. 임박 상태면 선제 갱신 분기로 넘깁니다."
    },
    {
      "file": "src/auth/refresh.ts",
      "start_line": 42,
      "end_line": 58,
      "title": "동시 갱신 중복 방지(singleflight)",
      "note": "같은 세션에서 병렬 요청이 몰려도 refresh API 중복 호출을 막습니다. 첫 요청의 갱신 Promise를 공유해 한 번만 실행합니다."
    }
  ]
}
EOF
```

- 같은 에이전트 pane에 이미 살아 있는 투어 `nvim` 창이 있으면 새 split을 만들지 않고 그 창의 내용을 교체합니다(새 창이 필요하면 `--new`).
- `--dry-run`으로 파일 존재·줄 번호 검증과 JSON 계획만 먼저 확인할 수 있습니다.

### 2. 질문 응답 중 화면 이동·분기 삽입

- **특정 위치 잠시 짚어주기 (`jump`)**: 현재 투어 목록을 건드리지 않고 지정한 파일·줄을 하이라이트합니다. 사용자가 `]t`/`[t`를 누르면 원래 투어 스텝으로 돌아옵니다.
  ```bash
  node <skill-dir>/scripts/tour.mjs jump --path src/auth/errors.ts --line 12 --end-line 20 --title "401 재시도 한도" --note "무한 재시도 루프를 막기 위해 401 재시도는 최대 1회로 제한합니다. 재시도도 실패하면 로그아웃으로 넘깁니다."
  ```
- **하위 분기 스텝 끼워 넣기 (`insert`)**: 현재 스텝 바로 뒤에 새 스텝들을 추가하고 첫 추가 스텝으로 이동합니다.
  ```bash
  node <skill-dir>/scripts/tour.mjs insert --stdin <<'EOF'
  {
    "steps": [
      {
        "file": "src/auth/store.ts",
        "start_line": 55,
        "end_line": 70,
        "title": "세션 저장소 원자적 갱신",
        "note": "대기 중인 요청이 이전 토큰을 읽지 않도록 새 토큰 쌍을 저장한 뒤에만 Promise를 풉니다."
      }
    ]
  }
  EOF
  ```
- **기타**: `goto <번호>`, `status`(사용자가 현재 보고 있는 스텝·파일·커서 줄 조회), `stop [--close]`.

## Neovim에서 오는 신호 처리

사용자가 `nvim` 안에서 키맵을 누르면 에이전트 대화창으로 아래 형식의 메시지가 도착합니다.

| 들어오는 메시지 | 에이전트 대응 |
| --- | --- |
| `[rex-tour step N/M (제목) \| file:L1-L2] <질문>` | 해당 `file:L1-L2`를 읽고 채팅으로 간결하게 답합니다. 다른 파일·함수를 짚어 설명할 필요가 있으면 `tour.mjs jump`나 `insert`로 `nvim` 화면도 함께 옮깁니다 |
| `[rex-tour done N/M \| file:L1-L2 ...] ...` | `N < M`이고 더 깊게 볼 분기가 없으면 `goto <N+1>`로 다음 스텝을 띄우고 짧게 설명합니다. 아직 다루지 않은 이어지는 실행 흐름이 있으면 `insert` 또는 새 `start`로 확장하고, 흐름이 끝났으면 요약한 뒤 `stop --close`로 닫을지 묻습니다 |

## 사용자 키맵 (투어 창 전용)

| 키 | 동작 |
| --- | --- |
| `]t` / `[t` | 다음 / 이전 스텝으로 즉시 이동 (다른 파일로 `gd` 이동했다가도 복귀) |
| `<leader>xa` | (노말·비주얼) 커서 줄 또는 선택 범위를 묶어 에이전트에게 질문 전송 |
| `<leader>xd` | 현재 스텝 확인 완료 / 다음 흐름 이어보기 신호를 에이전트에 전송 |
| `<leader>xl` | 스텝 목차 선택기(`vim.ui.select`)로 원하는 스텝 바로 이동 |
| `<leader>xn` | 인라인 설명 카드(`virt_lines`) 표시 토글 |
| `<leader>xq` | 투어 종료(하이라이트·winbar·키맵 해제) |

## 검증

`tour.mjs`는 JSON 한 덩어리를 출력합니다. `start`가 `{ "ok": true, "block_id": "...", "socket_ready": true, "step_count": N }`를 반환했는지 확인한 뒤, 사용자에게 총 몇 단계 투어를 띄웠는지와 핵심 조작 키(`]t`/`[t`, `<leader>xa`, `<leader>xd`)를 짧게 안내합니다.

## 관련 문서

- [산문 문체 기준](prose-style.md)
- [Rex에서 Hunk로 diff 보기](rex-diff.md)
- [코드 리뷰](code-review.md)
