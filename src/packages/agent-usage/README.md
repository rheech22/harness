# agent-usage

Token usage, API-equivalent cost and subscription limits for Claude Code, Codex and Antigravity,
read from their local history and shown as one dashboard page.

```bash
agent-usage            # write ~/.cache/agent-usage/dashboard.html and print its path
agent-usage open       # show the dashboard in terminal-browser and refresh in the background
agent-usage float      # inside a Rex pane: toggle the dashboard in a floating pane
agent-usage json       # print the data the page is built from
```

Options: `--out PATH`, `--no-fetch` (use the cached price table), `--no-limits` (skip the `agy` call).

The page has three views, cost (`C`), tokens (`T`) and limits (`L`), over 24 hours, 7, 30 or 90 days
(`1`–`4`). Click a provider in the legend to hide or show it.

`open` and `float` show the last collected data while a spinner beside the timestamp indicates
that a refresh is running. The current view and filters stay selected when the numbers update.
If collection fails, the last successful data stays visible.

## Install

```bash
uv tool install 'agent-usage @ git+https://github.com/rheech22/harness@agent-usage-v0.1.0#subdirectory=dist/packages/agent-usage'
```

Python 3.11 or later, no dependencies. `open` and `float` need
[terminal-browser](https://terminal-browser.com); `float` needs [Rex](https://www.superlogical.com/rex).

## Where the numbers come from

| Provider | Usage history | Subscription limits |
| --- | --- | --- |
| Claude Code | assistant messages in `~/.claude/projects/**/*.jsonl` (`CLAUDE_CONFIG_DIR`) | `~/.cache/agent-usage/claude-limits.json`, which a status line writes from the `rate_limits` Claude Code passes it |
| Codex | `token_usage_record` lines, or `token_count` events in older files, in `~/.codex/sessions/**/*.jsonl` (`CODEX_HOME`) | the latest `rate_limits` in those files |
| Antigravity | conversation databases under `~/.gemini/antigravity*` (`ANTIGRAVITY_DATA_DIR`) | `agy usage --json` |

- Copies of one model call (streamed lines, resumed or forked sessions) are merged by call id, keeping the
  largest value of each token field.
- Cost uses [LiteLLM's public price table](https://github.com/BerriAI/litellm), cached for a day in
  `~/.cache/agent-usage/prices.json`. It is the API-equivalent cost, not a subscription bill. Models the table
  does not list are counted as unpriced.
- Cache hit rate is cached input over all input, with cache writes counted as misses.
- Claude Code deletes conversations older than 30 days, so history deleted before the first collection is unavailable. Collected calls remain in the ledger.

## 여러 환경 집계

각 Mac에 이 버전의 `agent-usage`를 설치하고 다음 명령을 실행합니다.

```bash
agent-usage install-collector
```

로그인한 동안 launchd가 5분마다 기록을 수집합니다.
첫 실행은 전체 이력을 읽고, 이후에는 변경된 파일만 다시 읽습니다. 잠자기나 로그아웃 중에는 수집하지 않습니다.
새 환경도 수집기를 설치하고 집계하는 Mac의 Rex host 목록에 등록하면 다음 수집부터 포함됩니다.
수집기는 `~/.cache/agent-usage/snapshot.json`을 내보내며, 집계하는 Mac이 Rex 파일 전송으로 읽습니다.
동시에 자기 스냅샷을 상대의 `inbox/`에 전달하므로 역방향 host 등록 없이 상대 대시보드에도 포함됩니다.
받은 스냅샷은 다음 수집 때 반영되며, 추가 전달이 없으면 마지막 기록을 유지합니다.
원격에 Rex session이 하나 이상 있어야 합니다. 이전 버전에는 수집기가 없어 업데이트가 필요합니다.

상단에서 `All hosts` 또는 개별 host를 고릅니다. 전체 사용량은 호출 ID로 중복을 제거합니다.
`All hosts`의 구독 한도는 host별 섹션으로 표시합니다. 계정 식별 정보가 없으므로 합산하지 않습니다. 같은 계정의 한도를 합산하지 않습니다.
연결 상태와 수집 시각을 함께 표시하고, 15분 이상 지난 기록은 `stale`로 표시합니다.

연결 실패 시 마지막 사용량을 유지하고 재연결 시 누락된 호출을 가져옵니다.
Rex에서 host를 삭제하면 수집을 중지하지만 기존 이력은 남습니다.
호출 기록은 `~/.cache/agent-usage/hosts.sqlite3`, 환경 ID는 같은 폴더의 `host-id`에 보관합니다.
이 ID 파일을 다른 환경에 복사하지 않습니다. 처음 수집하기 전에 삭제된 대화는 복구할 수 없습니다.

전송 대상은 호출 ID, 세션 ID, 모델, 시각, 토큰 수, 비용과 구독 사용량입니다.
대화 본문과 인증 정보는 스냅샷에 포함하지 않습니다. 가격표와 계정 사용량 조회에는 네트워크를 사용합니다.

수집기를 중지하려면 `launchctl bootout gui/$(id -u)/dev.agent-usage.collector`를 실행합니다.
자동 시작도 해제하려면 `~/Library/LaunchAgents/dev.agent-usage.collector.plist`를 삭제합니다.
호스트 캐시는 유지됩니다.

## Claude Code limits

Claude Code passes subscription limits only to its status line. Save them from your status line command:

```js
// input is the JSON Claude Code writes to the status line's stdin
if (input.rate_limits) fs.writeFileSync(`${os.homedir()}/.cache/agent-usage/claude-limits.json`,
  JSON.stringify({ captured_at: new Date().toISOString(), rate_limits: input.rate_limits }));
```

Without it the limits view shows Claude Code as not reported.

## 파서 변경 시 주의

파서의 계산 방식이나 호출 키를 바꾸면 `scan_cache.PARSER_VERSION`을 올려 기존 파일을 다시 읽게 합니다.
영속 ledger는 기존 호출의 최대 토큰 값을 유지하므로, 과대 집계 수정이나 호출 키 변경에는 별도의 데이터 migration이 필요합니다.
캐시 버전만 올려서는 기존 ledger가 교정되지 않습니다. 삭제된 대화의 유일한 기록일 수 있으므로 ledger를 임의로 초기화하지 않습니다.
