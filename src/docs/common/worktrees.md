---
title: "Worktree 운영"
domain: [common]
kind: guide
status: current
related: []
---

# Worktree 운영

## 전제 도구

이 가이드는 프로젝트에 다음 세 가지가 있다고 전제합니다. 하네스는 아직 이 도구들을 배포하지 않으므로 프로젝트가 직접 갖춰야 합니다.

- `.githooks/post-checkout`: `git worktree add`가 checkout을 마친 뒤 carry 스크립트를 실행하는 hook. carry 실패가 checkout을 막지 않도록 오류를 무시합니다.
- `scripts/worktree/carry-untracked.mjs`: main worktree의 manifest를 읽어 machine-local 파일을 새 worktree로 전달하는 스크립트.
- `.worktree-carry`: 전달할 파일과 모드를 열거한 manifest. 저장소 루트에 둡니다.

셋 중 하나라도 없으면 [Machine-local 파일 전달](#machine-local-파일-전달) 절은 적용되지 않고, 배치·세션 위치·생성·정리 절의 정책만 적용됩니다.

## 목표

Worktree를 checkout 내부가 아닌 형제 디렉터리에 만들고, 필요한 machine-local 파일만 Git의 main worktree에서 안전하게 전달합니다. 여기서 main worktree는 `git init` 또는 `git clone`이 만든 worktree이며 branch 이름과 무관합니다. Linked worktree를 제거해도 원본 checkout과 로컬 인증 정보가 손실되지 않아야 합니다.

## 사전 조건

Repository hook을 repository마다 한 번 활성화합니다. 프로젝트의 setup 명령이 다음 설정을 수행합니다.

```bash
git config core.hooksPath .githooks
```

이 설정은 repository-local `core.hooksPath`를 `.githooks`로 둡니다. Repository config는 Git common directory에 있으며 같은 repository의 linked worktree가 공유합니다. 상대 경로인 `.githooks`는 hook을 실행하는 각 non-bare worktree root를 기준으로 해석됩니다.

## 배치

저장소 체크아웃 구조에 따라 두 가지 배치 중 하나를 택합니다.

1. **컨테이너 구조** (checkout 폴더 이름이 `main`이고 부모 폴더가 이 저장소 전용인 경우): 부모 아래에 `main`과 topic worktree를 나란히 둡니다.

```text
<repo>/
├─ main/
├─ auth-fix/
└─ landing-refresh/
```

2. **단일 체크아웃 구조** (부모 폴더에 여러 저장소가 함께 놓인 경우, 예: `~/Projects/<repo>`): 공용 부모 폴더에 topic 폴더가 섞이거나 다른 저장소와 `<topic-slug>`가 충돌하지 않도록 부모 아래 `_worktrees/<repo>/`에 모읍니다.

```text
<projects>/
├─ <repo>/
└─ _worktrees/
   └─ <repo>/
      ├─ auth-fix/
      └─ landing-refresh/
```

`.claude/worktrees/**` 같은 repository 내부 path에는 worktree를 만들지 않습니다. In-repo worktree는 source search, formatter, watcher, generated artifact에 섞이고 parent checkout 제거와 lifecycle이 결합됩니다.

## 세션 위치

사람이 대화하며 나중에 다시 이어 갈 agent 세션은 main worktree에서 시작합니다. Claude Code·Codex 대화 세션과 T3 Code 스레드가 여기 해당합니다. Linked worktree는 파일을 수정하고 명령을 실행하는 작업 공간으로만 쓰고, 세션의 작업 디렉터리로 삼지 않습니다.

Claude Code와 Codex는 세션 transcript에 세션을 시작한 작업 디렉터리를 기록하고, Claude Code는 transcript 저장 위치도 이 디렉터리로 정합니다. T3 Code는 transcript를 작업 디렉터리 기준으로 묶어 등록된 project에 연결합니다. Linked worktree는 작업을 마치면 제거하므로, linked worktree에서 시작한 세션은 그 경로가 옮겨지거나 사라진 뒤 가져오거나 이어 갈 수 없습니다. Main worktree는 제거하지 않으므로 세션을 연결한 작업 디렉터리가 사라지지 않습니다.

세션의 작업 디렉터리가 main worktree이므로 linked worktree를 대상으로 하는 작업에는 worktree 경로를 명시해야 합니다.

```bash
git -C /absolute/path/to/<topic-slug> status --short
<프로젝트 검사 명령> -C /absolute/path/to/<topic-slug>
```

- 파일은 linked worktree의 절대 경로로 읽고 수정합니다. Worktree 경로를 생략하거나 `src/...`처럼 main 기준 상대 경로를 쓰면 main worktree를 수정하게 됩니다.
- Shell에서 linked worktree로 이동해야 하면 절대 경로로 `cd`합니다. Shell 설정에 따라 상대 경로 `cd`가 다른 디렉터리로 이동할 수 있습니다.
- Coordinator가 결과를 회수하고 사람이 transcript로 이어 가지 않는 worker 세션은 linked worktree를 작업 디렉터리로 써도 됩니다.

## 생성

새 branch를 만들며 worktree를 추가합니다.

```bash
# 컨테이너 구조 (<repo>/main)
git worktree add ../<topic-slug> -b <branch>

# 단일 체크아웃 구조 (<projects>/<repo>)
git worktree add ../_worktrees/<repo>/<topic-slug> -b <branch>
```

기존 branch를 checkout하면 `-b`를 빼고 실행합니다.

```bash
git worktree add ../<topic-slug> <branch>
git worktree add ../_worktrees/<repo>/<topic-slug> <branch>
```

`<topic-slug>`는 작업 의도를 나타내는 kebab-case로 정합니다. 여러 writer가 같은 path를 수정하면 worktree를 나눠도 merge conflict만 뒤로 미루므로 write scope가 겹치지 않게 먼저 조정합니다.

`prod` 체크아웃처럼 장기간 유지해야 하는 worktree는 생성 직후 lock을 걸어 정리 대상에서 제외합니다.

```bash
git worktree lock --reason "long-lived prod worktree" <worktree-path>
```

## Machine-local 파일 전달

기본 `git worktree add`가 checkout을 마치면 새 linked worktree의 `post-checkout` hook이 `scripts/worktree/carry-untracked.mjs`를 실행합니다. `--no-checkout`을 사용하면 hook도 실행되지 않습니다. 스크립트는 Git이 `git worktree list`의 첫 항목으로 반환하는 main worktree의 `.worktree-carry`를 읽고 manifest에 열거한 machine-local 파일이나 디렉터리를 전달합니다. Git tracked 여부는 검사하지 않으므로 manifest 검토에서 untracked 대상인지 확인합니다.

Manifest 형식은 다음과 같습니다.

```text
<repository-relative-path> [link|copy]
```

| 모드 | 동작 | 사용 기준 |
| --- | --- | --- |
| `link` | Main worktree의 source를 가리키는 absolute symlink 생성 | Credential처럼 한 source를 공유해야 하는 값 |
| `copy` | Worktree에 독립 복사 | Worktree마다 별도로 변경해도 되는 값 |

모드를 생략하면 `link`입니다. Main worktree에 source가 없으면 해당 entry만 건너뛰고, destination이 이미 존재하면 broken symlink를 포함해 덮어쓰지 않습니다.

Manifest entry는 repository-relative path만 사용하며 `..` segment를 넣지 않습니다. Mode는 `link` 또는 `copy`만 허용합니다. Carry script가 field 수, path containment, mode를 검사하며 잘못된 entry가 있으면 전달을 중단합니다. Manifest review에서는 경로가 실제로 untracked machine-local 자료인지와 `link`·`copy` 선택이 맞는지 확인합니다.

전형적인 manifest는 signing material과 secret directory를 link하고, 실행 환경마다 읽는 `.env.local` 같은 파일을 copy합니다. 한 worktree에서 넣은 작업용 환경값이 main과 다른 worktree에 퍼지지 않도록 하기 위해서입니다. Manifest에는 경로와 mode만 기록하며 secret value는 기록하지 않습니다.

### 주의사항

- `link` 대상 수정은 main worktree의 원본을 직접 바꿉니다.
- `copy` 대상은 전달 시점의 독립 snapshot입니다. 이후 main worktree와 linked worktree의 변경은 서로 반영되지 않습니다.
- Carried file은 untracked 상태를 유지해야 합니다. `git add` 전에 symlink와 ignore 상태를 확인합니다.
- Main worktree의 source를 삭제하면 linked worktree의 symlink가 깨질 수 있습니다.
- Worktree별 독립 credential이 필요하면 기존 link를 덮어쓰지 말고 manifest mode와 ownership을 먼저 결정합니다.

기존 worktree에 carry를 다시 적용하려면 해당 worktree root에서 실행합니다.

```bash
node scripts/worktree/carry-untracked.mjs
```

## 검증

```bash
git worktree list
git status --short
```

Carry output의 `carried`, `existing`, `missing` 개수를 확인합니다. 필요한 source가 main에 있는데 `missing`으로 표시되면 main worktree 판정과 manifest path를 확인합니다.

`post-checkout` hook은 carry 실패가 checkout 자체를 막지 않도록 오류를 무시합니다. Checkout 성공만으로 carry 성공을 판단하지 말고 hook output과 destination을 직접 확인합니다.

## 정리

작업을 마친 뒤(PR 병합, 작업 취소, 위임 종료) 다른 worktree에서 대상 path와 병합된 로컬 브랜치를 함께 정리합니다. 먼저 대상 worktree의 tracked·untracked 변경과 활성 프로세스(실행 중인 shell·dev 서버)를 확인합니다. `.worktree-carry`의 `copy` entry는 ignored file일 수 있어 `git status`가 보호하지 않으므로 main worktree의 source와 별도로 비교하고, 필요한 변경은 대상 path 밖에 백업한 뒤 제거합니다.

```bash
git worktree remove <worktree-path>
```

Uncommitted 변경이나 untracked file이 있으면 원인을 확인하고 보존 여부를 결정합니다. `--force`로 삭제해 사용자 작업을 버리지 않습니다.

### 브랜치 정리

Worktree를 제거한 뒤 연결됐던 작업 브랜치가 이미 반영됐다면 로컬 브랜치도 함께 삭제합니다. `main`, `master`, `stage`, `prod`, `develop` 같은 보호 브랜치는 삭제하지 않습니다.

```bash
# 일반 merge / fast-forward
git branch -d <branch>
```

Squash merge나 rebase merge 뒤에는 `git branch -d`가 병합 여부를 인식하지 못해 거절할 수 있습니다. 이때는 PR 병합 기록(`gh pr list --head <branch> --state merged`)이나 원격 브랜치 삭제 상태(`git branch -vv`의 `: gone]`)를 확인한 뒤에만 강제 삭제합니다.

```bash
git branch -D <branch>
```

### 용량 회수와 자동 정리 기준

Worktree 디스크 용량의 대부분은 소스가 아니라 worktree마다 공유되지 않는 gitignored dev·빌드 캐시(`.next`, `build`, `.dart_tool`, `storybook-static`, `.turbo`, `target` 등)입니다. 정리는 두 단계로 나눕니다.

1. **Cold GC (캐시·빌드 산출물 비우기)**: 며칠 이상 쓰지 않은 unlocked worktree에서 gitignored 재생 가능 캐시·빌드 디렉터리만 삭제합니다. 코드, 브랜치, `.env.local`은 그대로 두면서 용량을 먼저 회수합니다.
2. **Safe Full GC (worktree + 로컬 브랜치 제거)**: 아래 다섯 조건을 모두 만족하는 linked worktree만 자동으로 제거합니다. 하나라도 못 채우면 자동 삭제하지 않고 목록으로 보고합니다.
   - `git worktree lock`이 걸려 있지 않음
   - `git status --porcelain`이 비어 있음 (tracked·untracked 변경 없음)
   - `.worktree-carry`의 `copy` 항목이 main worktree 원본과 바이트 단위로 동일함
   - 실행 중인 프로세스나 활성 터미널이 해당 worktree 경로를 작업 디렉터리로 쓰지 않음
   - 체크아웃된 브랜치가 보호 브랜치가 아니며, 기본 브랜치에 병합됐거나(일반 merge·PR merged) 원격 트래킹 브랜치가 `[gone]` 상태임

정상적인 `git worktree remove` 뒤에는 `prune`이 필요하지 않습니다. 수동 삭제 등으로 missing worktree metadata가 남았을 때만 먼저 정리 대상을 확인합니다.

```bash
git worktree prune --dry-run --verbose
```

출력을 검토한 뒤 정리가 필요하면 `git worktree prune --verbose`를 실행합니다. `prune`은 방금 다룬 path만이 아니라 repository의 다른 missing·unlocked worktree metadata도 함께 대상으로 삼습니다.

## 문제 해결

| 증상 | 확인 |
| --- | --- |
| Carry가 실행되지 않습니다 | `git config --get core.hooksPath`가 `.githooks`인지와 Node.js availability를 확인합니다. 설정이 다르면 프로젝트의 setup 명령을 다시 실행합니다 |
| Destination이 생성되지 않습니다 | Main source 존재 여부와 기존 destination을 확인합니다 |
| Symlink가 깨졌습니다 | Main source가 이동·삭제됐는지 확인합니다 |
