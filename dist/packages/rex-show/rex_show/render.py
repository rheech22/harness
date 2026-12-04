"""Render Markdown to a standalone, light-themed HTML page."""

from __future__ import annotations

import html
import re
from pathlib import Path

import markdown
from pygments.formatters import HtmlFormatter

_EXTENSIONS = ["tables", "fenced_code", "codehilite", "sane_lists"]
_EXTENSION_CONFIGS = {"codehilite": {"css_class": "hl", "guess_lang": False}}

_TASK = re.compile(r"<li>\[([ xX])\]\s*")

_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0; background: #fff; color: #1f2328;
  font: 16px/1.65 -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo",
        "Pretendard", "Noto Sans KR", "Helvetica Neue", sans-serif;
  -webkit-font-smoothing: antialiased;
}
main { max-width: 860px; margin: 0 auto; padding: 32px 28px 80px; }
h1, h2, h3, h4 { line-height: 1.3; margin: 1.6em 0 .6em; font-weight: 650; }
h1 { font-size: 1.9em; margin-top: .2em; padding-bottom: .3em; border-bottom: 1px solid #d1d9e0; }
h2 { font-size: 1.45em; padding-bottom: .25em; border-bottom: 1px solid #e5e9ee; }
h3 { font-size: 1.2em; }
p, ul, ol, table, pre, blockquote, .hl { margin: 0 0 1em; }
a { color: #0969da; text-decoration: none; }
a:hover { text-decoration: underline; }
code, pre { font-family: "SF Mono", ui-monospace, Menlo, "D2Coding", monospace; font-size: .88em; }
:not(pre) > code { background: #eff2f5; padding: .15em .4em; border-radius: 5px; }
pre { background: #f6f8fa; border: 1px solid #e5e9ee; border-radius: 8px; padding: 14px 16px; overflow-x: auto; line-height: 1.5; }
.hl pre { margin: 0; }
blockquote { border-left: 4px solid #d1d9e0; color: #59636e; padding: 0 1em; margin-left: 0; }
table { border-collapse: collapse; display: block; overflow-x: auto; }
th, td { border: 1px solid #d1d9e0; padding: 6px 12px; text-align: left; vertical-align: top; }
th { background: #f6f8fa; font-weight: 600; }
tr:nth-child(2n) td { background: #fafbfc; }
img { max-width: 100%; }
hr { border: 0; border-top: 1px solid #d1d9e0; margin: 2em 0; }
li + li { margin-top: .25em; }
li.task { list-style: none; margin-left: -1.3em; }
li.task input { margin-right: .45em; }
"""


def title_of(source: str, fallback: str) -> str:
    """The first level-one heading, or the fallback."""
    match = re.search(r"^#\s+(.+?)\s*#*\s*$", source, re.MULTILINE)
    return match.group(1) if match else fallback


def render_markdown(source: str, fallback_title: str = "Document") -> str:
    """Return a complete HTML document for a Markdown string."""
    body = markdown.markdown(source, extensions=_EXTENSIONS, extension_configs=_EXTENSION_CONFIGS)
    body = _TASK.sub(
        lambda m: '<li class="task"><input type="checkbox" disabled'
        + (" checked" if m.group(1) != " " else "")
        + ">",
        body,
    )
    code_css = HtmlFormatter(style="default").get_style_defs(".hl")
    title = html.escape(title_of(source, fallback_title))
    return (
        "<!doctype html>\n"
        '<html lang="ko"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title><style>{_CSS}\n{code_css}</style></head>\n"
        f"<body><main>\n{body}\n</main></body></html>\n"
    )


def render_markdown_file(path: Path, out: Path) -> Path:
    """Render a Markdown file to out and return out."""
    out.write_text(render_markdown(path.read_text(encoding="utf-8"), path.name), encoding="utf-8")
    return out
