---
title: "Gemini (Antigravity CLI) 런타임 로딩 검증 기록 (2026-12-04)"
domain: [harness]
kind: history
status: current
related:
  - ../guides/verification.md
  - 2026-11-08-runtime-verification.md
---

# Gemini (Antigravity CLI) 런타임 로딩 검증 기록 (2026-12-04)

## 요약

`src/adapters/gemini`를 추가하고 `~/.gemini/AGENTS.md` 링크를 적용한 뒤, 프로젝트 `AGENTS.md`가 없는 `/tmp`에서 새 `agy` 프로세스를 띄워 전역 지침 토큰, 스킬 설명 토큰, 음성 대조군, `~/.agents/skills` 노출을 확인했습니다.

## 시간 순서

| 항목 | Antigravity CLI (`agy`) 1.5.24 |
| --- | --- |
| 전역 지침 토큰 (`~/.gemini/AGENTS.md` symlink) | 도달. `user_global` rule로 로드됨 |
| 스킬 발견 (`~/.agents/skills` 경유) | 2차 링크 없이 `~/.agents/skills`의 20개 스킬 모두 노출 (`common,writing` 링크 대상 15개 포함) |
| 스킬 설명 토큰 (`explain`) | 도달 |
| 음성 대조군 (`HARNESS-TOKEN-NEG-deadbeef`) | 0건 |

실행 명령:

```bash
cd /tmp && agy --disable-slash-commands --print-timeout 60s -p "..."
```

## 발견 사항

- `agy`는 `~/.gemini/skills`나 `~/.gemini/config/skills`에 2차 symlink를 두지 않아도 `~/.agents/skills`를 그대로 읽는다.
- `agy -p --disable-slash-commands "..."` 순서로 넘기면 `-p`가 `--disable-slash-commands`를 프롬프트 값으로 소비하므로 `-p`와 프롬프트를 함께 뒤에 두어야 한다.
- `agy`의 전역 훅은 `~/.gemini/antigravity-cli/settings.json`이 아니라 `~/.gemini/config/hooks.json`을 읽으며, 훅 스키마가 top-level 훅 이름 맵과 camelCase payload라 기존 `configure.mjs` 대상에서 제외했다.

## 현재 상태

검증 뒤 임시 토큰은 `AGENTS.md`와 `src/skills/explain/skill.json`에서 제거하고 다시 `build`·`check`·테스트를 통과시켰습니다. 런타임 버전이 오르면 같은 절차로 다시 확인합니다.
