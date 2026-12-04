// Antigravity CLI statusLine: 폴더 · git 브랜치 · 모델 · 컨텍스트 · 잔여 할당량을 한 줄로 그린다.
// stdin으로 받은 세션 JSON에 없는 항목은 건너뛴다.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";

const ansi = (code, text) => `\x1b[${code}m${text}\x1b[0m`;
const dim = (text) => ansi(2, text);
const bold = (text) => ansi(1, text);
const cyan = (text) => ansi(36, text);
const magenta = (text) => ansi(35, text);
const green = (text) => ansi(32, text);
const yellow = (text) => ansi(33, text);
const red = (text) => ansi(31, text);

function readInput() {
  try {
    const value = JSON.parse(fs.readFileSync(0, "utf8"));
    return value !== null && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
}

function git(dir, args) {
  try {
    return execFileSync("git", ["--no-optional-locks", "-C", dir, ...args], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 1000 }).trim();
  } catch {
    return null;
  }
}

function branch(dir, vcs) {
  if (vcs?.branch) return vcs.dirty ? yellow(`${vcs.branch}*`) : magenta(vcs.branch);
  if (!dir) return null;
  const name = git(dir, ["branch", "--show-current"]) || git(dir, ["rev-parse", "--short", "HEAD"]);
  if (!name) return null;
  const dirty = git(dir, ["status", "--porcelain", "--untracked-files=no"]);
  return dirty ? yellow(`${name}*`) : magenta(name);
}

function contextUsage(used) {
  if (typeof used !== "number") return null;
  const pct = Math.round(used);
  const text = `ctx ${pct}%`;
  return pct >= 80 ? red(text) : pct >= 60 ? yellow(text) : green(text);
}

function quotaParts(quota, modelName) {
  if (!quota || typeof quota !== "object") return [];
  const active = Object.entries(quota).filter(([, v]) => v && typeof v === "object" && !v.disabled && typeof v.remaining_fraction === "number");
  if (!active.length) return [];
  const lower = (modelName ?? "").toLowerCase();
  const family = /claude|gpt/.test(lower) ? /claude|gpt/i : /gemini/.test(lower) ? /gemini/i : null;
  const matched = family ? active.filter(([id]) => family.test(id)) : [];
  const selected = matched.length ? matched : active;
  const rank = (id) => (/5h|five.?hour/i.test(id) ? 0 : /7d|week/i.test(id) ? 1 : 2);
  const label = (id) => (/5h|five.?hour/i.test(id) ? "5h" : /7d|week/i.test(id) ? "7d" : id.replace(/^(?:gemini|claude|gpt)[-_]/i, ""));
  return selected
    .sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b))
    .map(([id, v]) => {
      const pct = Math.round(v.remaining_fraction * 100);
      const text = `${label(id)} ${pct}%`;
      return pct < 20 ? red(text) : pct < 50 ? yellow(text) : green(text);
    });
}

export function statusLine(input) {
  const dir = input.workspace?.current_dir ?? input.workspace?.project_dir ?? input.cwd;
  const model = typeof input.model === "string" ? input.model : input.model?.display_name ?? input.model?.id;
  return [
    dir && cyan(path.basename(dir)),
    branch(dir, input.vcs),
    model && bold(model),
    contextUsage(input.context_window?.used_percentage),
    ...quotaParts(input.quota, model),
  ].filter(Boolean).join(dim(" · "));
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href;
if (isMain) process.stdout.write(statusLine(readInput()) + "\n");
