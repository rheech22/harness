---
title: "모바일 기기 검증"
domain: [web]
kind: guide
status: current
related:
  - product-change-verification.md
  - profiles/device-verification.default.md
---

# 모바일 기기 검증

## 언제 쓰는가

iOS 시뮬레이터, Android 에뮬레이터, 연결된 실물 iPhone·Android에서 앱과 WebView, 모바일 Safari·Chrome 화면을 조작하고 결과를 확인해야 할 때 씁니다. 데스크톱 브라우저로는 확인되지 않는 동작이 대상입니다. 어떤 변경에 기기 검증이 필요한지는 [제품 변경 검증](product-change-verification.md)이 정하고, 이 문서는 그 검증을 어떻게 실행하는지만 다룹니다.

기기 검증은 두 경로를 함께 씁니다.

| 경로 | 하는 일 | 도구 |
| --- | --- | --- |
| 조작 | 탭, 입력, 스크롤, 시스템 Dialog, 스크린샷 | `agent-device` (iOS는 XCTest runner, Android는 UIAutomator), iOS 27 이상의 웹 요소 탭은 `device.mjs tap` |
| 확인 | DOM 조회, JS 실행, 화면 크기·키보드 높이·경로 읽기 | iOS는 WebKit 원격 연결, Android는 Chrome DevTools Protocol(CDP) |

조작 경로는 OS가 사용자 입력으로 처리하는 실제 탭을 보냅니다. WebView 안의 `click` 이벤트도 `isTrusted: true`로 받습니다. JS로 `element.click()`을 부르면 `isTrusted: false`라서 실제 입력만 받는 코드를 검증할 수 없습니다. 상태 확인은 접근성 트리를 다시 읽는 것보다 JS 한 번이 빠릅니다. 그래서 조작은 `agent-device`로, 확인은 JS로 나눕니다.

보조 스크립트는 스킬 번들의 `scripts/device.mjs`입니다. 아래 예시는 `node <skill-dir>/scripts/device.mjs`로 부릅니다. 프로젝트가 다른 실행 명령으로 감쌌다면 프로필의 실행 명령을 씁니다. 앱 ID, runner 서명 값, WebView 검사를 허용하는 빌드 종류도 프로필이 정합니다.

## 사전 조건

`device.mjs doctor`가 아래 조건을 점검하고, 막힌 항목마다 해결 방법을 출력합니다.

공통:

- `agent-device`가 PATH에 있어야 합니다(`npm install -g agent-device`). 다른 설치본을 쓰려면 `AGENT_DEVICE_BIN`으로 지정합니다.
- 기기 조작과 USB 연결 도구는 명령 실행 샌드박스 안에서 기기를 찾지 못합니다. 에이전트는 이 명령들을 샌드박스 밖에서 실행합니다.

iPhone:

- **연결 방식에 따라 쓸 수 있는 경로가 다릅니다.** 같은 네트워크로 페어링된 기기(`devicectl`의 연결 방식 `localNetwork`)는 runner 조작(`device.mjs ios`)과 `devicectl`의 앱 설치·실행이 됩니다. WebKit 원격 연결(`webview`, `pages`, `tap`)은 libimobiledevice가 USB 기기만 보므로 유선이 필요합니다. DOM을 확인해야 하면 케이블로 연결합니다.
- 기기에서 개발자 모드가 켜져 있고, 이 Mac을 신뢰해야 합니다.
- 기기 UDID가 runner 서명 팀의 개발용 와일드카드 프로파일에 등록돼 있어야 합니다. runner는 Xcode 자동 서명으로 이 프로파일을 씁니다. 서명 팀과 runner bundle ID는 프로필이 정하고, `--team`·`--runner-bundle-id` 플래그나 `AGENT_DEVICE_IOS_TEAM_ID`·`AGENT_DEVICE_IOS_BUNDLE_ID` 환경변수로 넘깁니다. 팀 계정에 기기를 추가하는 일은 계정 변경이므로 사용자 확인을 받은 뒤 진행합니다.
- `brew install ios-webkit-debug-proxy libimobiledevice`가 설치돼 있어야 합니다.
- iOS 27 이상에서 `device.mjs tap`을 쓰려면 `uv tool install pymobiledevice3`로 설치한 `pymobiledevice3`가 있어야 합니다. 다른 경로의 설치본은 `PYMOBILEDEVICE3_BIN`으로 지정합니다.

Android:

- USB 디버깅을 허용해야 합니다.
- 화면이 켜져 있고 잠금이 풀려 있어야 합니다. 잠긴 동안에는 WebView의 `innerWidth`와 `innerHeight`가 0으로 읽힙니다.
- 앱 WebView를 검사하려면 WebView 디버깅(`WebView.setWebContentsDebuggingEnabled`)을 켠 빌드여야 합니다. 어떤 빌드 종류가 허용하는지는 프로필이 정합니다.

## 절차

### 0. 대상 고르기

| 대상 | 고르는 경우 | 조작 | DOM 확인 |
| --- | --- | --- | --- |
| iOS 시뮬레이터, Android 에뮬레이터 | 레이아웃, 앱 흐름, 딥링크처럼 OS 차이가 결과를 바꾸지 않는 확인. 실기기보다 먼저 씁니다 | `agent-device`를 직접 부름 | Android 에뮬레이터는 실기기와 같은 `device.mjs webview --serial <serial>`. iOS 시뮬레이터는 `device.mjs`가 지원하지 않으므로 Safari 웹 속성(Web Inspector)으로 확인합니다 |
| 실물 iPhone·Android | 키보드, safe area, 실제 터치만 받는 코드, 카메라·알림처럼 기기에서만 재현되는 동작 | Android는 `agent-device`, iPhone은 `device.mjs ios` | `device.mjs webview` |

- 시뮬레이터·에뮬레이터 결과를 실기기 결과로 보고하지 않습니다. 실기기가 필요한 확인을 시뮬레이터로만 했으면 [제품 변경 검증](product-change-verification.md)의 미확인 범위로 나눠 적습니다.
- 시뮬레이터와 에뮬레이터 화면은 macOS가 띄우는 자체 창에서 사람이 함께 봅니다. Rex pane(`REX_BLOCK` 설정)에서 `sim_open` 액션이 등록되어 있으면 `rex-sim` 스킬로 옆 split pane에 live 화면을 함께 띄워 볼 수도 있습니다. 근거로 남길 화면은 `agent-device screenshot`이나 `record`로 파일을 만듭니다.
- 시뮬레이터는 이름이 아니라 UDID로 고릅니다(`--udid`). 같은 이름의 시뮬레이터가 여럿일 수 있고, 이름이 빈 시뮬레이터가 있으면 `agent-device devices`가 실패합니다. UDID는 `xcrun simctl list devices`로 찾습니다.

```bash
agent-device open <bundle ID> --platform ios --udid <시뮬레이터 UDID> --session <이름>
agent-device snapshot -i --session <이름>
agent-device press @e10 --settle --session <이름>
agent-device close --session <이름>
```

`close`는 세션만 끝내고 시뮬레이터는 켜 둡니다. 끄려면 `close --shutdown`을 씁니다.

### 1. 기기 상태 점검

```bash
node <skill-dir>/scripts/device.mjs doctor
node <skill-dir>/scripts/device.mjs doctor --platform ios --team <TEAM_ID>
node <skill-dir>/scripts/device.mjs doctor --platform android --android-app com.example.app.dev
```

`FAIL` 줄의 `→` 안내를 처리한 뒤 다시 실행합니다. 연결되지 않은 기기는 `--` 줄로 건너뜀만 표시하며 실패로 세지 않습니다.

### 2. 기기 조작

Android 실물·에뮬레이터와 iOS 시뮬레이터는 `agent-device`를 직접 부릅니다. 실물 iPhone은 `device.mjs ios`로 부릅니다. 이 명령은 서명 환경변수와 `--platform ios --udid <UDID>`를 붙여 `agent-device`를 실행합니다. 연결된 iPhone(유선 또는 같은 네트워크)이 한 대면 그 기기를 고르고, 여러 대면 `--udid`를 요구합니다. 두 iPhone의 이름이 같을 수 있어 이름으로 고르지 않습니다. 상태 디렉터리는 `~/.agent-device/device-verification-ios`로 기본 데몬과 분리합니다.

```bash
node <skill-dir>/scripts/device.mjs ios --team <TEAM_ID> -- open com.example.app.dev --foreground
node <skill-dir>/scripts/device.mjs ios -- press label="시작하기" --settle
node <skill-dir>/scripts/device.mjs ios -- fill @e15 "1+1은?" --settle
node <skill-dir>/scripts/device.mjs ios -- screenshot /tmp/iphone.png
```

첫 실행은 runner를 빌드해 설치하므로 몇 분 걸리고, 기기에 "UI 자동화 활성화" 암호 창이 뜹니다. 이 창은 사람이 기기에서 직접 암호를 입력해야 넘어가므로, 첫 실행 전에 사용자에게 기기를 들고 있어 달라고 알립니다. 무선 연결에서도 이후 조작은 명령마다 수 초 안에 끝납니다.

XCTest runner는 기기 암호로 잠금을 푼 뒤나 runner를 다시 띄운 뒤 기기 화면에 "UI 자동화 활성화" 암호 입력 창을 띄울 수 있습니다. 이 창은 사람이 기기에서 직접 암호를 입력해야 닫히고, 에이전트가 대신 입력할 수단이 없습니다. 그래서 iOS 27 이상에서 웹 요소를 누를 때는 runner를 거치지 않는 `device.mjs tap`을 먼저 씁니다.

```bash
node <skill-dir>/scripts/device.mjs tap --url /landing '[data-testid=primary-cta]'
node <skill-dir>/scripts/device.mjs tap --url /settings 'aside h2'
```

`tap`은 CoreDevice의 HID 입력으로 실제 터치를 보냅니다. WebView는 `pointerdown`과 `click`을 `isTrusted: true`로 받습니다. 동작 순서는 다음과 같습니다.

1. WebView 본문이 화면 위에서 몇 point 아래에서 시작하는지 잽니다. 페이지가 이 값을 알려 주지 않으므로 눌러도 아무 일이 없는 글자 지점을 한 번 눌러 기록된 좌표와 비교합니다. Safari는 주소 막대 때문에 약 50pt, 전체 화면 앱 WebView는 0pt가 나오는 것이 보통입니다. 측정값은 기기·origin·뷰포트 크기별로 임시 디렉터리에 저장해 다음 호출에서 다시 씁니다.
2. 대상 요소가 보이는 영역 밖이면 가운데로 스크롤합니다. 키보드가 뜨면 iOS가 보이는 영역(`visualViewport`)을 옮기므로 좌표는 그 영역 기준으로 계산합니다. 요소 가운데를 Dialog나 안내 tooltip 같은 다른 요소가 덮고 있으면 누르지 않고 덮은 요소를 출력하며 실패합니다.
3. 요소 가운데를 누르고, 기록된 `pointerdown`이 그 요소 안에서 일어났는지 확인합니다. 다른 곳에 닿았거나 같은 문서인데 기록이 없으면 실패합니다. 누른 결과로 다른 문서로 이동하면 기록을 읽을 수 없어 `hit`가 `null`로 나옵니다.

기기는 HID 입력 stream을 연 직후의 첫 접촉을 버릴 때가 있습니다. `tap`은 stream을 열고 0.5초 기다린 뒤 누릅니다. 직접 `pymobiledevice3 ... universal-hid-service tap`을 부르면 탭이 아무 오류 없이 사라질 수 있으므로 `device.mjs tap`이나 `session`의 `sleep` 줄을 씁니다.

CSS selector로 고르기 어려운 버튼은 `webview`로 글자에 맞는 요소에 `data-agent-target` 같은 표식을 붙인 뒤 그 표식으로 누릅니다. 글자 입력은 `pymobiledevice3 developer core-device universal-hid-service type --udid <UDID> -- "<글자>"`로 실제 키보드 입력을 보냅니다. 입력 뒤에는 `webview`로 값을 읽어 확인합니다. 입력창에 포커스가 있어도 키가 하나도 들어가지 않을 때가 있는데, 입력창을 한 번 더 누른 뒤 입력하면 들어갑니다. 이 경로는 ASCII만 입력하므로 IME가 필요한 값은 검증 대상이 아닐 때만 JS로 채웁니다. 닫기 직후 다른 곳을 누르는 것처럼 간격이 중요한 조작은 `universal-hid-service session`에 `tap`, `sleep`, `tap` 줄을 넣어 한 번에 보냅니다.

iOS 26 이하는 기기가 원격 HID 세션을 거절하므로 `tap`이 실패하고 runner의 `press`를 안내합니다. `tap`은 웹 요소만 누릅니다. 시스템 Dialog, 키보드 키, 네이티브 화면은 runner로 조작합니다.

### 3. 결과를 DOM에서 확인

```bash
node <skill-dir>/scripts/device.mjs pages --platform ios
node <skill-dir>/scripts/device.mjs webview --platform ios --url /settings '({path: location.pathname, vv: visualViewport.height})'
node <skill-dir>/scripts/device.mjs webview --platform android '({w: innerWidth, h: innerHeight})'
```

`webview`는 URL 정규식에 맞는 마지막 페이지에서 JS를 실행하고 결과를 JSON 한 줄로 출력합니다. 앱 WebView와 Safari·Chrome 탭이 같은 목록에 나오므로 `--url`로 고릅니다. iOS에서 Safari와 앱 WebView가 같은 URL을 열고 있으면 `--app safari`처럼 앱 실행 파일 이름 정규식을 함께 줍니다. `pages`는 iOS 페이지마다 앱 이름을 함께 출력합니다. 앞에 있지 않은 앱의 WebView는 응답하지 않으므로, 대상 앱을 `xcrun devicectl device process launch --device <UDID> <bundle ID>`로 앞에 띄운 뒤 조회합니다. JS 오류는 종료 코드 1과 오류 메시지로 돌려줍니다.

iOS는 WebKit 원격 연결을 처음 쓸 때 프록시를 띄우므로 몇 초가 걸리고, 이후 호출은 1초 안쪽입니다. 검증을 마치면 `device.mjs stop`으로 프록시와 iOS runner 데몬을 끕니다.

이 프록시(`ios_webkit_debug_proxy`)는 모든 네트워크 인터페이스의 9222 포트에서 대기하고 bind 주소 옵션이 없습니다. 같은 Wi-Fi의 다른 호스트가 연결된 iPhone의 Safari와 앱 WebView에서 JS를 실행할 수 있으므로, 공용 네트워크에서는 검증이 끝나는 즉시 `device.mjs stop`을 실행합니다. 10분 동안 쓰지 않으면 백그라운드 감시 프로세스가 프록시를 자동으로 끕니다. 프록시를 띄울 때와 `doctor`가 프록시가 떠 있는 동안 같은 경고를 출력합니다. 프록시는 띄운 UDID의 기기에만 연결하므로 다른 `--udid`를 지정하면 기존 프록시를 끄고 새로 띄웁니다.

실제 입력인지 확인하려면 조작 전에 클릭 기록을 심고, 조작 뒤에 읽습니다.

```bash
node <skill-dir>/scripts/device.mjs webview --url /landing 'sessionStorage.setItem("clicks", "[]"); addEventListener("click", e => sessionStorage.setItem("clicks", JSON.stringify([...JSON.parse(sessionStorage.getItem("clicks")), e.isTrusted])), true); "armed"'
node <skill-dir>/scripts/device.mjs ios -- press label="시작하기" --settle
node <skill-dir>/scripts/device.mjs webview --url /onboarding 'sessionStorage.getItem("clicks")'
```

페이지 이동이 일어나면 `window`에 둔 값이 사라지므로, 이동을 넘어 확인할 값은 `sessionStorage`에 둡니다.

### 4. 왕복을 줄이는 방법

에이전트가 명령 하나마다 결과를 읽고 다음 명령을 정하는 왕복이 실기기 검증 시간의 대부분을 차지합니다. 기기 쪽 동작은 대개 1~3초 안에 끝납니다.

- 정해진 흐름은 `agent-device batch --steps-file`이나 `replay <file>.ad`로 한 번에 실행합니다. 같은 흐름을 두 번 이상 돌리면 스크립트로 만듭니다.
- 화면이 바뀌었는지, 값이 들어갔는지는 `snapshot`을 다시 받지 않고 `webview`로 확인합니다.
- 참조(`@e12`)보다 `label="..."` selector를 씁니다. 참조는 화면이 바뀌면 만료되어 스냅샷을 다시 받아야 합니다.
- 결과를 기다릴 때는 `--settle`보다 `wait text "..."`를 씁니다. 원하는 결과가 보이는 즉시 다음 단계로 넘어갑니다.

### 5. 조작할 때 지켜야 할 규칙

- 좌표로 누르기 직전에 키보드가 떠 있는지 확인해야 합니다. 키보드 키는 접근성 트리에 나오지 않아 좌표로 누르는데, 그 사이 키보드가 내려가면 같은 좌표의 다른 버튼이 눌립니다.
- 탭·입력·스크롤·스크린샷 같은 조작은 `agent-device`(와 iOS 27 이상의 `device.mjs tap`)로만 합니다. `xcrun simctl`, `adb`, `idb`로 직접 누르거나 입력하지 않습니다. 이 도구들은 빌드, 설치, 로그, 포트 포워딩처럼 `agent-device`가 하지 않는 일에만 씁니다. 도구를 섞으면 세션의 기기 점유와 조작 기록이 어긋납니다.
- 입력창은 `fill <대상> ""`로 비웁니다. `agent-device` 0.21.46의 iOS 시뮬레이터 네이티브 입력창에서 동작을 확인했습니다. 실기기 WebView 입력창에서 실패하면 글자를 선택한 뒤 키보드의 삭제 키를 누릅니다.
- iOS의 `keyboard dismiss`는 WebView 입력창에서 지원되지 않습니다. 입력창 밖의 빈 영역을 눌러 입력을 끝냅니다.
- 보상 지급이나 메시지 전송처럼 서버에 기록이 남는 동작은 검증 대상일 때만 실행하고, 실행했으면 그 결과를 보고에 적습니다. 어떤 계정과 동작이 해당하는지는 프로필이 정합니다.

## 검증

시뮬레이터 경로는 `agent-device open`이 `Opened:`를 출력하고 `snapshot -i`가 ref를 보여 주면 살아 있습니다. 실기기 경로는 다음 세 가지로 확인합니다.

- `device.mjs doctor`가 종료 코드 0으로 끝납니다.
- `device.mjs pages --platform ios`가 열린 앱 WebView나 Safari 탭을 하나 이상 출력합니다.
- `device.mjs ios -- open <bundle ID> --foreground` 뒤 `agent-device snapshot`이 WebView 안의 요소를 보여 줍니다.

검증 근거는 [제품 변경 검증](product-change-verification.md)의 기록 방식에 따라 남깁니다. 기기 모델, OS 버전, 앱 빌드 종류와 버전, 연결 방식을 함께 적습니다.

## 문제 해결

| 증상 | 원인과 해결 |
| --- | --- |
| `webview`·`pages`·`tap`이 `유선으로 연결된 iPhone이 없습니다`로 실패 | 기기가 무선으로만 연결돼 있습니다. 조작은 `ios` 명령으로 계속할 수 있고, DOM 확인에는 케이블로 연결합니다. Mac 본체 포트에 직접 연결하면 끊김이 줄어듭니다 |
| runner 빌드가 `Xcode managed` 프로파일 오류로 실패 | `AGENT_DEVICE_IOS_PROVISIONING_PROFILE`이 지정돼 있습니다. 지우고 자동 서명을 씁니다 |
| 환경변수를 바꿨는데 같은 오류가 반복됨 | `agent-device` 데몬이 이전 환경을 유지합니다. `device.mjs stop` 뒤 다시 실행합니다 |
| iOS에서 `'Runtime' domain was not found` | 명령을 페이지 target으로 감싸지 않았습니다. `device.mjs webview`가 감싸 보냅니다 |
| Android에 WebView 디버깅 소켓이 없음 | 앱이 실행 중인지, WebView 검사를 허용한 빌드인지 확인합니다. 허용 설정이 들어가기 전에 만든 빌드라면 새 빌드를 설치합니다 |
| Android WebView 크기가 0으로 읽힘 | 화면이 잠겼습니다. 위로 쓸어 잠금을 풉니다 |
| iPhone에 "UI 자동화 활성화" 암호 창이 뜸 | XCTest runner가 권한을 다시 요청했습니다. 사람이 기기에서 암호를 입력해야 합니다. iOS 27 이상이면 웹 요소는 `device.mjs tap`으로 누릅니다 |
| `tap`이 `덮고 있어 누르지 않았습니다`로 실패 | Dialog나 안내 tooltip이 대상을 가렸습니다. 출력된 요소를 먼저 닫습니다 |
| `tap`이 `Remote control requires iOS 27.0` 계열 오류로 실패 | 기기가 iOS 26 이하입니다. runner의 `press`를 씁니다 |
| `agent-device devices`가 `Daemon response is missing "name"`으로 실패 | 이름이 빈 시뮬레이터가 있습니다. `--udid`로 대상을 지정하거나 그 시뮬레이터에 이름을 붙입니다 |
| `ideviceinfo`나 `adb devices`가 기기를 찾지 못함 | 샌드박스 안에서 실행했거나 연결이 무선으로 바뀌었습니다 |

## 관련 문서

- [제품 변경 검증](product-change-verification.md): 기기 검증이 필요한 변경과 근거 기록 방식
- [모바일 기기 검증 프로젝트 프로필 (기본값)](profiles/device-verification.default.md): 실행 명령, 앱 ID, runner 서명, 검사 허용 빌드
