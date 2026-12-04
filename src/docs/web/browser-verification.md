---
title: "브라우저 검증"
domain: [web]
kind: guide
status: current
related:
  - product-change-verification.md
  - interaction-implementation.md
  - device-verification.md
  - accessibility.md
  - profiles/browser-verification.default.md
---

# 브라우저 검증

## 언제 쓰는가

코드와 단위 테스트만으로는 판단할 수 없는 것을 실제 브라우저에서 확인할 때 씁니다. 화면이 시안과 맞는지, 폭마다 레이아웃이 어떻게 바뀌는지, 키보드로 닿는지, 사용자 행동이 어떤 요청을 몇 번 보내는지, 연결이 끊긴 뒤 어떻게 복구되는지가 여기 해당합니다.

이 가이드는 브라우저를 띄울 자리와 도구를 고르고, 반복해서 걸리는 함정을 피하게 합니다. 도구별 명령 문법은 각 도구가 소유합니다. agent-browser는 처음 쓰기 전에 실제로 실행할 바이너리의 문서를 읽습니다. 독립 설치본은 `agent-browser skills get core`, 터미널 pane 브라우저에 내장된 사본은 `terminal-browser action -- --help`입니다. 내장 사본은 버전이 고정되어 있고 `skills` 문서를 포함하지 않으므로, 독립 설치본의 문서를 기준으로 내장 사본에 명령을 보내지 않습니다. playwright-cli는 `playwright-cli` skill을 읽습니다. dev server 주소, 로그인 경로, 테스트 계정을 받는 방법처럼 프로젝트마다 다른 값은 [프로젝트 프로필](profiles/browser-verification.default.md)이 정합니다.

사용자 동작이 바뀌는 작업이면 [제품 변경 검증](product-change-verification.md)의 시나리오 표로 확인할 경계를 먼저 고릅니다. 실제 화면 확인을 구현 뒤의 선택 사항으로 남기지 않습니다. [상호작용·로딩·콘텐츠 구현 규칙](interaction-implementation.md)에 해당하는 이동·캐시·콘텐츠·입력 방식도 함께 확인합니다.

## 절차

### 0. 대상과 전제 확인

- 로컬 서버의 포트·프로세스·worktree와 앱 build를 먼저 식별합니다. 캐시가 없는 첫 노출과 캐시된 재진입을 나눠 확인하고, OS 동작은 실제 플랫폼 확인과 브라우저 보조 재현을 구분합니다.
- 명령 실행 권한과 도구 선택은 현재 런타임 정책을 우선합니다. 쓰지 못한 도구나 기기 때문에 확인하지 못한 범위와 다음 확인 방법은 완료 보고에 남깁니다.
- 테스트 계정은 사용자에게 받습니다. 저장소와 문서에 번호·비밀번호·인증번호를 적지 않습니다.
- 데이터를 만드는 행동은 연결된 backend 환경에 실제 데이터를 남깁니다. 어느 환경에 무엇을 남겼는지 결과에 함께 적습니다.

### 1. 띄울 자리 고르기

agent-browser의 명령은 두 자리에서 같은 문법으로 동작합니다. 무엇을 확인하느냐에 따라 자리를 고릅니다.

| 자리 | 부르는 방법 | 고르는 경우 |
| --- | --- | --- |
| 보이는 자리: 사람 옆 터미널 pane의 브라우저 | `terminal-browser action -- <명령>` | 사람이 함께 보며 판단하는 확인(시안 대조, 상호작용 시연), 사용자가 이미 로그인한 브라우저를 그대로 써야 하는 확인 |
| 안 보이는 자리: 독립 agent-browser의 headless Chrome | `agent-browser <명령>` | 깨끗한 상태가 필요한 측정(요청 수, 첫 로드), 폭·기기를 여러 번 바꾸는 반복 확인, 병렬 세션, 터미널 pane을 쓸 수 없는 환경 |

- 보이는 자리는 [terminal-browser](https://terminal-browser.com)가 설치되어 있고 세션이 그 브라우저를 띄울 수 있는 터미널에서 실행될 때만 고릅니다. 페이지를 여는 방법은 `terminal-browser` skill을 따릅니다.
- 보이는 자리에서 `terminal-browser action`을 쓰면 사람에게 에이전트가 조작 중이라는 표시가 뜹니다. 마지막 조작 뒤에는 `terminal-browser action done`으로 표시를 지웁니다. 사람이 조작하는 중이면 끝날 때까지 기다립니다.
- 보이는 자리에서 viewport·기기·색 모드를 바꾸면 사람이 보는 화면이 바뀝니다. 확인이 끝나면 원래대로 돌려놓습니다.
- 보이는 자리에서도 상태 파일 저장(`state save`)은 동작합니다. 하지만 `state load`는 다음 실행 때 쓸 경로만 정하므로, 이미 떠 있는 그 브라우저에 상태를 적용하지 못합니다. 상태 파일을 재사용하는 확인은 안 보이는 자리에서 합니다.

### 2. 도구 고르기

세 도구는 같은 Chromium을 다루지만 잘하는 일이 다릅니다. 한 작업 안에서 섞어 써도 됩니다.

| 하려는 일 | 도구 | 이유 |
| --- | --- | --- |
| 화면 정찰, 선택자 찾기, 막힌 원인 확인 | agent-browser | 명령을 하나씩 실행하고 접근성 트리 snapshot으로 화면을 짧게 봅니다 |
| 시안과 화면 대조, 폭·기기·색 모드별 확인 | agent-browser | `set viewport`·`set device`·`set media`, `screenshot`, `get box`·`get styles`, `diff screenshot`을 명령 하나로 씁니다 |
| 키보드 접근과 포커스 확인 | agent-browser | `press Tab` 뒤 snapshot으로 탭 순서를, `get box`로 포커스 링과 조상의 경계 좌표를 봅니다 |
| 앱 안 이동 뒤 요청 수 세기 | agent-browser | `pushstate`로 새로고침 없이 client router 이동을 하고, `network requests --clear`로 구간을 나눕니다 |
| WebSocket 종료 주입, 응답 조작을 섞은 시나리오 | Playwright 스크립트 | `routeWebSocket`과 이벤트 기록을 한 흐름 안에서 유지해야 합니다 |
| 위 시나리오를 파일 없이 한 번 확인 | playwright-cli `run-code` | Playwright API를 그대로 쓰지만 호출 사이에 변수가 유지되지 않으므로 한 번의 호출에 묶습니다 |
| 확인 과정을 코드나 영상으로 남기기 | Playwright 스크립트, `playwright-cli video-start`·`recording-stop` | 다시 실행하거나 공유할 수 있습니다 |

agent-browser는 WebSocket을 가로채거나 끊는 기능을 제공하지 않습니다. 이런 시나리오와 녹화는 playwright-cli나 Playwright 스크립트가 맡습니다. 스크립트는 프로젝트에 설치된 Node Playwright로 실행합니다.

### 3. 로그인 상태 만들기

로그인은 한 번만 하고 cookie와 localStorage를 상태 파일로 저장합니다. 이후 도구는 모두 이 파일로 시작합니다.

```bash
agent-browser --session app open <dev-server>/<로그인 경로>
agent-browser --session app snapshot -i
# 계정 입력 → 인증 → 로그인 완료 화면 확인
agent-browser --session app state save <scratch>/app-state.json
```

상태 파일에는 로그인 token이 들어 있습니다. 세션 scratch 경로처럼 저장소 밖에 두고, 커밋하거나 공유하지 않습니다. agent-browser `--state`, Playwright `storageState`, playwright-cli `state-load`는 같은 파일 형식을 읽습니다.

### 4. 화면과 시안 대조

열어 보지 않은 시안을 이름만으로 추론해 대조하지 않습니다. 비교할 폭은 프로젝트의 반응형 경계와 시안 프레임 폭에서 고릅니다.

```bash
agent-browser --state <scratch>/app-state.json open <dev-server>/<화면 경로>
agent-browser set viewport 393 852 3
agent-browser screenshot --full <scratch>/screen-393.png
agent-browser get styles "<selector>"
agent-browser diff screenshot --baseline <scratch>/design-frame.png
```

`diff screenshot`은 픽셀 비교라서 크기와 배율이 같은 이미지끼리만 의미가 있습니다. 기준 이미지를 찍은 방식(전체 페이지 `--full`, 화면 크기, 요소 `--selector`)과 비교하는 방식이 다르면 같은 화면도 대부분 다르다고 나옵니다. 시안 이미지는 비교할 요소나 폭의 크기로 맞춘 뒤 같은 범위로 비교합니다. 차이가 나면 `get box`와 `get styles`로 간격·크기·색을 수치로 확인하고 디자인 토큰과 대조합니다. 시안끼리 내용이 어긋나 보이면 상태의 의미에 맞게 해석하고, 판단할 수 없는 차이는 디자이너에게 확인할 항목으로 남깁니다.

### 5. 요청 세기

```bash
agent-browser --state <scratch>/app-state.json open <dev-server>/<출발 경로>
agent-browser wait 6000
agent-browser network requests --clear
agent-browser pushstate <도착 경로>
agent-browser wait 6000
agent-browser network requests --filter <API 경로 일부> --method GET
```

요청 목록에는 CORS 사전 요청(`OPTIONS`)도 나오므로 개수를 셀 때는 `--method`로 거릅니다.

### 6. WebSocket 복구 확인

스크립트는 저장소 밖에 두고 프로젝트의 Playwright를 불러옵니다.

```js
import { createRequire } from "module";
const require = createRequire("<repo>/<Playwright가 설치된 패키지>/package.json");
const { chromium } = require("playwright");
```

종료 코드는 서버 대신 브라우저 쪽 연결을 직접 닫아 만듭니다. `routeWebSocket`으로 연결을 중계하고 원하는 순간에 닫습니다.

```js
let current = null;
await page.routeWebSocket(/<소켓 경로>/, (ws) => {
  current = ws;
  ws.connectToServer();
});
// ...
await current.close({ code: 1006 });
```

앱이 연결 상태를 로그로 남기면 `page.on("console")`로 함께 기록합니다. 앱이 실제로 받은 종료 코드와 선택한 동작을 확인할 수 있습니다. token 갱신 실패는 `page.route("**/<갱신 경로>", ...)`로 401을 돌려줘 만듭니다.

### 7. 결과 기록

판정마다 확인한 화면이나 단계, 폭, 근거를 함께 남깁니다. 시안 대조는 같은 폭의 구현 screenshot과 시안 이미지를, 개수 주장은 그 구간의 요청 목록을, 접근성 주장은 탭 순서 관찰이나 경계 좌표를 근거로 둡니다. 확인하지 못한 경로와 폭은 확인하지 못했다고 적습니다.

### WebView에서 쓰는 페이지

같은 화면을 native 앱의 WebView에서도 띄우는 프로젝트는 데스크톱 브라우저의 문서 스크롤만 보고 완료하지 않습니다.

- WebView 검수에서는 첫 조작 요소가 상태 표시줄 아래에 있는지, 마지막 조작 요소까지 스크롤해 홈 인디케이터 위에서 누를 수 있는지 확인합니다. 미디어 위에서 시작하는 터치 스크롤도 확인합니다.
- 브라우저에서 보조 재현할 때는 문서 스크롤을 막고 위·아래 safe-area 변수를 0이 아닌 값으로 설정합니다. 내부 요소의 `scrollHeight > clientHeight`, 실제 `scrollTop` 변화, 마지막 요소의 경계를 측정합니다.
- 이 보조 재현 결과를 실제 iOS·Android WebView 검수 결과로 대신 보고하지 않습니다. 실제 WebView 검수는 [모바일 기기 검증](device-verification.md)을 따릅니다.

## 검증

- 첫 판정 전에 로그인한 화면이 뜨는지 snapshot이나 screenshot으로 확인합니다. 로그인이 풀리면 대개 로그인이나 랜딩 경로로 이동합니다.
- 같은 확인을 다시 실행해 같은 결과가 나오는지 봅니다.
- 브라우저 세션은 끝날 때 닫습니다. `agent-browser close --all`, `playwright-cli close-all`을 씁니다.

### 문제 해결

| 증상 | 원인과 해결 |
| --- | --- |
| `networkidle`을 기다리다 timeout | WebSocket·polling이 열려 있으면 network가 조용해지지 않습니다. `load` 뒤 고정 시간이나 특정 요청·화면을 기다립니다 |
| 클릭이 다른 요소에 가로막힘 | 로그인 직후의 전역 팝업이 화면을 덮고 있을 수 있습니다. snapshot으로 팝업을 찾아 닫습니다 |
| 스크롤바가 보이지 않음 | headless 브라우저는 overlay 스크롤바를 씁니다. `--headed` 또는 `headless: false`로 확인합니다 |
| 데스크톱 브라우저에서 iOS 화면 문제가 재현되지 않음 | WebKit 렌더링과 앱 WebView의 차이는 Chromium 기기 emulation으로 재현되지 않을 수 있습니다. 실기기나 시뮬레이터에서 확인합니다 |
| 오프라인 전환 뒤에도 WebSocket이 끊기지 않음 | Playwright의 `setOffline`은 이미 열린 WebSocket을 닫지 않습니다. `routeWebSocket`으로 연결을 직접 닫습니다 |
| 스트리밍 응답의 완료 시점을 알 수 없음 | 화면 대신 WebSocket 프레임이나 응답 스트림에서 완료를 뜻하는 메시지를 기다립니다 |
| playwright-cli `run-code`에서 앞 호출의 값이 사라짐 | 호출마다 실행 환경이 새로 만들어집니다. 중계 설정, 이동, 주입, 관찰을 한 호출에 묶습니다 |
| playwright-cli로 연 페이지가 로그인 화면으로 감 | `open` 뒤 `state-load`를 하고 다시 `goto`해야 상태가 적용됩니다 |
| 캐시나 미리 받기를 확인하는데 같은 이미지를 매번 서버에서 다시 받음 | Playwright `page.route`·`context.route`를 하나라도 걸면 브라우저 HTTP 캐시가 꺼집니다. 응답만 고정하려면 CDP `Fetch.enable`에 그 요청의 URL 패턴만 넘겨 가로챕니다. 캐시 사용 여부는 CDP `Network.requestServedFromCache`와 `Network.responseReceived`로 확인합니다 |
| 로컬에서 새로 연 페이지가 이미지를 다시 받음 | dev server는 보통 `max-age=0, must-revalidate`로 응답합니다. 새 페이지에서의 재사용은 배포 환경의 캐시 헤더로 확인합니다 |

## 관련 문서

- [제품 변경 검증](product-change-verification.md)
- [상호작용·로딩·콘텐츠 구현 규칙](interaction-implementation.md)
- [모바일 기기 검증](device-verification.md)
- [웹 접근성 기준](accessibility.md)
