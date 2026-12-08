import tempfile
import unittest
from pathlib import Path

from rex_show.cli import ShowError, pick_browser, to_url, window_of
from rex_show.render import render_markdown, title_of

VIEW = {
    "windows": [
        {"window_id": "window:a", "layers": [{"blocks": [{"block_id": "block:me"}, {"block_id": "block:web"}]}]},
        {"window_id": "window:b", "layers": [{"blocks": [{"block_id": "block:other"}]}]},
    ]
}


class ToUrlTest(unittest.TestCase):
    def test_existing_path_becomes_encoded_file_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "my report.html"
            page.write_text("x")
            self.assertEqual(to_url("my report.html", cwd=Path(tmp)), "file://" + str(page.resolve()).replace(" ", "%20"))

    def test_urls_pass_through(self):
        for url in ("https://example.com/a?b=1", "localhost:3000", "example.com"):
            self.assertEqual(to_url(url, cwd=Path("/nonexistent")), url)

    def test_missing_bare_name_is_an_error(self):
        with self.assertRaises(ShowError):
            to_url("missing", cwd=Path("/nonexistent"))


class BrowserPickTest(unittest.TestCase):
    def test_window_of_finds_the_tab_holding_a_block(self):
        self.assertEqual(window_of(VIEW, "block:other")["window_id"], "window:b")
        self.assertIsNone(window_of(VIEW, "block:gone"))

    def test_picks_browser_whose_pane_exists_in_the_tab(self):
        listing = {"browsers": [{"key": "1-1", "pane": {"tab": "window:a", "pane": "block:web"}}]}
        self.assertEqual(pick_browser(listing, VIEW["windows"][0]), ("1-1", "block:web"))

    def test_ignores_browser_reporting_a_pane_rex_never_created(self):
        listing = {"browsers": [{"key": "1-1", "pane": {"tab": "window:a", "pane": "block:orphan"}}]}
        self.assertIsNone(pick_browser(listing, VIEW["windows"][0]))

    def test_ignores_browser_in_another_tab(self):
        listing = {"browsers": [{"key": "1-1", "pane": {"tab": "window:b", "pane": "block:other"}}]}
        self.assertIsNone(pick_browser(listing, VIEW["windows"][0]))


class RenderTest(unittest.TestCase):
    SOURCE = (
        "# 설정 정리\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n\n"
        "```lua\nlocal x = 1\n```\n\n- [x] done\n- [ ] todo\n- plain\n"
    )

    def test_title_is_first_heading(self):
        self.assertEqual(title_of(self.SOURCE, "fallback"), "설정 정리")
        self.assertEqual(title_of("no heading", "fallback"), "fallback")

    def test_renders_tables_code_and_task_lists(self):
        page = render_markdown(self.SOURCE)
        self.assertIn("<title>설정 정리</title>", page)
        self.assertIn("<table>", page)
        self.assertIn('class="hl"', page)
        self.assertEqual(page.count('type="checkbox"'), 2)
        self.assertEqual(page.count("checked"), 1)
        self.assertIn("<li>plain</li>", page)

    def test_page_names_a_korean_font(self):
        self.assertIn("Apple SD Gothic Neo", render_markdown("text"))

    def test_title_is_escaped(self):
        self.assertIn("<title>a &lt;b&gt;</title>", render_markdown("# a <b>"))

    def test_mermaid_fences_keep_escaped_source_and_load_renderer_once(self):
        page = render_markdown('~~~mermaid\nflowchart LR\nA["수집 < 탐색"] --> B\n~~~\n\n'
                               "```text\nplain\n```\n\n```Mermaid\nsequenceDiagram\n~~~\n```\n")
        self.assertEqual(page.count('<pre><code class="language-mermaid">'), 2)
        self.assertIn("수집 &lt; 탐색", page)
        self.assertEqual(page.count('src="https://cdn.jsdelivr.net/npm/mermaid@'), 1)
        self.assertIn('securityLevel: "strict"', page)

    def test_literal_mermaid_example_in_a_code_fence_stays_code(self):
        page = render_markdown("````markdown\n```mermaid\nflowchart LR\nA --> B\n```\n````\n")
        self.assertNotIn('class="language-mermaid"', page)
        self.assertNotIn("mermaid.min.js", page)


if __name__ == "__main__":
    unittest.main()
