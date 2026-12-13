---
title: "Rex에서 모바일 시뮬레이터 열기"
domain: [common]
kind: guide
status: current
related:
  - rex-github.md
  - rex-tabs.md
---

# Rex에서 모바일 시뮬레이터 열기

## 언제 쓰는가

사용자가 대화 옆에 iOS 시뮬레이터나 Android 에뮬레이터를 띄우거나 닫고, 기기를 바꾸고, 딥링크·URL을 열어 달라고 할 때 씁니다. 예를 들어 "시뮬레이터 열어 줘", "안드로이드 에뮬레이터 옆에 띄워 줘", "시뮬레이터 닫아 줘", "이 딥링크 시뮬레이터에서 열어 줘" 같은 요청입니다. 이 가이드는 현재 세션이 Rex pane 안에서 실행되는 경우(`REX_BLOCK`이 설정됨)에만 적용합니다.

앱 UI를 직접 탭·입력·스크린샷하거나 WebView DOM을 검사하는 일은 이 가이드의 범위가 아닙니다. 그 일은 `device-verification` 스킬(`agent-device`)이 맡으며, 실물 폰 화면은 `rex-sim`이 지원하지 않습니다.

동작은 Rex 설정이 제공하는 `rex-sim` 액션(`sim_toggle`, `sim_open`, `sim_close`, `sim_device`, `sim_open_url`, `sim_repair`)을 부릅니다. 액션이 없으면 사용자에게 `~/.config/rex/install-rex-sim.sh` 실행과 `rex config reload`가 필요하다고 알리고 멈춥니다. `rex actions`에 `sim_open`이 있는지로 확인합니다.

## 절차

먼저 현재 탭에 `rex-sim` label의 pane이 몇 개 열려 있는지 확인합니다.

```bash
rex api call -s "$REX_BLOCK" session.view |
  jq --arg b "$REX_BLOCK" '[.windows[] | select([.layers[].blocks[].block_id] | index($b)) | .layers[].blocks[] | select(.label == "rex-sim")] | length'
```

특정 기기(iOS 시뮬레이터 UDID 또는 Android `avd:<이름>`)를 골라야 하면 기기 목록을 JSON으로 조회합니다. Android 에뮬레이터는 `-no-window` 헤드리스로 부팅됩니다.

```bash
node ~/.local/share/rex-sim/bin/rex-sim.mjs --list |
  jq -r '.[] | "\(.platform)\t\(.booted)\t\(.id)\t\(.name) (\(.os))"'
```

- **기본 열기**: 현재 탭에 열린 `rex-sim` pane이 `0`일 때 `sim_open`을 부릅니다. 이미 `1` 이상이면 보통 중복으로 열지 않고 알리지만, 사용자가 iOS와 Android를 나란히 두 대 띄우기를 요청했다면 `sim_open`을 한 번 더 부를 수 있습니다.

```bash
rex do sim_open -s "$REX_BLOCK" -b "$REX_BLOCK"
rex do sim_open -s "$REX_BLOCK" -b "$REX_BLOCK" device=<UDID|avd:이름>
```

- **기기 전환**: 이미 `rex-sim` pane이 열려 있을 때 다른 기기로 바꾸려면 `sim_device`를 부릅니다.

```bash
rex do sim_device -s "$REX_BLOCK" -b "$REX_BLOCK" device=<UDID|avd:이름>
```

- **닫기**: `rex-sim` pane 수가 `1` 이상일 때만 `sim_close`를 부릅니다. `0`이면 닫을 pane이 없다고 알립니다.

```bash
rex do sim_close -s "$REX_BLOCK" -b "$REX_BLOCK"
```

- **URL·딥링크 열기**: 열려 있는 `rex-sim` pane의 기기에서 웹 주소나 `myapp://` 같은 앱 딥링크를 엽니다.

```bash
rex do sim_open_url -s "$REX_BLOCK" -b "$REX_BLOCK" url=<URL>
```

Xcode 27에서 iOS 시뮬레이터 탭 입력이 멈추는 경우에는 `rex do sim_repair -s "$REX_BLOCK" -b "$REX_BLOCK"`을 안내할 수 있습니다(SpringBoard를 재시작하므로 실행 전 확인 창이 뜹니다).

## 검증

위의 `session.view` 확인 명령을 다시 실행해 열기·닫기 뒤 `rex-sim` pane 수가 기대대로 변했는지 확인합니다. 사용자에게는 수행한 동작과 대상 기기(또는 닫힘 상태)를 한 문장으로 알립니다.

## 관련 문서

- [Rex 탭 정리와 미루기](rex-tabs.md): 같은 방식으로 Rex 설정의 액션을 부르는 가이드
- [Rex에서 GitHub 열기](rex-github.md): 같은 구조의 액션으로 GitHub을 여닫는 가이드
