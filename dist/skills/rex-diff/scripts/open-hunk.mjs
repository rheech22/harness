#!/usr/bin/env node
// Open a filtered git diff/commit/branch view with Hunk in a new Best Fit Rex split pane.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const DOC_EXCLUDES = [
  "**/*.md",
  "**/*.mdx",
  "**/*.txt",
  "**/*.rst",
  "**/docs/**",
];

const CONFIG_DATA_EXCLUDES = [
  "**/*.json",
  "**/*.jsonc",
  "**/*.yaml",
  "**/*.yml",
  "**/*.toml",
  "**/*.ini",
  "**/*.lock",
  "**/pnpm-lock.yaml",
  "**/package-lock.json",
  "**/yarn.lock",
  "**/bun.lockb",
  "**/uv.lock",
  "**/Cargo.lock",
  "**/Podfile.lock",
  "**/Gemfile.lock",
  "**/poetry.lock",
];

const TEST_EXCLUDES = [
  "**/*.test.*",
  "**/*.spec.*",
  "**/*_test.*",
  "**/test_*.*",
  "**/*.stories.*",
  "**/*.story.*",
  "**/*.snap",
  "**/test/**",
  "**/tests/**",
  "**/__tests__/**",
  "**/e2e/**",
  "**/fixtures/**",
  "**/mocks/**",
  "**/__mocks__/**",
  "**/.storybook/**",
];

const GENERATED_EXCLUDES = [
  "**/dist/**",
  "**/generated/**",
];

function die(message, code = 1) {
  process.stderr.write(`${message}\n`);
  process.exit(code);
}

function run(cmd, args, { cwd, input, allowFail = false } = {}) {
  try {
    return {
      ok: true,
      stdout: execFileSync(cmd, args, {
        cwd,
        input,
        encoding: "utf8",
        stdio: [input !== undefined ? "pipe" : "ignore", "pipe", "pipe"],
      }),
      stderr: "",
    };
  } catch (error) {
    if (!allowFail) throw error;
    return {
      ok: false,
      stdout: error.stdout?.toString?.("utf8") ?? "",
      stderr: error.stderr?.toString?.("utf8") ?? error.message ?? "",
    };
  }
}

function normalizeExcludeGlob(raw) {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith(":(") || trimmed.startsWith(":!")) return trimmed;
  const glob = trimmed.includes("/") || trimmed.startsWith("**/") ? trimmed : `**/${trimmed}`;
  return `:(exclude,glob)${glob}`;
}

export function buildExcludeSpecs({ codeOnly, includeTests, excludes }) {
  const patterns = [];
  if (codeOnly) {
    patterns.push(...DOC_EXCLUDES, ...CONFIG_DATA_EXCLUDES, ...GENERATED_EXCLUDES);
    if (!includeTests) patterns.push(...TEST_EXCLUDES);
  }
  for (const raw of excludes) {
    const spec = normalizeExcludeGlob(raw);
    if (spec) patterns.push(spec);
  }
  const seen = new Set();
  const out = [];
  for (const pat of patterns) {
    const spec = pat.startsWith(":(") || pat.startsWith(":!") ? pat : `:(exclude,glob)${pat}`;
    if (!seen.has(spec)) {
      seen.add(spec);
      out.push(spec);
    }
  }
  return out;
}

export function parseArgs(argv) {
  const opts = {
    cwd: process.cwd(),
    block: null,
    commit: null,
    range: null,
    branch: false,
    branchBase: null,
    committedOnly: false,
    staged: false,
    pr: null,
    fallbackHead: false,
    codeOnly: false,
    includeTests: false,
    excludes: [],
    excludeUntracked: false,
    mode: null,
    watch: false,
    agentNotes: false,
    notesStdin: false,
    notesFile: null,
    label: null,
    focus: true,
    dryRun: false,
    paths: [],
  };

  let afterDashDash = false;
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (afterDashDash) {
      opts.paths.push(arg);
      continue;
    }
    if (arg === "--") {
      afterDashDash = true;
      continue;
    }
    if (arg === "-h" || arg === "--help") {
      printHelp();
      process.exit(0);
    }
    if (arg === "--cwd") {
      opts.cwd = argv[++i] ?? die("--cwd requires a path");
    } else if (arg === "--block") {
      const block = argv[++i];
      if (!block?.trim() || block.startsWith("-")) die("--block requires a Rex pane ID");
      opts.block = block;
    } else if (arg === "--commit") {
      opts.commit = argv[++i] ?? die("--commit requires a ref");
    } else if (arg === "--range") {
      const first = argv[++i] ?? die("--range requires a ref or <from> <to>");
      if (first.includes("..")) {
        opts.range = [first];
      } else {
        const second = argv[++i] ?? die("--range <from> requires <to>");
        opts.range = [first, second];
      }
    } else if (arg === "--branch") {
      opts.branch = true;
      const next = argv[i + 1];
      if (next && !next.startsWith("-")) {
        opts.branchBase = argv[++i];
      }
    } else if (arg === "--committed-only") {
      opts.committedOnly = true;
    } else if (arg === "--staged" || arg === "--cached") {
      opts.staged = true;
    } else if (arg === "--pr") {
      opts.pr = argv[++i] ?? die("--pr requires a PR number or URL");
    } else if (arg === "--fallback-head") {
      opts.fallbackHead = true;
    } else if (arg === "--code-only") {
      opts.codeOnly = true;
    } else if (arg === "--include-tests") {
      opts.includeTests = true;
    } else if (arg === "--exclude") {
      opts.excludes.push(argv[++i] ?? die("--exclude requires a glob"));
    } else if (arg === "--exclude-untracked") {
      opts.excludeUntracked = true;
    } else if (arg === "--mode") {
      opts.mode = argv[++i] ?? die("--mode requires auto|split|unified");
    } else if (arg === "--watch") {
      opts.watch = true;
    } else if (arg === "--agent-notes") {
      opts.agentNotes = true;
    } else if (arg === "--notes-stdin") {
      opts.notesStdin = true;
      opts.agentNotes = true;
    } else if (arg === "--notes-file") {
      opts.notesFile = argv[++i] ?? die("--notes-file requires a path");
      opts.agentNotes = true;
    } else if (arg === "--label") {
      opts.label = argv[++i] ?? die("--label requires text");
    } else if (arg === "--no-focus") {
      opts.focus = false;
    } else if (arg === "--dry-run") {
      opts.dryRun = true;
    } else if (arg.startsWith("-")) {
      die(`unknown option: ${arg}`);
    } else {
      opts.paths.push(arg);
    }
  }

  const scopes = [
    opts.commit !== null,
    opts.range !== null,
    opts.branch,
    opts.staged,
    opts.pr !== null,
  ].filter(Boolean).length;
  if (scopes > 1) {
    die("specify at most one scope: --commit, --range, --branch, --staged, or --pr");
  }
  return opts;
}

function printHelp() {
  process.stdout.write(`Usage: open-hunk.mjs [options] [-- <paths...>]

Open Hunk in a new Best Fit Rex split pane.

Scopes (default: working tree diff):
  --commit <ref>         Show a single commit (hunk show <ref>)
  --range <from> <to>    Compare two revisions (or --range A..B / A...B)
  --branch [base]        Compare current branch from merge-base (auto-detects base)
  --committed-only       With --branch, compare <base>...HEAD only (exclude working tree)
  --staged               Show staged changes only
  --fallback-head        For working tree diff, fall back to HEAD commit if tree is clean
  --pr <num|url>         Show a GitHub PR via hunk gh pr

Filters:
  --code-only            Exclude docs, JSON/YAML/TOML/lockfiles, tests/stories, dist/generated
  --include-tests        With --code-only, keep test and story files
  --exclude <glob>       Exclude matching pathspec glob (repeatable)
  --exclude-untracked    Exclude untracked files from working tree diff

Pane & execution:
  --block <pane-id>      Split beside this Rex pane (default: REX_BLOCK)
  --cwd <dir>            Target git repository or worktree (default: cwd)
  --mode <mode>          Hunk layout mode: auto, split, unified
  --watch                Auto-reload diff on changes
  --agent-notes          Show agent notes panel on launch
  --notes-stdin          Read {"comments":[...]} JSON from stdin and apply after launch
  --notes-file <path>    Read {"comments":[...]} JSON from file and apply after launch
  --label <text>         Rex pane label
  --no-focus             Keep focus on current pane
  --dry-run              Print planned JSON without opening a pane
`);
}

function git(repoRoot, args, { allowFail = false } = {}) {
  return run("git", ["--no-optional-locks", "-C", repoRoot, ...args], { allowFail });
}

function resolveRepoRoot(cwd) {
  const res = run("git", ["--no-optional-locks", "-C", cwd, "rev-parse", "--show-toplevel"], {
    allowFail: true,
  });
  if (!res.ok) die(`not inside a git repository: ${cwd}`);
  return res.stdout.trim();
}

function normalizeUserPaths(repoRoot, cwd, rawPaths) {
  return rawPaths.map((p) => {
    if (p.startsWith(":(") || p.startsWith(":!")) return p;
    const abs = path.isAbsolute(p) ? path.resolve(p) : path.resolve(cwd, p);
    const rel = path.relative(repoRoot, abs);
    if (!rel || rel === ".") return ".";
    if (rel.startsWith("..")) return p;
    return rel.split(path.sep).join("/");
  });
}

function detectDefaultBase(repoRoot) {
  const sym = git(repoRoot, ["symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], {
    allowFail: true,
  });
  if (sym.ok && sym.stdout.trim()) return sym.stdout.trim();
  for (const ref of ["origin/main", "origin/master", "main", "master"]) {
    const check = git(repoRoot, ["rev-parse", "--verify", "--quiet", ref], { allowFail: true });
    if (check.ok) return ref;
  }
  die("could not detect default base branch; pass --branch <base>");
}

function buildPathspecs(includePaths, excludeSpecs) {
  if (includePaths.length === 0 && excludeSpecs.length === 0) return [];
  const base = includePaths.length > 0 ? includePaths : ["."];
  return [...base, ...excludeSpecs];
}

function listMatchedFiles(repoRoot, mode, args, pathspecs, { includeUntracked = false } = {}) {
  const tail = pathspecs.length > 0 ? ["--", ...pathspecs] : [];
  const files = new Set();

  if (mode === "show") {
    const res = git(repoRoot, ["show", "--pretty=format:", "--name-only", ...args, ...tail], {
      allowFail: true,
    });
    if (!res.ok) die(`git show failed: ${res.stderr.trim()}`);
    for (const line of res.stdout.split("\n")) {
      if (line.trim()) files.add(line.trim());
    }
    return [...files].sort();
  }

  const res = git(repoRoot, ["diff", "--name-only", ...args, ...tail], { allowFail: true });
  if (!res.ok) die(`git diff failed: ${res.stderr.trim()}`);
  for (const line of res.stdout.split("\n")) {
    if (line.trim()) files.add(line.trim());
  }

  if (includeUntracked) {
    const untracked = git(
      repoRoot,
      ["ls-files", "--others", "--exclude-standard", ...tail],
      { allowFail: true },
    );
    if (untracked.ok) {
      for (const line of untracked.stdout.split("\n")) {
        if (line.trim()) files.add(line.trim());
      }
    }
  }
  return [...files].sort();
}

function fitSplit(blockId) {
  const res = run(
    "rex",
    [
      "api",
      "call",
      "-s",
      blockId,
      "block.method",
      JSON.stringify({ block_id: blockId, method: "size", args: {} }),
    ],
    { allowFail: true },
  );
  if (!res.ok) return "right";
  try {
    const size = JSON.parse(res.stdout);
    const width = size.columns * size.cell_width_px;
    const height = size.rows * size.cell_height_px;
    if (width > 0 && height > 0) return width >= height ? "right" : "below";
  } catch {
    // fallback below
  }
  return "right";
}

function buildLabel(opts, effectiveScope) {
  if (opts.label) return opts.label;
  const suffix = opts.codeOnly ? " (code)" : "";
  if (effectiveScope === "pr") return `hunk: pr#${opts.pr}`;
  if (effectiveScope === "commit") return `hunk: ${opts.commit}${suffix}`;
  if (effectiveScope === "fallback-head") return `hunk: HEAD${suffix}`;
  if (effectiveScope === "range") return `hunk: range${suffix}`;
  if (effectiveScope === "branch") return `hunk: branch${suffix}`;
  if (effectiveScope === "staged") return `hunk: staged${suffix}`;
  if (opts.paths.length > 0) return `hunk: turn${suffix}`;
  return `hunk: diff${suffix}`;
}

export function planHunkCommand(opts) {
  const repoRoot = resolveRepoRoot(opts.cwd);
  const includePaths = normalizeUserPaths(repoRoot, opts.cwd, opts.paths);
  const excludeSpecs = buildExcludeSpecs(opts);
  const pathspecs = buildPathspecs(includePaths, excludeSpecs);

  const commonFlags = [];
  if (opts.mode) commonFlags.push("--mode", opts.mode);
  if (opts.watch) commonFlags.push("--watch");
  if (opts.agentNotes) commonFlags.push("--agent-notes");

  if (opts.pr !== null) {
    return {
      repoRoot,
      effectiveScope: "pr",
      filesMatched: null,
      hunkArgs: ["gh", "pr", opts.pr, ...commonFlags],
    };
  }

  if (opts.commit !== null) {
    const filesMatched = listMatchedFiles(repoRoot, "show", [opts.commit], pathspecs);
    return {
      repoRoot,
      effectiveScope: "commit",
      filesMatched,
      hunkArgs: [
        "show",
        ...commonFlags,
        opts.commit,
        ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
      ],
    };
  }

  if (opts.range !== null) {
    const filesMatched = listMatchedFiles(repoRoot, "diff", opts.range, pathspecs);
    return {
      repoRoot,
      effectiveScope: "range",
      filesMatched,
      hunkArgs: [
        "diff",
        ...commonFlags,
        ...opts.range,
        ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
      ],
    };
  }

  if (opts.branch) {
    const base = opts.branchBase || detectDefaultBase(repoRoot);
    if (opts.committedOnly) {
      const rangeSpec = `${base}...HEAD`;
      const filesMatched = listMatchedFiles(repoRoot, "diff", [rangeSpec], pathspecs);
      return {
        repoRoot,
        effectiveScope: "branch",
        filesMatched,
        hunkArgs: [
          "diff",
          ...commonFlags,
          rangeSpec,
          ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
        ],
      };
    }
    const mb = git(repoRoot, ["merge-base", base, "HEAD"], { allowFail: true });
    if (!mb.ok) die(`git merge-base ${base} HEAD failed: ${mb.stderr.trim()}`);
    const mergeBase = mb.stdout.trim();
    const filesMatched = listMatchedFiles(repoRoot, "diff", [mergeBase], pathspecs, {
      includeUntracked: !opts.excludeUntracked,
    });
    return {
      repoRoot,
      effectiveScope: "branch",
      filesMatched,
      hunkArgs: [
        "diff",
        ...commonFlags,
        ...(opts.excludeUntracked ? ["--exclude-untracked"] : []),
        mergeBase,
        ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
      ],
    };
  }

  if (opts.staged) {
    const filesMatched = listMatchedFiles(repoRoot, "diff", ["--cached"], pathspecs);
    return {
      repoRoot,
      effectiveScope: "staged",
      filesMatched,
      hunkArgs: [
        "diff",
        ...commonFlags,
        "--staged",
        ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
      ],
    };
  }

  // Default: working tree diff (with optional --fallback-head when tree is clean)
  const workingFiles = listMatchedFiles(repoRoot, "diff", [], pathspecs, {
    includeUntracked: !opts.excludeUntracked,
  });
  if (workingFiles.length === 0 && opts.fallbackHead) {
    const headFiles = listMatchedFiles(repoRoot, "show", ["HEAD"], pathspecs);
    return {
      repoRoot,
      effectiveScope: "fallback-head",
      filesMatched: headFiles,
      hunkArgs: [
        "show",
        ...commonFlags,
        "HEAD",
        ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
      ],
    };
  }

  return {
    repoRoot,
    effectiveScope: "diff",
    filesMatched: workingFiles,
    hunkArgs: [
      "diff",
      ...commonFlags,
      ...(opts.excludeUntracked ? ["--exclude-untracked"] : []),
      ...(pathspecs.length > 0 ? ["--", ...pathspecs] : []),
    ],
  };
}

function loadNotesPayload(opts) {
  if (!opts.notesStdin && !opts.notesFile) return null;
  const raw = opts.notesFile
    ? fs.readFileSync(opts.notesFile, "utf8")
    : fs.readFileSync(0, "utf8");
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    die(`invalid notes JSON: ${error.message}`);
  }
  if (!parsed || !Array.isArray(parsed.comments)) {
    die('notes JSON must be an object with a "comments" array');
  }
  return { raw: JSON.stringify(parsed), count: parsed.comments.length };
}

function listHunkSessions() {
  const res = run("hunk", ["session", "list", "--json"], { allowFail: true });
  if (!res.ok) return [];
  try {
    const parsed = JSON.parse(res.stdout);
    return Array.isArray(parsed.sessions) ? parsed.sessions : [];
  } catch {
    return [];
  }
}

function sleepSync(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

function waitForNewHunkSession(beforeIds, repoRoot, timeoutMs = 4000) {
  const canonicalRepo = fs.realpathSync(repoRoot);
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    for (const session of listHunkSessions()) {
      if (!session?.sessionId || beforeIds.has(session.sessionId)) continue;
      try {
        if (session.repoRoot && fs.realpathSync(session.repoRoot) === canonicalRepo) {
          return session.sessionId;
        }
      } catch {
        if (session.repoRoot === repoRoot) return session.sessionId;
      }
    }
    sleepSync(150);
  }
  return null;
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  const blockId = opts.block ?? process.env.REX_BLOCK ?? "";
  const notes = loadNotesPayload(opts);

  if (!opts.dryRun) {
    if (!blockId) die("no Rex pane selected; pass --block <pane-id> or set REX_BLOCK");
    if (!run("which", ["hunk"], { allowFail: true }).ok) {
      die("hunk is not on PATH");
    }
    if (!run("which", ["rex"], { allowFail: true }).ok) {
      die("rex is not on PATH");
    }
  }

  const plan = planHunkCommand(opts);
  const label = buildLabel(opts, plan.effectiveScope);

  if (Array.isArray(plan.filesMatched) && plan.filesMatched.length === 0) {
    process.stdout.write(
      `${JSON.stringify(
        {
          ok: false,
          empty: true,
          scope: plan.effectiveScope,
          repo: plan.repoRoot,
          code_only: opts.codeOnly,
          reason: opts.codeOnly || opts.excludes.length > 0
            ? "no matching changes after applying exclude filters"
            : "no changes found in the requested scope",
        },
        null,
        2,
      )}\n`,
    );
    return;
  }

  const split = blockId ? fitSplit(blockId) : "right";
  const fullCommand = ["hunk", ...plan.hunkArgs];

  if (opts.dryRun) {
    process.stdout.write(
      `${JSON.stringify(
        {
          ok: true,
          dry_run: true,
          scope: plan.effectiveScope,
          repo: plan.repoRoot,
          split,
          label,
          files_matched: plan.filesMatched,
          notes_count: notes?.count ?? 0,
          command: fullCommand,
        },
        null,
        2,
      )}\n`,
    );
    return;
  }

  const beforeSessionIds = notes
    ? new Set(listHunkSessions().map((s) => s.sessionId).filter(Boolean))
    : null;

  const splitRes = run("rex", [
    "split",
    "-b",
    blockId,
    "--split",
    split,
    `--focus=${opts.focus}`,
    "--cwd",
    plan.repoRoot,
    "--label",
    label,
    "--json",
    "--",
    ...fullCommand,
  ]);
  const created = JSON.parse(splitRes.stdout);
  const newBlock = created.block_ids?.[0] ?? created.block_id ?? null;

  let sessionId = null;
  let commentsApplied = 0;
  let commentsError = null;
  if (notes && notes.count > 0) {
    sessionId = waitForNewHunkSession(beforeSessionIds, plan.repoRoot);
    if (!sessionId) {
      commentsError = "timed out waiting for new Hunk session to register";
    } else {
      const applyRes = run(
        "hunk",
        ["session", "comment", "apply", sessionId, "--stdin", "--focus", "--json"],
        { input: notes.raw, allowFail: true },
      );
      if (applyRes.ok) {
        commentsApplied = notes.count;
      } else {
        commentsError = (applyRes.stderr || applyRes.stdout || "comment apply failed").trim();
      }
    }
  }

  process.stdout.write(
    `${JSON.stringify(
      {
        ok: true,
        block_id: newBlock,
        session_id: sessionId,
        scope: plan.effectiveScope,
        repo: plan.repoRoot,
        split,
        label,
        files_matched: plan.filesMatched,
        comments_applied: commentsApplied,
        ...(commentsError ? { comments_error: commentsError } : {}),
        command: fullCommand,
      },
      null,
      2,
    )}\n`,
  );
}

const isMain =
  process.argv[1] &&
  fs.realpathSync(fileURLToPath(import.meta.url)) === fs.realpathSync(path.resolve(process.argv[1]));
if (isMain) {
  main();
}
