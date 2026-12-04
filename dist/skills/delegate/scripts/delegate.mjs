#!/usr/bin/env node

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";

const READ_ROLES = ["review", "research", "design"];
const WRITE_ROLES = ["implementation", "test"];
const PANE_PREFIX = "delegate:";
const POLL_MS = 5000;
// 대화형 CLI가 처음 여는 폴더에서 묻는 신뢰 확인 화면의 문구.
const TRUST_PROMPT = /trust (this|the contents of this) (folder|project)/i;

// 대상 CLI별 대화형 실행 명령. 권한 확인을 끄고, 세션 한정 설정이 있는 시작 확인은 건너뛴다.
// codex와 claude의 폴더 신뢰는 저장된 값만 읽으므로 여기서 건너뛸 수 없다.
export const TARGETS = {
  codex: ({ model, prompt }) => ["codex", "--dangerously-bypass-approvals-and-sandbox", ...(model ? ["-m", model] : []), prompt],
  claude: ({ model, prompt }) => [
    "claude", "--dangerously-skip-permissions",
    "--settings", JSON.stringify({ skipDangerousModePermissionPrompt: true }),
    ...(model ? ["--model", model] : []), prompt,
  ],
  agy: ({ model, prompt, cwd }) => [
    "agy", "--dangerously-skip-permissions",
    "--settings", JSON.stringify({ trustedWorkspaces: [cwd] }),
    ...(model ? ["--model", model] : []), "-i", prompt,
  ],
};

function fail(message, code = 2) {
  console.error(`delegate: ${message}`);
  process.exit(code);
}

function rex(args) {
  return execFileSync("rex", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
}

export function runFiles(run) {
  return {
    brief: path.join(run, "brief.md"),
    answer: path.join(run, "answer.md"),
    done: path.join(run, "done"),
    meta: path.join(run, "meta.json"),
  };
}

// 자식에게는 짧은 첫 프롬프트만 넘기고 지시문은 파일로 읽게 한다. done은 보고를 다 쓴 뒤에 만들게 해 반쯤 쓴 보고를 읽지 않는다.
export function initialPrompt({ role, run }) {
  const files = runFiles(run);
  return [
    `Read the task in ${files.brief} and carry it out.`,
    READ_ROLES.includes(role) ? `This is a ${role} task: do not modify any file outside ${run}.` : "",
    // 위임 pane은 부모와 같은 Rex 세션에 있어, Rex가 주는 세션 이름 붙이기 지시를 따르면 부모 세션 이름이 바뀐다.
    "You are running in a pane of someone else's Rex session: do not rename the Rex session.",
    `When finished, write your final report to ${files.answer}, then create the empty file ${files.done}.`,
    `Create ${files.done} last, even if you could not finish; say so in the report.`,
  ].filter(Boolean).join(" ");
}

// 위임 pane은 부모 오른쪽에 열고, 같은 탭에 이미 열린 위임 pane이 있으면 그 아래에 쌓는다.
function placement(parent) {
  try {
    const view = JSON.parse(rex(["api", "call", "-s", parent, "session.view"]));
    for (const window of view.windows ?? []) {
      const blocks = (window.layers ?? []).flatMap((layer) => layer.blocks ?? []);
      if (!blocks.some((b) => b.block_id === parent)) continue;
      const delegates = blocks.filter((b) => (b.label ?? "").startsWith(PANE_PREFIX));
      if (delegates.length) return { anchor: delegates.at(-1).block_id, split: "below" };
    }
  } catch {
    // 배치를 조회하지 못해도 부모 오른쪽에 열면 된다.
  }
  return { anchor: parent, split: "right" };
}

function start(argv) {
  const { values } = parseArgs({
    args: argv,
    options: {
      to: { type: "string" },
      role: { type: "string", default: "review" },
      cwd: { type: "string", default: process.cwd() },
      model: { type: "string" },
      "dry-run": { type: "boolean", default: false },
    },
  });
  if (!TARGETS[values.to]) fail(`--to must be one of ${Object.keys(TARGETS).join(", ")}`);
  if (![...READ_ROLES, ...WRITE_ROLES].includes(values.role)) fail(`--role must be one of ${[...READ_ROLES, ...WRITE_ROLES].join(", ")}`);
  const parent = process.env.REX_BLOCK;
  if (!parent && !values["dry-run"]) fail("REX_BLOCK is not set; this skill runs only inside a Rex pane");

  const brief = fs.readFileSync(0, "utf8").trim();
  if (!brief) fail("brief is empty; pass it on stdin");

  const cwd = path.resolve(values.cwd);
  const run = values["dry-run"] ? path.join(os.tmpdir(), "delegate-XXXXXX") : fs.mkdtempSync(path.join(os.tmpdir(), "delegate-"));
  const command = TARGETS[values.to]({ model: values.model, cwd, prompt: initialPrompt({ role: values.role, run }) });
  const label = `${PANE_PREFIX}${values.to}:${values.role}`;

  if (values["dry-run"]) {
    console.log(JSON.stringify({ cwd, label, command }, null, 2));
    return;
  }

  const files = runFiles(run);
  fs.writeFileSync(files.brief, `${brief}\n`);
  const { anchor, split } = placement(parent);
  const created = JSON.parse(rex(["split", "-b", anchor, "--split", split, "--focus=false", "--cwd", cwd, "--label", label, "--json", "--", ...command]));
  const block = created.block_ids?.[0];
  if (!block) fail(`rex split returned no block: ${JSON.stringify(created)}`, 1);
  fs.writeFileSync(files.meta, `${JSON.stringify({ to: values.to, role: values.role, cwd, block }, null, 2)}\n`);
  console.log(JSON.stringify({ run, block, answer: files.answer }));
}

export function parseDuration(text) {
  const match = /^(\d+)(s|m|h)$/.exec(text);
  if (!match) throw new Error(`bad duration: ${text} (use 90s, 30m, 1h)`);
  return Number(match[1]) * { s: 1000, m: 60_000, h: 3_600_000 }[match[2]];
}

function screen(block) {
  try {
    return rex(["capture", "-b", block, "--trim"]);
  } catch {
    return null;
  }
}

function tail(text, lines = 30) {
  return text.trimEnd().split("\n").slice(-lines).join("\n");
}

async function wait(argv) {
  const { values, positionals } = parseArgs({
    args: argv,
    allowPositionals: true,
    options: { timeout: { type: "string", default: "30m" } },
  });
  const run = positionals[0];
  if (!run) fail("usage: delegate.mjs wait <run> [--timeout 30m]");
  const files = runFiles(run);
  const { block } = JSON.parse(fs.readFileSync(files.meta, "utf8"));
  const deadline = Date.now() + parseDuration(values.timeout);

  for (;;) {
    if (fs.existsSync(files.done)) {
      const answer = fs.existsSync(files.answer) ? fs.readFileSync(files.answer, "utf8").trim() : "(no answer.md was written)";
      console.log(answer);
      // settle_pane은 Rex 설정의 확장 액션이다. 없으면 pane을 그대로 둔다.
      try {
        rex(["do", "settle_pane", "-s", block, "-b", block]);
        console.log(`\n[delegate] done; pane ${block} settled`);
      } catch {
        console.log(`\n[delegate] done; pane ${block} left open`);
      }
      return;
    }
    const text = screen(block);
    if (text === null) fail(`pane ${block} is gone before ${files.done} was written`, 1);
    if (TRUST_PROMPT.test(text)) {
      console.log(tail(text, 15));
      fail(`pane ${block} is waiting for a folder trust answer; answer it in the pane, then run wait again`, 3);
    }
    if (Date.now() > deadline) {
      console.log(tail(text));
      fail(`timed out after ${values.timeout}; pane ${block} left open`, 1);
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}

const [subcommand, ...rest] = process.argv.slice(2);
if (import.meta.url === `file://${fs.realpathSync(process.argv[1])}`) {
  if (subcommand === "start") start(rest);
  else if (subcommand === "wait") await wait(rest);
  else fail("usage: delegate.mjs start --to <cli> [--role <role>] [--cwd <dir>] [--model <id>] [--dry-run] < brief\n       delegate.mjs wait <run> [--timeout 30m]");
}
