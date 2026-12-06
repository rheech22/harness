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
- Claude Code deletes conversations older than 30 days, so its history only reaches that far back.

Nothing leaves the machine except the request for the price table.

## Claude Code limits

Claude Code passes subscription limits only to its status line. Save them from your status line command:

```js
// input is the JSON Claude Code writes to the status line's stdin
if (input.rate_limits) fs.writeFileSync(`${os.homedir()}/.cache/agent-usage/claude-limits.json`,
  JSON.stringify({ captured_at: new Date().toISOString(), rate_limits: input.rate_limits }));
```

Without it the limits view shows Claude Code as not reported.
