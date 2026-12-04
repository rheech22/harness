import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { renderConfig } from "../configure.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const modsDir = path.join(root, "src/adapters/claude/mods");
const mods = fs.readdirSync(modsDir).filter((name) => fs.existsSync(path.join(modsDir, name, ".claude-plugin/plugin.json")));

test("the Claude settings load every mod folder and nothing else", () => {
  const settings = renderConfig(fs.readFileSync(path.join(root, "src/adapters/claude/settings.json"), "utf8"));
  const dirs = settings.env.CLAUDE_CODE_PLUGIN_DIRS.split(":").map((dir) => path.basename(dir)).sort();
  assert.deepEqual(dirs, [...mods].sort());
});

test("each mod's manifest name matches its folder", () => {
  for (const name of mods) {
    const manifest = JSON.parse(fs.readFileSync(path.join(modsDir, name, ".claude-plugin/plugin.json"), "utf8"));
    assert.equal(manifest.name, name);
  }
});

// claude plugin validate는 Claude Code가 설치된 머신에서만 돌릴 수 있다.
const hasClaude = spawnSync("claude", ["--version"], { stdio: "ignore" }).status === 0;
test("each mod passes claude plugin validate", { skip: !hasClaude && "claude CLI not installed" }, () => {
  for (const name of mods) {
    const result = spawnSync("claude", ["plugin", "validate", path.join(modsDir, name)], { encoding: "utf8" });
    assert.match(result.stdout + result.stderr, /Validation passed/, `${name}:\n${result.stdout}${result.stderr}`);
  }
});
