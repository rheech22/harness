import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { renderConfig } from "../configure.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const plain = (text) => text.replace(/\x1b\[[0-9;]*m/g, "");

function repo(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "harness-statusline-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const git = (...args) => execFileSync("git", ["-C", dir, "-c", "user.name=t", "-c", "user.email=t@t", ...args], { stdio: "ignore" });
  git("init", "-q", "-b", "feature");
  fs.writeFileSync(path.join(dir, "a.txt"), "a");
  git("add", "a.txt"); git("commit", "-q", "-m", "init");
  return dir;
}

// 실제 설정 원본의 명령을 그대로 실행해 렌더링된 경로까지 확인한다.
function runRaw(input, runtime = "claude") {
  const { statusLine } = renderConfig(fs.readFileSync(path.join(root, `src/adapters/${runtime}/settings.json`), "utf8"));
  const result = spawnSync("/bin/sh", ["-c", statusLine.command], { input, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout.trimEnd();
}

const run = (input, runtime = "claude") => plain(runRaw(input, runtime));

test("shows folder, branch, model and context usage", (t) => {
  const dir = repo(t);
  const input = { workspace: { current_dir: dir }, model: { display_name: "Opus 5.5" }, context_window: { used_percentage: 23.6 } };
  assert.equal(run(JSON.stringify(input)), `${path.basename(dir)} · feature · Opus 5.5 · ctx 24%`);
});

test("marks tracked changes and ignores untracked files", (t) => {
  const dir = repo(t);
  fs.writeFileSync(path.join(dir, "new.txt"), "untracked");
  assert.equal(run(JSON.stringify({ cwd: dir })), `${path.basename(dir)} · feature`);
  fs.writeFileSync(path.join(dir, "a.txt"), "changed");
  assert.equal(run(JSON.stringify({ cwd: dir })), `${path.basename(dir)} · feature*`);
});

test("skips what the input or the folder does not provide", (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "harness-statusline-plain-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  assert.equal(run(JSON.stringify({ cwd: dir, model: { display_name: "Haiku" }, context_window: { used_percentage: null } })), `${path.basename(dir)} · Haiku`);
  assert.equal(run("not json"), "");
});

test("gemini statusline renders workspace, vcs, model, context and remaining quota", (t) => {
  const dir = repo(t);
  const input = {
    workspace: { current_dir: dir },
    model: { display_name: "Gemini 4" },
    context_window: { used_percentage: 10.4 },
    quota: {
      "gemini-weekly": { remaining_fraction: 0.914 },
      "gemini-5h": { remaining_fraction: 0.752 },
      "claude-weekly": { remaining_fraction: 1 },
      "gemini-disabled": { remaining_fraction: 0.2, disabled: true },
    },
  };
  assert.equal(run(JSON.stringify(input), "gemini"), `${path.basename(dir)} · feature · Gemini 4 · ctx 10% · 5h 75% · 7d 91%`);
  assert.equal(run(JSON.stringify({ cwd: "/tmp/demo", vcs: { branch: "main", dirty: true }, model: { id: "gemini-pro" } }), "gemini"), "demo · main* · gemini-pro");
  assert.equal(run("not json", "gemini"), "");
});

test("statusline colors reflect branch cleanliness, context thresholds and quota levels", () => {
  const warn = runRaw(JSON.stringify({
    cwd: "/tmp/demo",
    vcs: { branch: "main", dirty: true },
    model: { display_name: "Gemini 4" },
    context_window: { used_percentage: 82 },
    quota: { "gemini-5h": { remaining_fraction: 0.15 }, "gemini-7d": { remaining_fraction: 0.4 } },
  }), "gemini");
  assert.match(warn, /\x1b\[36mdemo\x1b\[0m/);
  assert.match(warn, /\x1b\[33mmain\*\x1b\[0m/);
  assert.match(warn, /\x1b\[1mGemini 4\x1b\[0m/);
  assert.match(warn, /\x1b\[31mctx 82%\x1b\[0m/);
  assert.match(warn, /\x1b\[31m5h 15%\x1b\[0m/);
  assert.match(warn, /\x1b\[33m7d 40%\x1b\[0m/);
});
