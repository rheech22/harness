---
title: "Rex에서 Hunk로 diff 보기"
domain: [common]
kind: guide
status: current
related:
  - code-review.md
  - git-commit.md
  - worktrees.md
---

# Rex에서 Hunk로 diff 보기

## 언제 쓰는가

현재 세션이 Rex pane 안에서 실행 중(`REX_BLOCK`이 설정됨)이고, 사용자가 변경 내역이나 커밋 diff를 눈으로 보고 싶어 할 때 씁니다. 예를 들어 "방금 바뀐 거 보여줘", "방금 턴에 수정한 코드만 보여줘", "이번 커밋 보여줘", "이 브랜치 변경 다 보여줘", "문서랑 json 빼고 코드만 diff 띄워 줘", "hunk로 보여줘" 같은 요청입니다.

- 코드 리뷰(결함·설계 검토)는 `code-review`, 문서·표·HTML 리포트 미리보기는 `rex-show`가 맡습니다.
- 대상 pane을 확인할 수 없거나 `hunk`가 설치되어 있지 않으면 이유를 알리고 채팅에서 diff를 제공합니다.
- TUI인 `hunk diff`/`hunk show`를 에이전트 셸에서 직접 실행하지 않습니다. 에이전트 셸에는 TTY가 없으므로 반드시 번들 스크립트 `scripts/open-hunk.mjs`를 통해 새 Rex split pane에서 실행합니다.

## 자연어 요청 매핑

사용자의 자연어 요청을 **범위(무엇을)**와 **필터(어디까지)** 두 축으로 나눠 `open-hunk.mjs` 옵션으로 번역합니다.

### 1. 범위 축

| 사용자 표현 | 옵션 | 동작 |
| --- | --- | --- |
| "방금 바뀐 거", "지금 수정된 거" | `--fallback-head` | 워킹 트리 변경(`hunk diff`). 워킹 트리가 비어 있으면 직전 커밋(`hunk show HEAD`)으로 폴백 |
| "방금 턴에 바뀐 거", "방금 네가 고친 거" | `-- <이번 턴에 수정한 파일들...>` | 이번 대화 턴에서 에이전트가 생성·수정한 파일 경로만 전달. 방금 커밋까지 마쳤다면 `--commit HEAD -- <파일들...>` 또는 `--range <이전SHA> <이후SHA> -- <파일들...>` |
| "방금 커밋", "이번 커밋", "특정 커밋 `<sha>`" | `--commit HEAD` / `--commit <ref>` | 단일 커밋(`hunk show <ref>`) |
| "최근 N개 커밋", "`A`부터 `B`까지" | `--range HEAD~N HEAD` / `--range <from> <to>` | 커밋 범위 비교(`hunk diff <from> <to>`) |
| "이 브랜치 전체 diff", "브랜치에서 바뀐 거 다" | `--branch` (또는 `--branch <base>`) | 기본 브랜치와의 merge-base 대비 브랜치 전체(미커밋 포함). 커밋된 것만 원하면 `--committed-only` 추가 |
| "스테이지된 거", "staged diff" | `--staged` | 인덱스 변경만(`hunk diff --staged`) |
| "PR #123 보여줘" | `--pr 123` | GitHub PR(`hunk gh pr 123`) |

다른 worktree나 저장소를 다루는 중이라면 `--cwd <절대경로>`를 명시합니다.

### 대상 pane 지정

`--block <pane-id>`를 넘기면 해당 pane을 기준으로 분할합니다. 옵션을 생략하면 `REX_BLOCK`을 사용합니다. 여러 pane이 공유하는 백그라운드 에이전트에서는 환경값이 다른 pane을 가리킬 수 있습니다. `rex block ls -s <session> --json`으로 후보를 찾고 `rex capture -b <pane-id> --trim`에서 현재 대화가 보이는 pane을 확인한 뒤 전체 ID를 넘깁니다.

```bash
node <skill-dir>/scripts/open-hunk.mjs --block <pane-id> --cwd <repo> -- <path>
```

### 2. 필터 축

| 사용자 표현 | 옵션 | 동작 |
| --- | --- | --- |
| "코드만", "비즈니스 로직만", "로직만" | `--code-only` | 문서(`*.md`, `*.mdx`, `*.txt`, `docs/**`), 설정·데이터·락파일(`*.json`, `*.yaml`, `*.yml`, `*.toml`, `*.lock` 등), 테스트·스토리·스냅샷(`*.test.*`, `*.spec.*`, `*.stories.*`, `*.snap`, `test/**`, `tests/**`, `__tests__/**`, `e2e/**`, `fixtures/**`, `mocks/**`), 생성물(`dist/**`, `generated/**`)을 모두 제외 |
| "문서·설정 빼고 테스트는 포함" | `--code-only --include-tests` | `--code-only`에서 테스트·스토리 파일만 다시 포함 |
| "문서만 빼고", "json만 빼고", "`foo` 폴더 빼고" | `--exclude '<glob>'` (반복 가능) | 지정한 패턴만 제외(예: `--exclude '*.md' --exclude '*.json'`) |
| "특정 폴더/파일만" | `-- <경로...>` | 지정한 경로로 범위를 좁힘. `--code-only`나 `--exclude`와 함께 쓰면 해당 경로 안에서도 제외 필터가 그대로 적용됨 |

조합 예시:

```bash
# 방금 턴에 바뀐 것 중 비즈니스 로직(코드)만
node <skill-dir>/scripts/open-hunk.mjs --code-only -- src/foo.ts src/foo.test.ts docs/guide.md

# 이번 커밋에서 코드만
node <skill-dir>/scripts/open-hunk.mjs --commit HEAD --code-only

# 이 브랜치 전체 변경에서 문서와 json만 제외
node <skill-dir>/scripts/open-hunk.mjs --branch --exclude '*.md' --exclude '*.json'

# 다른 worktree의 워킹 트리 변경 (비어 있으면 HEAD)
node <skill-dir>/scripts/open-hunk.mjs --cwd /abs/path/to/worktree --fallback-head
```

### 3. 설명 코멘트 축

사용자가 "설명도 같이 달아서 보여줘", "곳곳에 코멘트 붙여줘", "핵심 변경마다 이유를 적어 줘"처럼 설명을 함께 요청하면 Hunk의 인라인 코멘트(`hunk session comment apply`)를 붙입니다.

- **새 pane을 열면서 바로 달기**: 먼저 대상 diff의 실제 파일 경로와 줄 번호(또는 1-based hunk 번호)를 확인한 뒤, `{ "comments": [...] }` JSON을 `--notes-stdin`으로 넘깁니다. 스크립트가 `--agent-notes`로 Hunk를 띄우고 새 세션이 등록되면 자동으로 배치 코멘트를 적용(`--focus`)합니다.
- **이미 열려 있는 Hunk pane에 달기**: `hunk session list --json`으로 대상 세션 ID를 찾고, `hunk session review <session-id> --json`으로 파일·hunk 구조를 확인한 뒤 `hunk session comment apply <session-id> --stdin --focus --json`으로 붙입니다.

JSON 형식:

```bash
node <skill-dir>/scripts/open-hunk.mjs --commit HEAD --code-only --notes-stdin <<'EOF'
{
  "comments": [
    {
      "filePath": "src/auth/token.ts",
      "newLine": 42,
      "summary": "만료 5분 전 선제 갱신 분기 추가",
      "rationale": "동시 요청이 만료 직전에 몰려 401이 연쇄 발생하는 문제를 막는다."
    },
    {
      "filePath": "src/auth/session.ts",
      "hunk": 1,
      "summary": "세션 캐시 무효화 시점을 응답 커밋 뒤로 이동"
    }
  ]
}
EOF
```

코멘트 작성 원칙:
- 각 항목은 `filePath`와 `summary`를 필수로 두고, 위치 지정자는 `newLine`, `oldLine`, `hunk`(1-based) 중 정확히 하나만 씁니다. `rationale`은 왜 그렇게 바꿨는지 맥락이 필요할 때만 짧게 붙입니다.
- 자명한 변경마다 기계적으로 달지 않고, **의도·분기 이유·구조 변경·주의할 경계 조건**처럼 diff만 봐서는 바로 드러나지 않는 지점에 집중합니다.
- `newLine`/`oldLine`은 반드시 실제 diff에 포함된 줄 번호로 맞춥니다. 줄 번호가 애매하면 `hunk`(1-based)을 쓰거나 `hunk session review <id> --json`으로 먼저 확인합니다.

## 동작 규칙

- **항상 새 Best Fit split**: 스크립트가 선택한 pane의 픽셀 크기(`columns * cell_width_px` vs `rows * cell_height_px`)를 읽어 긴 쪽(`right` 또는 `below`)으로 새 pane을 분할해 `hunk`를 엽니다.
- **빈 diff 사전 차단**: 필터링 뒤 매칭되는 파일이 0개면 빈 `hunk` 화면을 열지 않고 `{ "ok": false, "empty": true }`를 반환합니다. 이때 사용자에게 제외 조건 때문에 남는 파일이 없음을 알리고, 필터를 빼고 전체를 열지 묻습니다.
- **열린 뒤 후속 조작**: 사용자가 열린 `hunk` 화면에서 "핵심 부분 짚어줘", "저 파일 120번 줄로 이동해 줘"처럼 이어서 요청하면 `hunk session list --json`으로 방금 연 세션을 찾아 `hunk session navigate`, `hunk session comment add`, `hunk session highlight add`로 안내할 수 있습니다.

## 검증

스크립트는 JSON 한 덩어리를 출력합니다.

- 성공: `{ "ok": true, "block_id": "...", "session_id": "...", "split": "right|below", "files_matched": [...], "comments_applied": 0, "command": [...] }`
- 빈 diff: `{ "ok": false, "empty": true, "reason": "..." }`

사용자 응답에는 어떤 범위와 필터로 몇 개 파일을 띄웠는지, 코멘트를 붙였다면 몇 개 지점에 달았는지 한두 문장으로 짧게 알립니다.

## 관련 문서

- [코드 리뷰](code-review.md)
- [Worktree 운영](worktrees.md)
