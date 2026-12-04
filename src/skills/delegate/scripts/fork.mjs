#!/usr/bin/env node
// 지금 대화를 Rex의 새 pane에서 이어 가는 세션으로 연다.
// 같은 CLI면 그 CLI의 네이티브 fork로 대화 기록을 그대로 복제하고, 다른 CLI거나 네이티브 fork가 없으면
// 현재 세션이 쓴 핸드오프 문서를 첫 프롬프트로 넘긴다. 원래 세션은 그대로 둔다.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { BYPASS, TARGETS, openPane } from "./rex-pane.mjs";

const PANE_PREFIX = "fork:";

// 현재 세션을 가리키는 환경변수. 각 CLI가 자기 셸 도구에 넘긴다.
export const CURRENT = {
  claude: () => process.env.CLAUDE_CODE_SESSION_ID,
  codex: () => process.env.CODEX_THREAD_ID ?? process.env.CODEX_SESSION_ID,
};

// 대화 기록을 그대로 복제하는 네이티브 fork 명령. agy에는 없다.
export const NATIVE_FORK = {
  claude: ({ id, model, prompt, cwd }) => [
    "claude", ...BYPASS.claude({ cwd }), ...(model ? ["--model", model] : []), "--resume", id, "--fork-session", ...(prompt ? [prompt] : []),
  ],
  codex: ({ id, model, prompt, cwd }) => [
    "codex", "fork", ...BYPASS.codex({ cwd }), ...(model ? ["-m", model] : []), id, ...(prompt ? [prompt] : []),
  ],
};

function fail(message, code = 2) {
  console.error(`fork: ${message}`);
  process.exit(code);
}

// 한 셸에 두 CLI의 변수가 함께 있으면(한 CLI 안에서 다른 CLI를 띄운 경우) 어느 세션인지 알 수 없어 from을 요구한다.
export function detectCurrent(from) {
  const found = Object.entries(CURRENT).map(([name, read]) => ({ name, id: read() })).filter(({ id }) => id);
  if (from) return found.find(({ name }) => name === from) ?? { error: `no session id for ${from} in this shell` };
  if (found.length > 1) return { error: `sessions of ${found.map(({ name }) => name).join(" and ")} are both visible; pass --from` };
  return found[0];
}

export function handoffPrompt({ file, prompt }) {
  return [
    `You are continuing work that another agent session handed off to you. Read ${file} first: it holds the goal, decisions, current state, changed files, next steps, and open questions.`,
    "You are running in a pane of someone else's Rex session: do not rename the Rex session.",
    prompt ? `Then continue with this instruction: ${prompt}` : "Then continue from the next steps it lists.",
  ].join(" ");
}

// 무엇을 띄울지 정한다. 핸드오프 문서가 필요하면 handoff: true.
export function decide({ to, current, handoffGiven }) {
  const target = to ?? current?.name;
  if (!target) return { error: "cannot tell which CLI this session runs in; pass --to and a handoff document on stdin" };
  if (!TARGETS[target]) return { error: `--to must be one of ${Object.keys(TARGETS).join(", ")}` };
  const native = current && current.name === target && NATIVE_FORK[target] && !handoffGiven;
  return { target, native: Boolean(native), handoff: !native };
}

function main(argv) {
  const { values, positionals } = parseArgs({
    args: argv,
    allowPositionals: true,
    allowNegative: true,
    options: {
      to: { type: "string" },
      from: { type: "string" },
      cwd: { type: "string", default: process.cwd() },
      model: { type: "string" },
      handoff: { type: "boolean", default: false },
      focus: { type: "boolean", default: true },
      "dry-run": { type: "boolean", default: false },
    },
  });
  const parent = process.env.REX_BLOCK;
  if (!parent && !values["dry-run"]) fail("REX_BLOCK is not set; this skill runs only inside a Rex pane");

  const prompt = positionals.join(" ").trim();
  const current = detectCurrent(values.from);
  if (current?.error) fail(current.error);
  const plan = decide({ to: values.to, current, handoffGiven: values.handoff });
  if (plan.error) fail(plan.error);
  const cwd = path.resolve(values.cwd);

  let command;
  let file;
  if (plan.native) {
    command = NATIVE_FORK[plan.target]({ id: current.id, model: values.model, prompt, cwd });
  } else {
    const doc = values["dry-run"] && process.stdin.isTTY ? "(handoff)" : fs.readFileSync(0, "utf8").trim();
    if (!doc) fail("a handoff document is required on stdin when forking to another CLI or one without native fork");
    const run = values["dry-run"] ? path.join(os.tmpdir(), "fork-XXXXXX") : fs.mkdtempSync(path.join(os.tmpdir(), "fork-"));
    file = path.join(run, "handoff.md");
    if (!values["dry-run"]) fs.writeFileSync(file, `${doc}\n`);
    command = TARGETS[plan.target]({ model: values.model, cwd, prompt: handoffPrompt({ file, prompt }) });
  }
  const label = `${PANE_PREFIX}${plan.target}`;

  if (values["dry-run"]) {
    console.log(JSON.stringify({ mode: plan.native ? "native" : "handoff", cwd, label, command }, null, 2));
    return;
  }
  try {
    const { block, split } = openPane({ anchor: parent, cwd, label, command, focus: values.focus });
    console.log(JSON.stringify({ mode: plan.native ? "native" : "handoff", block, split, ...(file ? { handoff: file } : {}) }));
  } catch (error) {
    fail(error.message, 1);
  }
}

if (import.meta.url === `file://${fs.realpathSync(process.argv[1])}`) main(process.argv.slice(2));
