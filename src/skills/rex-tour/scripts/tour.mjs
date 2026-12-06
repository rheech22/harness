#!/usr/bin/env node
// Launch and drive an interactive Neovim code tour in a Best Fit Rex split pane.

import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fs.realpathSync(fileURLToPath(import.meta.url)));
const LUA_PLUGIN = path.join(SCRIPT_DIR, "rex-tour.lua");
const CACHE_DIR = path.join(os.homedir(), ".cache", "rex-tour");

function die(message, code = 1) {
  process.stderr.write(`${message}\n`);
  process.exit(code);
}

function run(cmd, args, { cwd, allowFail = false, timeout = 10000 } = {}) {
  try {
    return {
      ok: true,
      stdout: execFileSync(cmd, args, {
        cwd,
        timeout,
        encoding: "utf8",
        stdio: ["ignore", "pipe", "pipe"],
      }),
      stderr: "",
    };
  } catch (error) {
    if (!allowFail) throw error;
    return {
      ok: false,
      stdout: error.stdout?.toString?.("utf8") ?? "",
      stderr: error.stderr?.toString?.("utf8") ?? error.message ?? "",
    };
  }
}

function findBinary(name, fallbacks = []) {
  const which = run("which", [name], { allowFail: true });
  if (which.ok && which.stdout.trim()) return which.stdout.trim();
  for (const candidate of fallbacks) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return null;
}

function findNvim() {
  return findBinary("nvim", [
    path.join(os.homedir(), ".local/share/bob/nvim-bin/nvim"),
    "/opt/homebrew/bin/nvim",
    "/usr/local/bin/nvim",
    "/usr/bin/nvim",
  ]);
}

function findRex() {
  return findBinary("rex", [
    path.join(
      os.homedir(),
      "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex",
    ),
    "/opt/homebrew/bin/rex",
    "/usr/local/bin/rex",
  ]);
}

function sleepSync(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

function shortId(blockId) {
  return crypto.createHash("sha256").update(blockId || "default").digest("hex").slice(0, 12);
}

function statePaths(agentBlock) {
  const id = shortId(agentBlock);
  return {
    stateFile: path.join(CACHE_DIR, `${id}.state.json`),
    socketPath: path.join(CACHE_DIR, `${id}.sock`),
    payloadFile: path.join(CACHE_DIR, `${id}.tour.json`),
    actionFile: path.join(CACHE_DIR, `${id}.action.json`),
  };
}

function loadState(stateFile) {
  if (!fs.existsSync(stateFile)) return null;
  try {
    return JSON.parse(fs.readFileSync(stateFile, "utf8"));
  } catch {
    return null;
  }
}

function saveState(stateFile, data) {
  fs.mkdirSync(CACHE_DIR, { recursive: true });
  const tmp = `${stateFile}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, `${JSON.stringify(data, null, 2)}\n`, "utf8");
  fs.renameSync(tmp, stateFile);
}

function writeJsonAtomic(filePath, data) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const tmp = `${filePath}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, `${JSON.stringify(data, null, 2)}\n`, "utf8");
  fs.renameSync(tmp, filePath);
}

function luaQuote(str) {
  return `'${String(str).replace(/\\/g, "\\\\").replace(/'/g, "\\'")}'`;
}

function nvimExpr(nvimBin, socketPath, expr) {
  return run(nvimBin, ["--server", socketPath, "--remote-expr", expr], {
    allowFail: true,
    timeout: 5000,
  });
}

function isSocketAlive(nvimBin, socketPath) {
  if (!socketPath || !fs.existsSync(socketPath)) return false;
  const res = nvimExpr(nvimBin, socketPath, "1");
  return res.ok && res.stdout.trim() === "1";
}

function waitForSocket(nvimBin, socketPath, timeoutMs = 4000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (isSocketAlive(nvimBin, socketPath)) return true;
    sleepSync(120);
  }
  return false;
}

function fitSplit(rexBin, blockId) {
  const res = run(
    rexBin,
    [
      "api",
      "call",
      "-s",
      blockId,
      "block.method",
      JSON.stringify({ block_id: blockId, method: "size", args: {} }),
    ],
    { allowFail: true },
  );
  if (!res.ok) return "right";
  try {
    const size = JSON.parse(res.stdout);
    const width = size.columns * size.cell_width_px;
    const height = size.rows * size.cell_height_px;
    if (width > 0 && height > 0) return width >= height ? "right" : "below";
  } catch {
    // fallback below
  }
  return "right";
}

function readJsonInput(opts) {
  const raw = opts.file ? fs.readFileSync(opts.file, "utf8") : fs.readFileSync(0, "utf8");
  try {
    return JSON.parse(raw);
  } catch (error) {
    die(`invalid JSON input: ${error.message}`);
  }
}

export function normalizeSteps(steps, root) {
  if (!Array.isArray(steps) || steps.length === 0) {
    die('JSON must include a non-empty "steps" array');
  }
  return steps.map((step, i) => {
    if (!step || typeof step !== "object") die(`steps[${i}] must be an object`);
    const rawFile = step.file || step.path;
    if (typeof rawFile !== "string" || !rawFile.trim()) {
      die(`steps[${i}] requires a "file" path`);
    }
    const abs = path.isAbsolute(rawFile) ? path.resolve(rawFile) : path.resolve(root, rawFile);
    if (!fs.existsSync(abs) || !fs.statSync(abs).isFile()) {
      die(`steps[${i}].file does not exist: ${rawFile} (resolved: ${abs})`);
    }
    const rel = path.relative(root, abs);
    const displayFile = !rel.startsWith("..") ? rel.split(path.sep).join("/") : abs;
    const startLine = Number(step.start_line ?? step.line ?? 1);
    const endLine = Number(step.end_line ?? startLine);
    if (!Number.isInteger(startLine) || startLine < 1) {
      die(`steps[${i}].start_line must be a positive integer`);
    }
    if (!Number.isInteger(endLine) || endLine < startLine) {
      die(`steps[${i}].end_line must be >= start_line`);
    }
    return {
      file: displayFile,
      start_line: startLine,
      end_line: endLine,
      title: String(step.title || `${displayFile}:${startLine}`),
      note: step.note ? String(step.note) : "",
    };
  });
}

function parseFlags(argv) {
  const opts = {
    cwd: process.cwd(),
    file: null,
    stdin: false,
    forceNew: false,
    focus: true,
    closePane: false,
    dryRun: false,
    targetFile: null,
    line: null,
    endLine: null,
    title: null,
    note: null,
    positional: [],
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--cwd") opts.cwd = argv[++i] ?? die("--cwd requires a path");
    else if (arg === "--file") opts.file = argv[++i] ?? die("--file requires a path");
    else if (arg === "--stdin") opts.stdin = true;
    else if (arg === "--new") opts.forceNew = true;
    else if (arg === "--no-focus") opts.focus = false;
    else if (arg === "--close") opts.closePane = true;
    else if (arg === "--dry-run") opts.dryRun = true;
    else if (arg === "--path") opts.targetFile = argv[++i] ?? die("--path requires a file path");
    else if (arg === "--line") opts.line = Number(argv[++i]);
    else if (arg === "--end-line") opts.endLine = Number(argv[++i]);
    else if (arg === "--title") opts.title = argv[++i] ?? "";
    else if (arg === "--note") opts.note = argv[++i] ?? "";
    else if (arg === "-h" || arg === "--help") {
      printHelp();
      process.exit(0);
    } else if (arg.startsWith("-")) die(`unknown option: ${arg}`);
    else opts.positional.push(arg);
  }
  return opts;
}

function printHelp() {
  process.stdout.write(`Usage: tour.mjs <command> [options]

Drive an interactive Neovim code tour inside a Rex split pane.

Commands:
  start   [--cwd <dir>] [--new] [--no-focus] [--dry-run] (--stdin | --file <json>)
          Start a tour in a Best Fit Rex split (or reload the active tour pane)
  insert  [--cwd <dir>] (--stdin | --file <json>)
          Insert step(s) after the current step in the live tour and jump to them
  jump    [--cwd <dir>] --path <file> --line <n> [--end-line <m>] [--title <t>] [--note <text>]
          Temporarily highlight a file/line in the live tour pane
  goto    <index>
          Jump to 1-based step index in the live tour pane
  status  Report current tour state and where the user's cursor is
  stop    [--close]
          Stop the active tour (and close the split pane with --close)
`);
}

function requireLiveTour(nvimBin, agentBlock) {
  const paths = statePaths(agentBlock);
  const st = loadState(paths.stateFile);
  if (!st || !st.socket || !isSocketAlive(nvimBin, st.socket)) {
    die("no active rex-tour nvim pane for this Rex block; run `tour.mjs start` first");
  }
  return { st, paths };
}

function cmdStart(opts, agentBlock) {
  const root = path.resolve(opts.cwd);
  const raw = readJsonInput(opts);
  const steps = normalizeSteps(raw.steps, root);
  const title = String(raw.title || "Code Tour");
  const startIndex = Number.isInteger(raw.start_index) ? raw.start_index : 1;
  const paths = statePaths(agentBlock);

  const payload = {
    title,
    root,
    agent_block: agentBlock,
    start_index: startIndex,
    steps,
  };

  if (opts.dryRun) {
    process.stdout.write(
      `${JSON.stringify(
        {
          ok: true,
          dry_run: true,
          title,
          root,
          step_count: steps.length,
          steps,
          lua_plugin: LUA_PLUGIN,
        },
        null,
        2,
      )}\n`,
    );
    return;
  }

  if (!agentBlock) die("REX_BLOCK is not set; rex-tour only works inside a Rex pane");
  const nvimBin = findNvim();
  if (!nvimBin) die("nvim is not on PATH");
  const rexBin = findRex();
  if (!rexBin) die("rex is not on PATH");

  writeJsonAtomic(paths.payloadFile, payload);

  const existing = loadState(paths.stateFile);
  if (!opts.forceNew && existing && isSocketAlive(nvimBin, existing.socket)) {
    const res = nvimExpr(
      nvimBin,
      existing.socket,
      `v:lua.RexTour.load_file(${luaQuote(paths.payloadFile)})`,
    );
    if (!res.ok) die(`failed to reload live tour: ${res.stderr.trim()}`);
    saveState(paths.stateFile, { ...existing, root, title, payload_file: paths.payloadFile });
    process.stdout.write(
      `${JSON.stringify(
        {
          ok: true,
          reused: true,
          block_id: existing.block_id,
          socket: existing.socket,
          title,
          step_count: steps.length,
        },
        null,
        2,
      )}\n`,
    );
    return;
  }

  if (fs.existsSync(paths.socketPath)) {
    try {
      fs.unlinkSync(paths.socketPath);
    } catch {
      // ignore stale socket cleanup error
    }
  }
  fs.mkdirSync(CACHE_DIR, { recursive: true });

  const split = fitSplit(rexBin, agentBlock);
  const label = `tour: ${title}`.slice(0, 40);
  const initLuaCmd = `lua dofile(${luaQuote(LUA_PLUGIN)}).load_file(${luaQuote(paths.payloadFile)})`;

  const splitRes = run(rexBin, [
    "split",
    "-b",
    agentBlock,
    "--split",
    split,
    `--focus=${opts.focus}`,
    "--cwd",
    root,
    "--label",
    label,
    "--env",
    `REX_TOUR_AGENT_BLOCK=${agentBlock}`,
    "--env",
    `REX_TOUR_REX_BIN=${rexBin}`,
    "--json",
    "--",
    nvimBin,
    "--listen",
    paths.socketPath,
    "-c",
    initLuaCmd,
  ]);
  const created = JSON.parse(splitRes.stdout);
  const tourBlock = created.block_ids?.[0] ?? created.block_id ?? null;

  const ready = waitForSocket(nvimBin, paths.socketPath, 4000);
  saveState(paths.stateFile, {
    block_id: tourBlock,
    agent_block: agentBlock,
    socket: paths.socketPath,
    root,
    title,
    payload_file: paths.payloadFile,
  });

  process.stdout.write(
    `${JSON.stringify(
      {
        ok: true,
        reused: false,
        block_id: tourBlock,
        socket: paths.socketPath,
        socket_ready: ready,
        split,
        title,
        step_count: steps.length,
      },
      null,
      2,
    )}\n`,
  );
}

function cmdInsert(opts, agentBlock) {
  const nvimBin = findNvim() || die("nvim is not on PATH");
  const { st, paths } = requireLiveTour(nvimBin, agentBlock);
  const root = opts.cwd ? path.resolve(opts.cwd) : st.root;
  const raw = readJsonInput(opts);
  const steps = normalizeSteps(raw.steps, root);
  writeJsonAtomic(paths.actionFile, { steps, goto_first: raw.goto_first !== false });

  const res = nvimExpr(
    nvimBin,
    st.socket,
    `v:lua.RexTour.insert_file(${luaQuote(paths.actionFile)})`,
  );
  if (!res.ok) die(`insert failed: ${res.stderr.trim()}`);
  process.stdout.write(
    `${JSON.stringify({ ok: true, inserted: steps.length, block_id: st.block_id }, null, 2)}\n`,
  );
}

function cmdJump(opts, agentBlock) {
  const nvimBin = findNvim() || die("nvim is not on PATH");
  const { st, paths } = requireLiveTour(nvimBin, agentBlock);
  const root = opts.cwd ? path.resolve(opts.cwd) : st.root;
  const target = opts.targetFile || opts.positional[0];
  if (!target) die("jump requires --path <file>");
  const [spot] = normalizeSteps(
    [
      {
        file: target,
        start_line: opts.line ?? 1,
        end_line: opts.endLine ?? opts.line ?? 1,
        title: opts.title || `${target}:${opts.line ?? 1}`,
        note: opts.note || "",
      },
    ],
    root,
  );
  writeJsonAtomic(paths.actionFile, spot);

  const res = nvimExpr(
    nvimBin,
    st.socket,
    `v:lua.RexTour.jump_file(${luaQuote(paths.actionFile)})`,
  );
  if (!res.ok) die(`jump failed: ${res.stderr.trim()}`);
  process.stdout.write(
    `${JSON.stringify({ ok: true, jumped: spot, block_id: st.block_id }, null, 2)}\n`,
  );
}

function cmdGoto(opts, agentBlock) {
  const idx = Number(opts.positional[0]);
  if (!Number.isInteger(idx) || idx < 1) die("goto requires a 1-based step index");
  const nvimBin = findNvim() || die("nvim is not on PATH");
  const { st } = requireLiveTour(nvimBin, agentBlock);
  const res = nvimExpr(nvimBin, st.socket, `v:lua.RexTour.goto_step(${idx})`);
  if (!res.ok) die(`goto failed: ${res.stderr.trim()}`);
  process.stdout.write(`${JSON.stringify({ ok: true, index: idx, block_id: st.block_id }, null, 2)}\n`);
}

function cmdStatus(agentBlock) {
  const nvimBin = findNvim();
  const paths = statePaths(agentBlock);
  const st = loadState(paths.stateFile);
  if (!st || !nvimBin || !isSocketAlive(nvimBin, st.socket)) {
    process.stdout.write(`${JSON.stringify({ active: false }, null, 2)}\n`);
    return;
  }
  const res = nvimExpr(nvimBin, st.socket, "v:lua.RexTour.status_json()");
  if (!res.ok) {
    process.stdout.write(`${JSON.stringify({ active: false, error: res.stderr.trim() }, null, 2)}\n`);
    return;
  }
  const live = JSON.parse(res.stdout.trim());
  process.stdout.write(
    `${JSON.stringify({ ...live, block_id: st.block_id, socket: st.socket }, null, 2)}\n`,
  );
}

function cmdStop(opts, agentBlock) {
  const nvimBin = findNvim();
  const rexBin = findRex();
  const paths = statePaths(agentBlock);
  const st = loadState(paths.stateFile);
  if (st && nvimBin && isSocketAlive(nvimBin, st.socket)) {
    nvimExpr(nvimBin, st.socket, "v:lua.RexTour.stop()");
  }
  if (opts.closePane && st?.block_id && rexBin) {
    run(rexBin, ["block", "close", st.block_id], { allowFail: true });
  }
  for (const f of [paths.stateFile, paths.payloadFile, paths.actionFile]) {
    if (fs.existsSync(f)) {
      try {
        fs.unlinkSync(f);
      } catch {
        // ignore
      }
    }
  }
  process.stdout.write(`${JSON.stringify({ ok: true, closed_pane: Boolean(opts.closePane && st?.block_id) }, null, 2)}\n`);
}

function main() {
  const [command, ...rest] = process.argv.slice(2);
  if (!command || command === "-h" || command === "--help") {
    printHelp();
    process.exit(0);
  }
  const opts = parseFlags(rest);
  const agentBlock = process.env.REX_BLOCK || "";

  if (command === "start") cmdStart(opts, agentBlock);
  else if (command === "insert") cmdInsert(opts, agentBlock);
  else if (command === "jump") cmdJump(opts, agentBlock);
  else if (command === "goto") cmdGoto(opts, agentBlock);
  else if (command === "status") cmdStatus(agentBlock);
  else if (command === "stop") cmdStop(opts, agentBlock);
  else die(`unknown command: ${command}`);
}

const isMain =
  process.argv[1] &&
  fs.realpathSync(fileURLToPath(import.meta.url)) === fs.realpathSync(path.resolve(process.argv[1]));
if (isMain) {
  main();
}
