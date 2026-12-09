---
title: "Rex에서 GitHub 열기"
domain: [common]
kind: guide
status: current
related:
  - rex-gmail.md
  - rex-notion.md
  - rex-tabs.md
---

# Rex에서 GitHub 열기

## 언제 쓰는가

사용자가 대화 옆에 GitHub을 열거나 닫아 달라고 할 때 씁니다. 예를 들어 "깃허브 열어 줘", "이 PR 옆에 띄워 줘", "깃허브 닫아 줘" 같은 요청입니다. 이 가이드는 현재 세션이 Rex pane 안에서 실행되는 경우(`REX_BLOCK`이 설정됨)에만 적용합니다.

이슈나 PR을 읽거나 고치는 일은 이 가이드의 범위가 아닙니다. 그 일은 `gh` CLI가 맡습니다.

동작은 Rex 설정이 제공하는 `open_github` 액션 하나입니다. 대상 pane의 오른쪽에 `terminal-browser`로 GitHub을 열고 그 pane에 `GitHub` label을 붙입니다. 같은 탭에 `GitHub` label의 pane이 이미 있으면 그 pane을 닫습니다.

액션이 없으면 사용자에게 알리고 멈춥니다. `rex actions`에 이름이 있는지로 확인합니다.

## 절차

액션은 여닫기를 번갈아 하므로, 먼저 지금 탭에 GitHub pane이 있는지 확인합니다.

```bash
rex api call -s "$REX_BLOCK" session.view |
  jq --arg b "$REX_BLOCK" '[.windows[] | select([.layers[].blocks[].block_id] | index($b)) | .layers[].blocks[] | select(.label == "GitHub")] | length'
```

- 열어 달라는 요청인데 결과가 `0`이면 액션을 부릅니다. `1` 이상이면 이미 열려 있으므로 부르지 않고 그렇게 알립니다.
- 닫아 달라는 요청인데 결과가 `1` 이상이면 액션을 부릅니다. `0`이면 닫을 pane이 없다고 알립니다.
- 이미 열려 있는데 다른 페이지를 보여 달라는 요청이면 액션을 두 번 부릅니다. 첫 호출이 닫고, `url`을 준 두 번째 호출이 새 페이지로 엽니다.

```bash
rex do open_github -s "$REX_BLOCK" -b "$REX_BLOCK"                   # 기본 저장소 페이지
rex do open_github -s "$REX_BLOCK" -b "$REX_BLOCK" url=<https 주소>   # 특정 PR, 이슈, 저장소
```

`url` 없이 부르면 Rex 설정이 정한 기본 저장소가 열립니다. 사용자가 특정 PR이나 이슈, 다른 저장소를 가리켰으면 그 주소를 `url`로 넘깁니다. 주소는 `https://`로 시작해야 하며, 아니면 액션이 오류를 냅니다.

처음 열면 비공개 저장소는 GitHub 로그인 화면이 나옵니다. 로그인은 사용자가 pane에서 직접 하며, 에이전트가 계정 정보를 입력하지 않습니다. 로그인 상태는 `terminal-browser`의 쿠키 저장소에 남아 다음부터 유지됩니다.

## 검증

위의 확인 명령을 다시 실행해 연 뒤에는 `1`, 닫은 뒤에는 `0`인지 봅니다. 사용자에게는 열었는지 닫았는지를 한 문장으로 알립니다.

## 관련 문서

- [Rex 탭 정리와 미루기](rex-tabs.md): 같은 방식으로 Rex 설정의 액션을 부르는 가이드
- [Rex에서 Gmail 열기](rex-gmail.md): 같은 구조의 액션으로 Gmail을 여닫는 가이드
- [Rex에서 Notion 열기](rex-notion.md): 같은 구조의 액션으로 Notion을 여닫는 가이드
