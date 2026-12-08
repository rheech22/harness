---
name: rex-show
description: Show a result beside the conversation as a rendered page in a terminal-browser pane, and take the user's pointed feedback back. Use whenever you present a Mermaid diagram in Rex, when a result reads better rendered than as terminal text, or when the user asks to preview a page or document. Use rex-diff for git/code diffs and chat for short prose or sessions outside Rex.
---

# rex-show

`show` opens a file, a Markdown document or a URL in a [terminal-browser](https://terminal-browser.com)
pane on the right of your Rex pane, and reuses that pane on later calls. The user can point at any
element with `ctrl+g` (grab), which sends its HTML, a CSS selector and a screenshot back into your
prompt.

## Prerequisites

- [Rex](https://www.superlogical.com/rex): the session runs in a Rex pane, so `REX_BLOCK` is set.
- [terminal-browser](https://terminal-browser.com) 0.16 or later on `PATH`.
- The `show` command:

```bash
uv tool install 'rex-show @ git+https://github.com/rheech22/harness@rex-show-v0.1.0#subdirectory=dist/packages/rex-show'
```

If any of these is missing, `show` exits with an error naming it. Then answer in chat and tell the
user what is missing; do not try to install Rex or terminal-browser yourself.

## When to show

Show when reading the result in the terminal would be the hard part:

- a table wider or longer than a screen, or several related tables
- any Mermaid diagram, even when the surrounding explanation is short
- a Markdown write-up: a plan, a summary of findings, a design note
- an HTML report made with html-report, or any page you generated
- images and screenshots, especially several to compare
- a running app (`show localhost:3000`) or a page the user asked to see

Keep the conclusion in chat. When presenting Mermaid, write a Markdown file with a fenced
`mermaid` block, pass that file to `show`, and summarize the diagram in chat. If the pane is
unavailable, keep the explanation readable in chat and link the Markdown file. For other short
answers or single code snippets, use chat.

## Commands

```bash
show report.md          # render Markdown to HTML, then show it
show page.html          # any local file: HTML, image, PDF
show https://example.com
show --new notes.md     # always open another pane instead of reusing
show --close            # close this tab's browser pane
```

- Write generated files under `~/.cache/rex-show/` unless they belong in the project.
- Generated HTML must set a Korean-capable font stack (for example `"Apple SD Gothic Neo"`), or
  Korean text falls back to a serif font. Rendered Markdown already does.
- Call `show` again with a new file to replace what is on screen; it navigates the same pane.

Do not call `terminal-browser open` or `terminal-browser new-tab` directly from your shell. Your
shell has no TTY, so `open --split` fails and `new-tab` can leave a browser without a visible pane.
`show` avoids both by starting the browser inside a pane created with `rex split`.

## Feedback from the page

When the user grabs an element, the prompt contains a block like:

```text
[<p id="msg">…</p> selector: #msg]
```

followed by a screenshot. Treat the selector as the reference for "this". To read more around it:

```bash
terminal-browser action -- eval "document.querySelector('#msg').closest('section').innerText"
terminal-browser action -- snapshot
terminal-browser action done   # clear the "agent is acting" indicator when finished
```

If the user selected text instead, read it with
`terminal-browser action -- eval "window.getSelection().toString()"`.
