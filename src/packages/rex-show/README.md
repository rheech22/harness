# rex-show

Show files, Markdown and URLs in a [terminal-browser](https://terminal-browser.com) pane beside your
[Rex](https://www.superlogical.com/rex) pane. Built for coding agents, whose shells have no TTY: the
browser runs inside a pane created with `rex split`, and later calls reuse that pane.

```bash
uv tool install 'rex-show @ git+https://github.com/rheech22/harness@rex-show-v0.1.0#subdirectory=dist/packages/rex-show'

show notes.md        # Markdown is rendered to HTML in ~/.cache/rex-show
show page.html
show localhost:3000
show --close
```

Requires Rex (run inside a Rex pane) and terminal-browser 0.16 or later. `SKILL.md` tells agents
when and how to use it.

Markdown previews render fenced `mermaid` blocks as diagrams. The browser loads a fixed Mermaid
build from jsDelivr only for documents with diagrams. The source stays readable if the library
cannot load or an individual diagram cannot be rendered.

## Development

```bash
cd src/packages/rex-show
uv run python -m unittest discover -s tests
```
