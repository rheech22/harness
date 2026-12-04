// Claude Code statusLine: 폴더 · git 브랜치 · 모델 · 컨텍스트 사용량을 한 줄로 그린다.
// stdin으로 받은 세션 JSON에 없는 항목은 건너뛴다.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";

const dim = (text) => `\x1b[2m${text}\x1b[0m`;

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
  return dirty ? `${name}*` : name;
}

export function statusLine(input) {
  const dir = input.workspace?.current_dir ?? input.cwd;
  const used = input.context_window?.used_percentage;
  return [
    dir && path.basename(dir),
    dir && branch(dir),
    input.model?.display_name,
    typeof used === "number" && `ctx ${Math.round(used)}%`,
  ].filter(Boolean).join(dim(" · "));
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href;
if (isMain) process.stdout.write(statusLine(readInput()) + "\n");
