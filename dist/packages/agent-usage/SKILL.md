---
name: agent-usage
description: Use when the user asks how many tokens, how much API-equivalent cost, or how much of their subscription limits Claude Code, Codex or Antigravity have used, or asks to see the usage dashboard. Reads local history with the agent-usage CLI. Do not use for questions about a single session's context window.
---

# agent-usage

`agent-usage` reads the local history of Claude Code, Codex and Antigravity and reports tokens,
API-equivalent cost and subscription limits.

## Commands

```bash
agent-usage json            # the data, as JSON; answer questions from this
agent-usage float           # inside a Rex pane (REX_BLOCK is set): toggle the dashboard in a floating pane
agent-usage open            # show the dashboard in this terminal with terminal-browser
agent-usage                 # write the dashboard page and print its path
```

If `agent-usage` is missing, tell the user to install it:

```bash
uv tool install 'agent-usage @ git+https://github.com/rheech22/harness@agent-usage-v0.1.0#subdirectory=dist/packages/agent-usage'
```

## Reading `agent-usage json`

- `daily` and `hourly` rows follow `columns`: bucket start (epoch ms, local time), provider, model,
  uncached input, cached input, cache write, output, reasoning (part of output), cost in USD, calls,
  calls without a price.
- `limits` holds one entry per window: provider, name, `used_percent`, `resets_at` and `captured_at`
  in epoch ms.
- `unpriced_models` lists models the price table does not know; their cost is not counted.

When you report numbers:

- Call the cost "API-equivalent cost". It is what the tokens would cost through the API, not the
  subscription bill.
- Say when limits were captured. Claude Code limits are as fresh as the last status line update; if
  Claude Code has no entry, its status line has not saved limits.
- Claude Code deletes conversations older than 30 days, so a longer range undercounts it.
