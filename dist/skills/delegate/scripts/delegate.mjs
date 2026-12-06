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
    collected: path.join(run, "collected"),
    cancelled: path.join(run, "cancelled"),
    retired: path.join(run, "retired"),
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

function registry() {
  const stateHome = process.env.XDG_STATE_HOME || path.join(os.homedir(), ".local", "state");
  return path.join(stateHome, "harness", "delegations");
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
      parent: { type: "string" },
    },
  });
  if (!TARGETS[values.to]) fail(`--to must be one of ${Object.keys(TARGETS).join(", ")}`);
  if (![...READ_ROLES, ...WRITE_ROLES].includes(values.role)) fail(`--role must be one of ${[...READ_ROLES, ...WRITE_ROLES].join(", ")}`);
  const parent = values.parent ?? process.env.REX_BLOCK;
  if (!parent && !values["dry-run"]) fail("REX_BLOCK is not set; this skill runs only inside a Rex pane");

  const brief = fs.readFileSync(0, "utf8").trim();
  if (!brief) fail("brief is empty; pass it on stdin");

  const cwd = path.resolve(values.cwd);
  const root = registry();
  if (!values["dry-run"]) fs.mkdirSync(root, { recursive: true, mode: 0o700 });
  const run = values["dry-run"]
    ? path.join(root, "delegate-XXXXXX")
    : fs.mkdtempSync(path.join(root, "delegate-"));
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
  const pendingMeta = files.meta + ".tmp";
  fs.writeFileSync(pendingMeta, `${JSON.stringify({ to: values.to, role: values.role, cwd, parent, block }, null, 2)}\n`);
  fs.renameSync(pendingMeta, files.meta);
  console.log(JSON.stringify({ id: path.basename(run), run, block, answer: files.answer }));
}

export function parseDuration(text) {
  const match = /^(\d+)(s|m|h)$/.exec(text);
  if (!match) throw new Error(`bad duration: ${text} (use 90s, 30m, 1h)`);
  return Number(match[1]) * { s: 1000, m: 60_000, h: 3_600_000 }[match[2]];
}

function readRun(run) {
  if (!run) fail("pass a run ID or directory from delegate start");
  const directory = /^delegate-[a-zA-Z0-9]+$/.test(run) ? path.join(registry(), run) : path.resolve(run);
  const files = runFiles(directory);
  const meta = JSON.parse(fs.readFileSync(files.meta, "utf8"));
  if (!/^block:[a-zA-Z0-9-]+$/.test(meta.block)) throw new Error("invalid Rex block ID in delegation metadata");
  return { directory, files, meta };
}

function paneState(block) {
  let processInfo;
  try {
    processInfo = JSON.parse(rex(["block", "call", "-b", block, "process"]));
  } catch (error) {
    return /block target .* not found/i.test(String(error.stderr))
      ? "pane_closed"
      : "rex_unavailable";
  }
  if (processInfo.last_exit != null) return "pane_exited";
  try {
    const screen = rex(["capture", "-b", block, "--trim", "--unwrap"]);
    const visibleTail = screen.trimEnd().split("\n").slice(-20).join("\n");
    return TRUST_PROMPT.test(visibleTail) ? "waiting_for_trust" : "active";
  } catch {
    return "rex_unavailable";
  }
}

function snapshot(run) {
  const { files, directory, meta } = run;
  let state = fs.existsSync(files.cancelled) ? "cancelled" : null;
  // Recheck completion after asking Rex: the child may finish while that call is in flight.
  if (state === null && !fs.existsSync(files.done)) state = paneState(meta.block);
  const done = fs.existsSync(files.done);
  const hasReport = done && fs.existsSync(files.answer);
  if (done) state = hasReport ? "completed" : "missing_report";
  return {
    id: path.basename(directory),
    run: directory,
    ...meta,
    state,
    answer: hasReport ? files.answer : null,
    collected: hasReport && fs.existsSync(files.collected),
  };
}

function status(argv) {
  const { values, positionals } = parseArgs({
    args: argv,
    allowPositionals: true,
    options: { parent: { type: "string" } },
  });
  if (positionals.length) {
    console.log(JSON.stringify(snapshot(readRun(positionals[0])), null, 2));
    return;
  }
  const parent = values.parent ?? process.env.REX_BLOCK;
  if (!parent) fail("pass --parent <Rex block> or a run ID");
  const root = registry();
  const records = fs.existsSync(root)
    ? fs.readdirSync(root, { withFileTypes: true })
      .filter((entry) => entry.isDirectory() && fs.existsSync(runFiles(path.join(root, entry.name)).meta))
      .map((entry) => readRun(entry.name))
      .filter((run) => run.meta.parent === parent)
      .map(snapshot)
    : [];
  console.log(JSON.stringify(records, null, 2));
}

function result(run) {
  if (!fs.existsSync(run.files.done)) fail("report is not ready; see delegate status", 1);
  if (!fs.existsSync(run.files.answer)) fail("done exists but answer.md is missing", 1);
  console.log(fs.readFileSync(run.files.answer, "utf8").trimEnd());
  fs.writeFileSync(run.files.collected, "");
}

function control(run, verb) {
  if (verb === "focus") {
    rex(["block", "focus", run.meta.block]);
    return;
  }
  const { state } = snapshot(run);
  if (state === "cancelled") return;
  if (state !== "active" && state !== "waiting_for_trust") {
    fail(`cannot cancel a delegation in state ${state}`, 1);
  }
  rex(["block", "close", run.meta.block]);
  fs.writeFileSync(run.files.cancelled, "");
}

async function wait(argv) {
  const { values, positionals } = parseArgs({
    args: argv,
    allowPositionals: true,
    options: { timeout: { type: "string", default: "30m" } },
  });
  const run = readRun(positionals[0]);
  const deadline = Date.now() + parseDuration(values.timeout);
  let previous;

  for (;;) {
    const { state, id, block } = snapshot(run);
    if (state === "completed") {
      result(run);
      if (!fs.existsSync(run.files.retired)) {
        try {
          rex(["do", "retire_pane", "-s", block, "-b", block]);
          fs.writeFileSync(run.files.retired, "");
          console.error(`[delegate] pane ${block} retired`);
        } catch {
          console.error(`[delegate] pane ${block} left open`);
        }
      }
      return;
    }
    if (["cancelled", "pane_closed", "pane_exited", "missing_report"].includes(state)) {
      fail(`${id} ended in state ${state}; see delegate status`, 1);
    }
    if (state !== previous && state === "waiting_for_trust") {
      console.error(`[delegate] ${id} is waiting for folder trust in pane ${block}; monitoring continues`);
    }
    previous = state;
    const remaining = deadline - Date.now();
    if (remaining <= 0) {
      fail(`timed out after ${values.timeout} in state ${state}; resume with delegate wait ${run.directory}`, 1);
    }
    await new Promise((resolve) => setTimeout(resolve, Math.min(remaining, POLL_MS)));
  }
}

const [subcommand, ...rest] = process.argv.slice(2);
if (import.meta.url === `file://${fs.realpathSync(process.argv[1])}`) {
  try {
    if (subcommand === "start") start(rest);
    else if (subcommand === "status") status(rest);
    else if (subcommand === "result") result(readRun(rest[0]));
    else if (subcommand === "focus" || subcommand === "cancel") control(readRun(rest[0]), subcommand);
    else if (subcommand === "wait") await wait(rest);
    else fail("usage: delegate.mjs start|status|result|focus|cancel|wait");
  } catch (error) {
    fail(error.message, 1);
  }
}
