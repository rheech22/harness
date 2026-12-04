// Claude Code statusLine: 폴더 · git 브랜치 · 모델 · 컨텍스트 사용량을 한 줄로 그린다.
// stdin으로 받은 세션 JSON에 없는 항목은 건너뛴다.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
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

function branch(dir) {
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

export function statusLine(input) {
  const dir = input.workspace?.current_dir ?? input.workspace?.project_dir ?? input.cwd;
  const model = input.model?.display_name;
  return [
    dir && cyan(path.basename(dir)),
    dir && branch(dir),
    model && bold(model),
    contextUsage(input.context_window?.used_percentage),
  ].filter(Boolean).join(dim(" · "));
}

// Claude Code는 구독 한도를 상태줄 입력으로만 내준다. agent-usage 대시보드가 읽도록 마지막 값을 남긴다.
export function saveRateLimits(input, dir = path.join(os.homedir(), ".cache", "agent-usage")) {
  if (!input.rate_limits || typeof input.rate_limits !== "object") return;
  try {
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, "claude-limits.json");
    const tmp = `${file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify({ captured_at: new Date().toISOString(), rate_limits: input.rate_limits }));
    fs.renameSync(tmp, file);
  } catch {
    // 상태줄은 한도 저장에 실패해도 그대로 그린다.
  }
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href;
if (isMain) {
  const input = readInput();
  saveRateLimits(input);
  process.stdout.write(statusLine(input) + "\n");
}
