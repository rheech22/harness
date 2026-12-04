#!/usr/bin/env node

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { TARGETS, TRUST_PROMPT, openPane, rex, tabPanes } from "./rex-pane.mjs";

const READ_ROLES = ["review", "research", "design"];
const WRITE_ROLES = ["implementation", "test"];
const PANE_PREFIX = "delegate:";
const POLL_MS = 5000;

export { TARGETS };

function fail(message, code = 2) {
  console.error(`delegate: ${message}`);
  process.exit(code);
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

// 위임 pane은 부모 옆에 열고, 같은 탭에 이미 위임 pane이 있으면 마지막 위임 pane 옆에 연다. 방향은 기준 pane의 긴 쪽이다.
function anchorFor(parent) {
  return tabPanes(parent, PANE_PREFIX).at(-1)?.block_id ?? parent;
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
  let block;
  try {
    ({ block } = openPane({ anchor: anchorFor(parent), cwd, label, command, focus: false }));
  } catch (error) {
    fail(error.message, 1);
  }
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
