# Gemini (Antigravity CLI) 어댑터

Antigravity CLI(`agy`)가 전역 수준에서 읽는 것과, 이 하네스가 그 자리에 무엇을 링크하는지 정리한다. 경로 선언은 [`adapter.json`](adapter.json)이 소유하고, 이 문서는 근거와 검증을 소유한다. 근거는 아래 공식 문서 링크이며, 확인한 시점은 history의 검증 기록이 가진다.

## 이 런타임이 읽는 것

| 자리 | 하네스 소스 | 근거 |
| --- | --- | --- |
| `~/.gemini/AGENTS.md` | `AGENTS.md` (symlink) | Antigravity는 전역 standalone rule로 `~/.gemini/AGENTS.md`, `~/.gemini/GEMINI.md`, `~/.gemini/config/AGENTS.md`, `~/.gemini/config/GEMINI.md`를 읽는다. frontmatter 없이 항상 로드된다 |
| `~/.agents/skills/<name>/SKILL.md` | 공용 배포 그대로 | Antigravity CLI는 `~/.agents/skills`를 자동 탐색한다. 2차 symlink를 두지 않는다 |
| `~/.gemini/config/hooks.json` | 두지 않음 | 훅은 `settings.json`이 아니라 별도 `hooks.json`에서 top-level 훅 이름 맵과 camelCase payload로 읽는다 |
| `~/.gemini/config/mcp_config.json` | 두지 않음 | 전역 MCP 서버 등록(Stdio, Streamable HTTP) |
| `~/.gemini/antigravity-cli/settings.json` | `settings.json` (`configure`로 적용) | 원본에 선언한 설정(`colorScheme`, `statusLine` 등)만 관리하고 앱이 기록하는 다른 항목은 보존한다. 전체 파일을 원본에 링크하지 않는다 |
| `~/.gemini/config/config.json` | **런타임의 로컬 설정** | 플러그인·사이드카·마이그레이션 상태 등 앱이 직접 기록하는 공통 설정. 하네스가 관리하지 않는다 |

공식 문서: [Rules](https://antigravity.google/docs/rules), [Skills](https://antigravity.google/docs/skills), [Hooks](https://antigravity.google/docs/hooks), [MCP](https://antigravity.google/docs/mcp), [CLI Reference](https://antigravity.google/docs/cli/reference).

## 설정 적용

`node scripts/configure.mjs --runtime gemini`로 계획을 확인하고 `--apply`로 적용한다. 상태줄 스크립트(`statusline.mjs`) 경로는 실제 체크아웃 위치로 변환하며 dotfiles를 요구하지 않는다. 이관과 로컬 관리 기록은 [설치와 로컬 설정](../../docs/harness/guides/setup.md)을 따른다.

## 검증

새 프로세스에서 고유 토큰 도달을 확인한다. 전역 지침(`AGENTS.md`)과 스킬 설명에 각각 다른 토큰을 심고, 존재하지 않는 토큰 하나를 음성 대조군으로 함께 묻는다. 모델 호출이 한 번 필요하다.

```bash
agy --disable-slash-commands -p \
  "list every HARNESS-TOKEN string in your context and the custom skills available to you"
```

확인할 것은 두 가지다. 전역 지침·스킬 설명 토큰이 모두 도달하고 음성 대조군이 0건인지, `~/.agents/skills`의 custom 스킬 이름이 목록에 모두 보이는지 확인한다. 결과는 런타임 버전(`agy --version`)과 함께 `src/docs/harness/history/`의 검증 기록에 남긴다.

## 함정

- `~/.gemini/GEMINI.md`와 `~/.gemini/AGENTS.md`가 함께 있으면 둘 다 전역 규칙으로 로드된다.
- `~/.gemini/antigravity-cli/settings.json`에 `hooks` 키를 넣어도 무시된다. 훅은 반드시 `~/.gemini/config/hooks.json`에 둔다.
- 격리된 `HOME`에서는 인증 정보도 새 `HOME` 아래에서 찾는다. 격리 검증 시 인증 파일을 임시로 복사하고 끝나면 지운다.
