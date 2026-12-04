---
title: "Claude Code mod는 settings의 플러그인 경로로 원본 폴더에서 로드한다"
domain: [harness]
kind: decision
status: accepted
decision_date: "2026-12-04"
principle: "원본은 하나, 나머지는 파생물입니다"
related:
  - 0007-harness-owns-agent-settings.md
  - 0008-harness-is-my-setup.md
  - ../guides/setup.md
---

# Claude Code mod는 settings의 플러그인 경로로 원본 폴더에서 로드한다

## 배경

Claude Code의 transcript UI는 function hook 플러그인(mod)으로 바꿀 수 있습니다. 긴 도구 출력을 접는 `fold-output`과 Read로 읽은 PNG를 행 아래에 그리는 `inline-image`를 한 세션의 실험 폴더에서 만들어 확인했고, 다른 세션에서도 쓰려면 배포 경로가 필요했습니다. mod는 Claude Code 전용이라 `src/adapters/claude/mods/`에 둡니다.

## 결정

`src/adapters/claude/settings.json`의 `env.CLAUDE_CODE_PLUGIN_DIRS`에 mod 폴더 목록을 선언하고 `configure`로 적용합니다. 경로는 새 토큰 `{{dir:…}}`로 적어 실제 체크아웃의 인용 없는 절대 경로로 바꿉니다. 엔진이 로드 때 mod 폴더에 만드는 타입 선언과 `tsconfig.json`은 `.gitignore`로 제외합니다.

## 고려한 대안

- 로컬 디렉터리 marketplace(`extraKnownMarketplaces`와 `enabledPlugins`)는 설정만으로 설치되지 않아 `claude plugin install`이라는 명령형 단계가 더해지고, 버전별 캐시 복사본을 읽어 수정마다 `version`을 올려야 했습니다.
- 셸에서 `CLAUDE_CODE_PLUGIN_DIRS`를 내보내면 dotfiles 의존이 생겨 0007과 어긋납니다.

## 영향

Claude Code 2.1.336에서 가짜 HOME의 `claude plugin list`로 settings의 `env`만으로 두 mod가 원본 경로에서 `loaded`되는 것을 확인했고, 실제 머신의 새 대화형 세션에서 긴 Bash 출력이 접히는 것을 확인했습니다. 대화형 세션은 원본 수정을 자동으로 다시 로드합니다. mod API는 early access라 릴리스마다 바뀔 수 있어, `scripts/tests/mods.test.mjs`가 설정과 mod 폴더의 일치와 `claude plugin validate` 통과를 검사합니다. Claude Code가 없는 머신에서는 validate 검사를 건너뜁니다.
