# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [SemVer](https://semver.org).

## [Unreleased]

### Added
- Render Mermaid diagrams in Markdown previews and route Mermaid explanations to `show` in Rex.

## [0.1.0] - 2026-12-04

### Added
- `show <file|url>` opens a terminal-browser pane on the right of the current Rex pane, or
  navigates the browser pane already in the tab. `--new` forces a new pane, `--close` closes it.
- Markdown files are rendered to a light, Korean-ready HTML page with tables, task lists and
  highlighted code.
- Agent skill describing when to show results and how to read grab feedback.
