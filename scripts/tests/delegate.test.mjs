import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import test from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("../../src/skills/delegate/scripts/delegate.mjs", import.meta.url));
const parent = "block:parent-123";
const delegate = "block:delegate-456";

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "harness-delegate-test-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const flag = path.join(root, "pane-state");
  const calls = path.join(root, "rex-calls");
  fs.writeFileSync(flag, "active");
  const executable = path.join(root, "rex");
  fs.writeFileSync(executable, `#!${process.execPath}
const fs = require("node:fs");
const args = process.argv.slice(2);
fs.appendFileSync(process.env.DELEGATE_TEST_CALLS, JSON.stringify(args) + "\\n");
const state = fs.readFileSync(process.env.DELEGATE_TEST_PANE, "utf8");
if (args[0] === "split") console.log(JSON.stringify({block_ids:["${delegate}"]}));
else if (args[0] === "api") console.log("{}");
else if (args.slice(0, 2).join(" ") === "block call") {
  if (state === "closed") { console.error('Error: block target "${delegate}" not found'); process.exitCode = 3; }
  else if (state === "offline") { console.error("cannot connect to Rex"); process.exitCode = 1; }
  else console.log(JSON.stringify({last_exit: state === "exited" ? {code:0} : null}));
} else if (args[0] === "capture") console.log(state === "trust" ? "Do you trust this folder?" : "Agent prompt ready");
else if (args.slice(0, 2).join(" ") === "block close") fs.writeFileSync(process.env.DELEGATE_TEST_PANE, "closed");
`, { mode: 0o700 });
  const env = {
    ...process.env,
    PATH: root + path.delimiter + process.env.PATH,
    XDG_STATE_HOME: root,
    DELEGATE_TEST_CALLS: calls,
    DELEGATE_TEST_PANE: flag,
    REX_BLOCK: "block:other-999",
  };
  const cli = (...args) => spawnSync(process.execPath, [script, ...args], {
    input: "Review this change.",
    encoding: "utf8",
    env,
  });
  const started = cli("start", "--to", "claude", "--parent", parent);
  assert.equal(started.status, 0, started.stderr);
  const { run, block } = JSON.parse(started.stdout);
  assert.equal(block, delegate);
  return {
    cli,
    id: path.basename(run),
    run,
    pane: (value) => fs.writeFileSync(flag, value),
    callLog: () => fs.readFileSync(calls, "utf8").trim().split("\n").map(JSON.parse),
  };
}

test("reports that finish after trust wait expires remain discoverable and can be recovered", (t) => {
  const { cli, id, run, pane, callLog } = fixture(t);
  pane("trust");
  assert.equal(JSON.parse(cli("status", id).stdout).state, "waiting_for_trust");
  const waiting = cli("wait", id, "--timeout", "0s");
  assert.equal(waiting.status, 1);
  assert.match(waiting.stderr, /monitoring continues/);
  assert.match(waiting.stderr, /timed out.*waiting_for_trust/);
  assert.equal(cli("result", id).status, 1);

  pane("active");
  fs.writeFileSync(path.join(run, "answer.md"), "One finding.");
  assert.equal(JSON.parse(cli("status", id).stdout).state, "active");
  fs.writeFileSync(path.join(run, "done"), "");
  pane("offline");
  const [report] = JSON.parse(cli("status", "--parent", parent).stdout);
  assert.equal(report.state, "completed");
  assert.equal(report.collected, false);
  assert.deepEqual(JSON.parse(cli("status").stdout), []);

  const resumed = cli("wait", run);
  assert.equal(resumed.status, 0, resumed.stderr);
  assert.equal(resumed.stdout.trim(), "One finding.");
  assert.equal(JSON.parse(cli("status", id).stdout).collected, true);
  assert.equal(cli("wait", id).status, 0);
  assert.equal(callLog().filter(([cmd, action]) => cmd === "do" && action === "retire_pane").length, 1);
});

test("Rex control targets the registered child and keeps a record when it is cancelled", (t) => {
  const { cli, id, pane, callLog } = fixture(t);
  pane("offline");
  assert.equal(JSON.parse(cli("status", id).stdout).state, "rex_unavailable");
  pane("exited");
  assert.equal(JSON.parse(cli("status", id).stdout).state, "pane_exited");
  pane("active");
  assert.equal(cli("focus", id).status, 0);
  assert.equal(cli("cancel", id).status, 0);
  assert.equal(cli("cancel", id).status, 0);
  assert.equal(JSON.parse(cli("status", id).stdout).state, "cancelled");
  assert.equal(cli("result", id).status, 1);
  assert.deepEqual(callLog().filter(([cmd, action]) => cmd === "block" && ["focus", "close"].includes(action)), [
    ["block", "focus", delegate],
    ["block", "close", delegate],
  ]);
});
