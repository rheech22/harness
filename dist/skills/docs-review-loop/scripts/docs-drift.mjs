#!/usr/bin/env node
// 문서가 근거로 삼는 코드가 문서보다 나중에 바뀐 정도를 보고한다. 검수 대기열에서 먼저 볼 문서를 고르는 신호다.
//
// 코드 경로는 산문에서 뽑지 않고 frontmatter `related`의 Markdown이 아닌 항목만 쓴다. 산문에서 경로를
// 믿을 만하게 뽑기 어렵고, `related`는 이미 존재 검사를 거친 구조화된 값이기 때문이다.
// history와 backlog는 시점 기록이라 코드가 나중에 바뀌는 것이 정상이므로 대상이 아니다.
//
//   node docs-drift.mjs [문서 루트 ...]   기본값: 저장소에서 추적하는 모든 `docs/` 디렉터리

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const LIVE_KINDS = new Set(["contract", "architecture", "convention", "guide", "index"]);

function git(args, cwd) {
  const result = spawnSync("git", args, { cwd, encoding: "utf8" });
  if (result.status !== 0) throw new Error(`git ${args.join(" ")}: ${result.stderr.trim()}`);
  return result.stdout.trim();
}

const root = git(["rev-parse", "--show-toplevel"], process.cwd());

function trackedDocs(roots) {
  const files = git(["ls-files", "-z", "--", "*.md"], root).split("\0").filter(Boolean);
  if (roots.length) {
    const prefixes = roots.map((r) => path.relative(root, path.resolve(r)).replace(/\/?$/, "/"));
    return files.filter((f) => prefixes.some((p) => p === "/" || f.startsWith(p)));
  }
  return files.filter((f) => f.startsWith("docs/") || f.includes("/docs/"));
}

function lastCommitSeconds(target) {
  const value = git(["log", "-1", "--format=%ct", "--", target], root);
  return value ? Number(value) : null;
}

function frontmatter(content) {
  const match = content.match(/^---\n([\s\S]*?)\n---\n/);
  return match ? match[1] : "";
}

function field(head, name) {
  const match = head.match(new RegExp(`^${name}:\\s*(\\S+)`, "m"));
  return match ? match[1].replace(/^["']|["']$/g, "") : "";
}

// `related`의 경로는 문서 기준 상대 경로일 수도, 저장소 루트 기준일 수도 있다. 존재하는 쪽을 쓴다.
function relatedCodeTargets(head, file) {
  const block = head.match(/^related:\n((?:\s+- .*\n?)*)/m);
  if (!block) return [];
  return [...block[1].matchAll(/^\s+- (.+)$/gm)]
    .map((m) => m[1].trim().replace(/^["']|["']$/g, ""))
    .filter((target) => target && !/\.md(#.*)?$/.test(target))
    .map((target) => {
      const fromDoc = path.relative(root, path.resolve(root, path.dirname(file), target));
      return fs.existsSync(path.join(root, fromDoc)) ? fromDoc : target;
    })
    .filter((target) => fs.existsSync(path.join(root, target)));
}

const rows = [];
let live = 0;
let covered = 0;

for (const file of trackedDocs(process.argv.slice(2))) {
  if (/(^|\/)(history|backlogs)\//.test(file)) continue;
  const head = frontmatter(fs.readFileSync(path.join(root, file), "utf8"));
  if (!head) continue;
  // 문서 타입 필드 이름은 프로젝트마다 `kind` 또는 `type`이다.
  const kind = field(head, "kind") || field(head, "type");
  if (!LIVE_KINDS.has(kind) || field(head, "status") !== "current") continue;
  live += 1;

  const targets = relatedCodeTargets(head, file);
  if (targets.length === 0) continue;
  covered += 1;

  const docTime = lastCommitSeconds(file);
  const codeTimes = targets.map(lastCommitSeconds).filter(Boolean);
  if (!docTime || codeTimes.length === 0) continue;

  const days = (Math.max(...codeTimes) - docTime) / 86400;
  if (days > 0) rows.push({ days, file });
}

rows.sort((a, b) => b.days - a.days);

console.log(`현재 상태를 서술하는 문서: ${live}`);
console.log(`그중 related에 코드 경로가 있는 문서: ${covered}`);
console.log(`코드가 문서보다 나중에 바뀐 문서: ${rows.length}\n`);

if (rows.length === 0) {
  console.log("낡은 것으로 보이는 문서가 없습니다.");
} else {
  for (const { days, file } of rows) console.log(`  ${days.toFixed(1).padStart(7)}일  ${file}`);
}

if (covered < live) {
  console.log(
    `\n${live - covered}개 문서는 related에 코드 경로가 없어 판정 대상이 아닙니다.` +
      " 현재 상태를 서술하는 문서는 근거가 되는 코드 경로를 related에 남기면 이 신호에 잡힙니다.",
  );
}
