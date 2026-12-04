#!/usr/bin/env node
// 실기기 검증 보조 명령. 절차와 이유는 스킬의 device-verification 가이드가 소유한다.
// 프로젝트마다 다른 값(서명 팀, runner bundle ID, 앱 ID)은 플래그나 환경변수로 받는다.
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const IOS_PROXY_PORT = 9222;
export const ANDROID_FORWARD_PORT = 9322;

// agent-device 기본 상태 디렉터리와 분리해, 서명 env를 붙여 띄운 데몬이 다른 세션과 섞이지 않게 한다.
const STATE_DIR =
  process.env.DEVICE_VERIFICATION_STATE_DIR ?? path.join(os.homedir(), ".agent-device", "device-verification-ios");
const PROXY_STATE_FILE = path.join(os.tmpdir(), "device-verification-ios-proxy.json");
const TAP_OFFSET_FILE = path.join(os.tmpdir(), "device-verification-ios-tap-offset.json");
/** XCTest 없이 CoreDevice HID로 누를 수 있는 첫 iOS. 그 이전 iOS는 원격 조작 세션을 거절한다(code 9021). */
export const IOS_HID_MIN_MAJOR = 27;
const HID_MAX = 65535;
const HID_STREAM_SETTLE_SECONDS = 0.5;
const EVAL_TIMEOUT_MS = 10_000;
/** 프록시는 같은 네트워크의 다른 호스트에도 열려 있어, 쓰지 않으면 이 시간 뒤 감시 프로세스가 끈다. */
export const PROXY_IDLE_LIMIT_MS = 10 * 60_000;
const WATCHDOG_INTERVAL_MS = 15_000;
const WATCHDOG_COMMAND = "__proxy-watchdog";
export const PROXY_EXPOSURE_WARNING =
  "iOS WebKit 프록시는 같은 네트워크의 다른 기기에서도 접속할 수 있습니다. 끝나면 device.mjs stop을 실행하세요(10분 동안 쓰지 않으면 자동 종료).";

const HELP = `node device.mjs <command>

  doctor [--platform ios|android] [--team <id>] [--android-app <id,...>]
                                      기기 연결과 도구 상태를 점검하고 막힌 곳의 해결 방법을 출력
  ios [--udid <id>] [--team <id>] [--runner-bundle-id <id>] -- <args...>
                                      실물 iPhone에 agent-device 실행 (서명 env, UDID 고정)
  webview [--platform ios|android] [--url <정규식>] [--app <정규식>(iOS)] [--udid|--serial <id>] <js>
                                      앱 WebView나 Safari·Chrome 탭에서 JS를 실행하고 결과를 JSON으로 출력
  pages [--platform ios|android] [--udid|--serial <id>]
                                      검사할 수 있는 페이지 목록
  tap [--url <정규식>] [--app <정규식>] [--udid <id>] <CSS selector>
                                      iOS 27 이상에서 XCTest 없이 웹 요소를 실제 터치로 누름(CoreDevice HID)
  stop                                이 명령이 띄운 iOS WebKit 프록시와 agent-device 데몬 종료

환경변수:
  AGENT_DEVICE_BIN                    agent-device 실행 파일 (기본: PATH의 agent-device)
  AGENT_DEVICE_IOS_TEAM_ID            runner 서명 팀 ID (--team이 우선)
  AGENT_DEVICE_IOS_BUNDLE_ID          runner bundle ID (--runner-bundle-id가 우선)
  PYMOBILEDEVICE3_BIN                 pymobiledevice3 실행 파일 (기본: PATH의 pymobiledevice3)
  DEVICE_VERIFICATION_STATE_DIR       ios 명령이 쓰는 agent-device 상태 디렉터리`;

export function parseIosDevices(devicectlJson) {
  return devicectlJson.result.devices
    .filter((d) => d.hardwareProperties?.reality === "physical")
    .map((d) => ({
      udid: d.hardwareProperties.udid,
      name: d.deviceProperties?.name ?? "",
      model: d.hardwareProperties?.marketingName ?? "",
      transport: d.connectionProperties?.transportType ?? null,
      developerMode: d.deviceProperties?.developerModeStatus ?? null,
      osVersion: d.deviceProperties?.osVersionNumber ?? null,
    }));
}

/**
 * 이름은 겹칠 수 있어 UDID로 고른다. XCTest runner 조작(ios 명령)은 같은 네트워크로 페어링된 기기(localNetwork)에서도
 * 동작하지만, WebKit 원격 연결(webview·pages·tap)은 libimobiledevice가 USB 기기만 보므로 유선이 필요하다.
 */
export function selectIosDevice(devices, requestedUdid, { wireless = false } = {}) {
  const usable = (d) => d.transport === "wired" || (wireless && d.transport === "localNetwork");
  const need = wireless ? "유선이나 같은 네트워크로 연결된" : "유선으로 연결된";
  const why = wireless ? "" : " WebKit 원격 연결은 USB로만 됩니다.";
  if (requestedUdid) {
    const device = devices.find((d) => d.udid === requestedUdid);
    if (!device) throw new Error(`UDID ${requestedUdid} 기기를 찾지 못했습니다.`);
    if (!usable(device)) {
      throw new Error(
        `${device.model}(${device.udid})이 ${need} 상태가 아닙니다(${device.transport ?? "연결 없음"}).${why} 케이블로 연결하세요.`,
      );
    }
    return device;
  }
  const candidates = devices.filter(usable);
  if (candidates.length === 1) return candidates[0];
  if (candidates.length === 0) {
    throw new Error(`${need} iPhone이 없습니다.${why} 연결하고 잠금을 푼 뒤 다시 실행하세요.`);
  }
  throw new Error(
    `${need} iPhone이 여러 대입니다. --udid로 고르세요: ${candidates.map((d) => `${d.model} ${d.udid}`).join(", ")}`,
  );
}

export function majorVersion(version) {
  return Number.parseInt(String(version ?? "").split(".")[0], 10) || 0;
}

/** 화면 point 좌표를 CoreDevice HID의 0..65535 좌표로 바꾼다. */
export function hidPoint(screenX, screenY, screenWidth, screenHeight) {
  const scale = (value, size) => Math.min(HID_MAX, Math.max(0, Math.round((value * HID_MAX) / size)));
  return [scale(screenX, screenWidth), scale(screenY, screenHeight)];
}

/** 웹 본문이 화면 위에서 얼마나 내려와 시작하는지는 보정 탭 한 번으로 잰다. 페이지가 이 값을 알려 주지 않는다. */
export function tapOffsetKey(udid, pageUrl, viewport) {
  return [
    udid,
    new URL(pageUrl).origin,
    viewport.innerWidth,
    viewport.innerHeight,
    viewport.screenWidth,
    viewport.screenHeight,
  ].join("|");
}

/** 프록시 상태 파일을 읽는다. 손상된 내용은 null이다. */
export function parseProxyState(text) {
  let data;
  try {
    data = JSON.parse(String(text ?? "").trim());
  } catch {
    return null;
  }
  if (!Number.isSafeInteger(data?.pid) || data.pid <= 0) return null;
  if (typeof data.udid !== "string" || data.udid === "") return null;
  const watchdogPid = data.watchdogPid ?? null;
  if (watchdogPid !== null && (!Number.isSafeInteger(watchdogPid) || watchdogPid <= 0)) return null;
  if (!Number.isFinite(data.lastUsedAt)) return null;
  return { pid: data.pid, udid: data.udid, watchdogPid, lastUsedAt: data.lastUsedAt };
}

/** 다른 UDID의 프록시는 재사용하지 않는다. */
export function canReuseProxy(state, udid) {
  return state !== null && state.udid === udid;
}

export function shouldStopProxy({ now, lastUsedAt, idleLimitMs }) {
  return !Number.isFinite(lastUsedAt) || now - lastUsedAt >= idleLimitMs;
}

/** 재부팅 뒤 pid가 재사용돼도 다른 프로세스를 끄지 않도록 실행 파일 이름을 확인한다. */
export function isProxyProcess(command) {
  return path.basename(String(command ?? "").trim().split(/\s+/)[0]) === "ios_webkit_debug_proxy";
}

export function isWatchdogProcess(command) {
  const [executable, ...args] = String(command ?? "").trim().split(/\s+/);
  return path.basename(executable) === "node" && args.includes(WATCHDOG_COMMAND);
}

/** exit: 이 감시 프로세스가 더는 현재 프록시의 감시자가 아님, stop: 프록시를 끄고 끝냄, wait: 다음 주기까지 대기. */
export function watchdogAction({ state, selfPid, proxyRunning, now, idleLimitMs }) {
  if (state === null || state.watchdogPid !== selfPid) return "exit";
  if (!proxyRunning) return "stop";
  return shouldStopProxy({ now, lastUsedAt: state.lastUsedAt, idleLimitMs }) ? "stop" : "wait";
}

export function parseAndroidDevices(adbOutput) {
  return adbOutput
    .split("\n")
    .slice(1)
    .map((line) => line.trim().split(/\s+/))
    .filter(([serial, state]) => serial && state)
    .map(([serial, state]) => ({ serial, state }));
}

export function selectAndroidDevice(devices, requestedSerial) {
  const ready = devices.filter((d) => d.state === "device");
  if (requestedSerial) {
    const device = ready.find((d) => d.serial === requestedSerial);
    if (!device) throw new Error(`serial ${requestedSerial} 기기가 연결돼 있지 않습니다.`);
    return device;
  }
  if (ready.length === 1) return ready[0];
  if (ready.length === 0) {
    throw new Error("USB 디버깅이 허용된 Android 기기가 없습니다. 기기에서 연결 허용을 누르세요.");
  }
  throw new Error(`Android 기기가 여러 대입니다. --serial로 고르세요: ${ready.map((d) => d.serial).join(", ")}`);
}

export function isAndroidLocked(dumpsysWindow) {
  return /isKeyguardShowing=true|mDreamingLockscreen=true/.test(dumpsysWindow);
}

export function devtoolsSockets(procNetUnix) {
  return [...new Set(procNetUnix.match(/webview_devtools_remote_\d+|chrome_devtools_remote/g) ?? [])];
}

export function pickPage(pages, urlPattern) {
  const candidates = pages.filter((p) => p.type === undefined || p.type === "page");
  const matched = urlPattern ? candidates.filter((p) => new RegExp(urlPattern).test(p.url)) : candidates;
  if (matched.length === 0) {
    throw new Error(
      `검사할 페이지가 없습니다${urlPattern ? ` (--url ${urlPattern})` : ""}. 열린 페이지: ${candidates.map((p) => p.url).join(", ") || "없음"}`,
    );
  }
  return matched.at(-1);
}

/** WebKit 프록시 페이지의 `appId`(`PID:746`)를 devicectl 프로세스 목록의 실행 파일 이름(`MobileSafari` 등)으로 바꾼다. */
export function labelPagesWithApp(pages, devicectlProcesses) {
  const names = new Map(
    (devicectlProcesses?.result?.runningProcesses ?? []).map((p) => [
      p.processIdentifier,
      decodeURIComponent(String(p.executable ?? "").split("/").at(-1)),
    ]),
  );
  return pages.map((page) => ({ ...page, app: names.get(Number(String(page.appId ?? "").replace(/^PID:/, ""))) ?? null }));
}

export function filterPagesByApp(pages, appPattern) {
  if (!appPattern) return pages;
  const pattern = new RegExp(appPattern, "i");
  return pages.filter((page) => page.app && pattern.test(page.app));
}

export function parseFlags(args) {
  const flags = {};
  const rest = [];
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    if (arg === "--") {
      rest.push(...args.slice(i + 1));
      break;
    }
    if (arg.startsWith("--")) {
      flags[arg.slice(2)] = args[i + 1];
      i += 1;
    } else {
      rest.push(arg);
    }
  }
  return { flags, rest };
}

function safeList(dir) {
  try {
    return fs.readdirSync(dir);
  } catch {
    return [];
  }
}

function safeRead(file) {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    return "";
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function run(command, args, options = {}) {
  return execFileSync(command, args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], ...options });
}

function hasCommand(command) {
  return spawnSync("which", [command], { stdio: "ignore" }).status === 0;
}

function agentDeviceBin() {
  return process.env.AGENT_DEVICE_BIN || "agent-device";
}

function pymobiledeviceBin() {
  return process.env.PYMOBILEDEVICE3_BIN || "pymobiledevice3";
}

function iosTeamId(flags) {
  return flags.team || process.env.AGENT_DEVICE_IOS_TEAM_ID || null;
}

function readIosDevices() {
  const file = path.join(os.tmpdir(), `device-verification-devicectl-${process.pid}.json`);
  try {
    run("xcrun", ["devicectl", "list", "devices", "--json-output", file]);
    return parseIosDevices(JSON.parse(fs.readFileSync(file, "utf8")));
  } finally {
    fs.rmSync(file, { force: true });
  }
}

function readAndroidDevices() {
  return parseAndroidDevices(run("adb", ["devices"]));
}

function usbmuxUdids() {
  if (!hasCommand("idevice_id")) return [];
  return run("idevice_id", ["-l"]).split("\n").filter(Boolean);
}

/** 팀을 알면 그 팀의 와일드카드 개발 프로파일에, 모르면 아무 프로파일에 UDID가 들어 있는지 본다. */
function profileIncludes(udid, teamId) {
  const dir = path.join(os.homedir(), "Library/Developer/Xcode/UserData/Provisioning Profiles");
  return safeList(dir).some((name) => {
    const decoded = spawnSync("security", ["cms", "-D", "-i", path.join(dir, name)], { encoding: "utf8" }).stdout ?? "";
    return decoded.includes(udid) && (!teamId || decoded.includes(`<string>${teamId}.*</string>`));
  });
}

function report(ok, label, detail, fix) {
  console.log(`${ok ? "OK  " : "FAIL"} ${label}${detail ? ` — ${detail}` : ""}`);
  if (!ok && fix) console.log(`     → ${fix}`);
  return ok;
}

function doctorIos(flags) {
  console.log("[iOS]");
  const proxy = readProxyState();
  if (proxy && isProxyProcess(processCommand(proxy.pid))) {
    console.log(`WARN iOS WebKit 프록시(pid ${proxy.pid})가 떠 있습니다. ${PROXY_EXPOSURE_WARNING}`);
  }
  let ok = true;
  ok &= report(hasCommand("xcrun"), "xcrun (Xcode)", "", "Xcode를 설치하고 xcode-select로 지정하세요");
  ok &= report(hasCommand("ios_webkit_debug_proxy"), "ios_webkit_debug_proxy", "", "brew install ios-webkit-debug-proxy");
  ok &= report(hasCommand("idevice_id"), "libimobiledevice", "", "brew install libimobiledevice");
  const bin = agentDeviceBin();
  ok &= report(hasCommand(bin) || fs.existsSync(bin), "agent-device", bin, "npm install -g agent-device 또는 AGENT_DEVICE_BIN 지정");
  const teamId = iosTeamId(flags);
  console.log(`     runner 서명 팀: ${teamId ?? "지정 안 됨 (--team 또는 AGENT_DEVICE_IOS_TEAM_ID)"}`);
  if (!hasCommand("xcrun")) return false;
  const devices = readIosDevices();
  if (devices.length === 0) return report(false, "실물 iPhone", "페어링된 기기 없음", "케이블로 연결하고 신뢰를 누르세요");
  const usb = usbmuxUdids();
  for (const d of devices) {
    const label = `${d.model} ${d.udid}`;
    if (d.transport === "localNetwork") {
      console.log(`OK   ${label} 무선 연결 — ios 명령(조작)만 가능. webview·pages·tap은 케이블로 연결해야 합니다`);
    } else if (d.transport !== "wired") {
      console.log(`--   ${label} — 연결 없음(${d.transport ?? "알 수 없음"}), 건너뜀`);
      continue;
    } else {
      ok &= report(usb.includes(d.udid), `${label} USB`, "", "케이블을 다시 꽂고 잠금을 푸세요");
    }
    ok &= report(d.developerMode === "enabled", `${label} 개발자 모드`, d.developerMode ?? "", "설정 → 개인정보 보호 및 보안 → 개발자 모드");
    ok &= report(
      profileIncludes(d.udid, teamId),
      `${label} 개발 프로파일 등록`,
      teamId ?? "",
      "서명 팀 계정에 기기 UDID를 등록한 뒤 Xcode에서 프로파일을 갱신하세요",
    );
    const hid = majorVersion(d.osVersion) >= IOS_HID_MIN_MAJOR;
    console.log(
      `     iOS ${d.osVersion ?? "?"}: ${hid ? "tap 사용 가능(XCTest 권한 창 없음)" : "탭은 XCTest runner(ios 명령)만 가능"}`,
    );
    if (hid) ok &= report(hasCommand(pymobiledeviceBin()), "pymobiledevice3", "", "uv tool install pymobiledevice3");
  }
  return Boolean(ok);
}

function doctorAndroid(flags) {
  console.log("[Android]");
  if (!report(hasCommand("adb"), "adb", "", "Android SDK platform-tools 설치")) return false;
  const devices = readAndroidDevices();
  if (devices.length === 0) return report(false, "실물 Android", "연결 없음", "USB 디버깅을 켜고 연결하세요");
  const appIds = String(flags["android-app"] ?? "").split(",").filter(Boolean);
  let ok = true;
  for (const d of devices) {
    if (!report(d.state === "device", d.serial, d.state, "기기에서 USB 디버깅 허용을 누르세요")) {
      ok = false;
      continue;
    }
    const window = run("adb", ["-s", d.serial, "shell", "dumpsys", "window"]);
    ok &= report(!isAndroidLocked(window), `${d.serial} 화면 잠금`, "", "화면을 켜고 잠금을 푸세요. 잠긴 동안 WebView 크기가 0으로 읽힙니다");
    for (const id of appIds) {
      const info = spawnSync("adb", ["-s", d.serial, "shell", "dumpsys", "package", id], { encoding: "utf8" }).stdout ?? "";
      const version = info.match(/versionName=(\S+)/)?.[1];
      console.log(`     ${id}: ${version ?? "설치 안 됨"}`);
    }
    const sockets = devtoolsSockets(run("adb", ["-s", d.serial, "shell", "cat", "/proc/net/unix"]));
    console.log(`     WebView 디버깅 소켓: ${sockets.join(", ") || "없음 (앱이 실행 중이 아니거나 검사를 허용하지 않는 빌드)"}`);
  }
  return Boolean(ok);
}

async function waitForJson(url, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      // 사라진 WebView로 전달된 포트는 응답 없이 멈출 수 있다.
      const response = await fetch(url, { signal: AbortSignal.timeout(1_500) });
      if (response.ok) return await response.json();
    } catch {
      // 프록시가 아직 포트를 열지 않았다.
    }
    await sleep(250);
  }
  throw new Error(`${url} 응답이 없습니다.`);
}

function processCommand(pid) {
  return spawnSync("ps", ["-p", String(pid), "-o", "command="], { encoding: "utf8" }).stdout?.trim() ?? "";
}

function readProxyState() {
  return parseProxyState(safeRead(PROXY_STATE_FILE));
}

function writeProxyState(state) {
  fs.writeFileSync(PROXY_STATE_FILE, JSON.stringify(state));
}

function clearProxyState() {
  fs.rmSync(PROXY_STATE_FILE, { force: true });
}

function killIfMatches(pid, matches) {
  if (!pid || !matches(processCommand(pid))) return "not-ours";
  try {
    process.kill(pid);
    return "killed";
  } catch {
    return "not-ours";
  }
}

/** 상태 파일의 pid가 실제로 해당 프로그램일 때만 끈다. skipWatchdogPid는 자기 자신을 끄지 않기 위한 값이다. */
function stopProxyProcesses(state, skipWatchdogPid) {
  const proxy = killIfMatches(state.pid, isProxyProcess);
  if (state.watchdogPid && state.watchdogPid !== skipWatchdogPid) killIfMatches(state.watchdogPid, isWatchdogProcess);
  clearProxyState();
  return proxy;
}

async function waitUntilPortFree(url, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      await fetch(url, { signal: AbortSignal.timeout(300) });
    } catch {
      return;
    }
    await sleep(100);
  }
}

async function ensureIosProxy(udid) {
  const url = `http://127.0.0.1:${IOS_PROXY_PORT}/json`;
  const state = readProxyState();
  if (state && canReuseProxy(state, udid) && isProxyProcess(processCommand(state.pid))) {
    writeProxyState({ ...state, lastUsedAt: Date.now() });
    return waitForJson(url, 3_000);
  }
  // 다른 UDID용 프록시는 엉뚱한 기기를 조작하므로 끄고 새로 띄운다.
  if (state) {
    stopProxyProcesses(state);
    await waitUntilPortFree(url, 2_000);
  }
  const foreign = await waitForJson(url, 300).then(
    () => true,
    () => false,
  );
  if (foreign) {
    throw new Error(`포트 ${IOS_PROXY_PORT}를 이 명령이 띄우지 않은 프로세스가 쓰고 있습니다. 직접 종료한 뒤 다시 실행하세요.`);
  }
  const child = spawn("ios_webkit_debug_proxy", ["-u", `${udid}:${IOS_PROXY_PORT}`], { detached: true, stdio: "ignore" });
  child.on("error", () => {});
  child.unref();
  if (!child.pid) throw new Error("ios_webkit_debug_proxy를 실행하지 못했습니다. brew install ios-webkit-debug-proxy 상태를 확인하세요.");
  const watchdog = spawn(process.execPath, [fileURLToPath(import.meta.url), WATCHDOG_COMMAND], { detached: true, stdio: "ignore" });
  watchdog.unref();
  writeProxyState({ pid: child.pid, udid, watchdogPid: watchdog.pid ?? null, lastUsedAt: Date.now() });
  console.error(PROXY_EXPOSURE_WARNING);
  return waitForJson(url, 8_000);
}

/** 프록시를 쓰지 않은 지 PROXY_IDLE_LIMIT_MS가 지나거나 프록시가 사라지면 정리하고 끝난다. */
async function watchdogCommand() {
  for (;;) {
    await sleep(WATCHDOG_INTERVAL_MS);
    const state = readProxyState();
    const action = watchdogAction({
      state,
      selfPid: process.pid,
      proxyRunning: state !== null && isProxyProcess(processCommand(state.pid)),
      now: Date.now(),
      idleLimitMs: PROXY_IDLE_LIMIT_MS,
    });
    if (action === "wait") continue;
    if (action === "stop") stopProxyProcesses(state, process.pid);
    return 0;
  }
}

async function iosPages(udid) {
  const pages = await ensureIosProxy(udid);
  // 프록시는 페이지 목록을 늦게 채운다. 빈 목록이면 한 번 더 읽는다.
  if (pages.length) return pages;
  await sleep(1_000);
  return waitForJson(`http://127.0.0.1:${IOS_PROXY_PORT}/json`, 2_000);
}

// Safari와 앱 WebView가 같은 URL을 열면 URL로는 구분되지 않는다. 프로세스 이름으로 가른다.
async function iosAppPages(udid, appPattern) {
  const pages = await iosPages(udid);
  const file = path.join(os.tmpdir(), `device-verification-procs-${process.pid}.json`);
  const result = spawnSync("xcrun", ["devicectl", "device", "info", "processes", "--device", udid, "--json-output", file], {
    encoding: "utf8",
    timeout: 30_000,
  });
  if (result.status !== 0) {
    if (appPattern) throw new Error("devicectl로 프로세스 목록을 읽지 못해 --app을 적용할 수 없습니다.");
    return pages;
  }
  try {
    return filterPagesByApp(labelPagesWithApp(pages, JSON.parse(fs.readFileSync(file, "utf8"))), appPattern);
  } finally {
    fs.rmSync(file, { force: true });
  }
}

function androidPages(serial) {
  const sockets = devtoolsSockets(run("adb", ["-s", serial, "shell", "cat", "/proc/net/unix"]));
  if (sockets.length === 0) {
    throw new Error("WebView 디버깅 소켓이 없습니다. 앱을 열고, WebView 검사를 허용한 빌드인지 확인하세요.");
  }
  return Promise.all(
    sockets.map(async (socket, index) => {
      const port = ANDROID_FORWARD_PORT + index;
      run("adb", ["-s", serial, "forward", `tcp:${port}`, `localabstract:${socket}`]);
      // 응답하지 않는 소켓 하나가 다른 페이지의 조회를 막지 않게 한다.
      return waitForJson(`http://127.0.0.1:${port}/json`, 3_000).catch(() => []);
    }),
  ).then((lists) => lists.flat());
}

/**
 * iOS WebKit은 Runtime 명령을 페이지 target에 감싸 보내야 한다. Runtime.evaluate가 awaitPromise를
 * 지원하지 않아, 결과가 Promise면 Runtime.awaitPromise로 한 번 더 기다린다.
 */
function evaluateIos(ws, expression) {
  return withSocket(ws, (socket, resolve) => {
    let targetId;
    const send = (id, method, params) =>
      socket.send(
        JSON.stringify({ id, method: "Target.sendMessageToTarget", params: { targetId, message: JSON.stringify({ id, method, params }) } }),
      );
    socket.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.method === "Target.targetCreated" && message.params.targetInfo.type === "page") {
        targetId = message.params.targetInfo.targetId;
        send(1, "Runtime.evaluate", { expression, returnByValue: false });
      }
      if (message.method !== "Target.dispatchMessageFromTarget") return;
      const reply = JSON.parse(message.params.message);
      if (reply.id === 1) {
        const result = reply.result?.result;
        if (!reply.error && !reply.result.wasThrown && result?.objectId) {
          const promise = result.className === "Promise";
          send(
            2,
            promise ? "Runtime.awaitPromise" : "Runtime.callFunctionOn",
            promise
              ? { promiseObjectId: result.objectId, returnByValue: true }
              : { objectId: result.objectId, functionDeclaration: "function () { return this; }", returnByValue: true },
          );
          return;
        }
        resolve(reply);
      }
      if (reply.id === 2) resolve(reply);
    };
  });
}

function evaluateCdp(ws, expression) {
  return withSocket(ws, (socket, resolve) => {
    socket.onopen = () =>
      socket.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, returnByValue: true, awaitPromise: true } }));
    socket.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.id === 1) resolve(message);
    };
  });
}

function withSocket(url, attach) {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(url);
    const timer = setTimeout(() => {
      socket.close();
      reject(new Error("WebView가 응답하지 않습니다. 화면이 켜져 있고 앱이 앞에 있는지 확인하세요."));
    }, EVAL_TIMEOUT_MS);
    socket.onerror = () => {
      clearTimeout(timer);
      reject(new Error(`${url}에 연결하지 못했습니다.`));
    };
    attach(socket, (reply) => {
      clearTimeout(timer);
      socket.close();
      resolve(reply);
    });
  });
}

function unwrap(reply) {
  if (reply.error) throw new Error(reply.error.message);
  const result = reply.result;
  if (result.exceptionDetails || result.wasThrown) {
    throw new Error(`JS 오류: ${result.result?.description ?? JSON.stringify(result.result)}`);
  }
  return result.result?.value;
}

async function webviewCommand(args, evaluate) {
  const { flags, rest } = parseFlags(args);
  const platform = flags.platform ?? "ios";
  if (platform === "ios") {
    const device = selectIosDevice(readIosDevices(), flags.udid);
    const pages = !evaluate || flags.app ? await iosAppPages(device.udid, flags.app) : await iosPages(device.udid);
    if (!evaluate) return console.log(JSON.stringify(pages.map((p) => ({ app: p.app, title: p.title, url: p.url })), null, 2));
    const page = pickPage(pages, flags.url);
    return console.log(JSON.stringify(unwrap(await evaluateIos(page.webSocketDebuggerUrl, rest.join(" ")))));
  }
  if (platform === "android") {
    const device = selectAndroidDevice(readAndroidDevices(), flags.serial);
    if (isAndroidLocked(run("adb", ["-s", device.serial, "shell", "dumpsys", "window"]))) {
      throw new Error("화면이 잠겨 있습니다. 잠긴 동안에는 WebView 크기가 0으로 읽힙니다.");
    }
    const pages = await androidPages(device.serial);
    if (!evaluate) {
      return console.log(JSON.stringify(pages.filter((p) => p.type === "page").map((p) => ({ title: p.title, url: p.url })), null, 2));
    }
    const page = pickPage(pages, flags.url);
    return console.log(JSON.stringify(unwrap(await evaluateCdp(page.webSocketDebuggerUrl, rest.join(" ")))));
  }
  throw new Error(`알 수 없는 platform: ${platform}`);
}

function hidTap(udid, x, y) {
  // 입력 stream을 연 직후의 첫 접촉은 기기가 버릴 때가 있어 잠깐 기다린 뒤 누른다.
  const result = spawnSync(
    pymobiledeviceBin(),
    ["developer", "core-device", "universal-hid-service", "session", "--udid", udid],
    { encoding: "utf8", timeout: 60_000, input: `sleep ${HID_STREAM_SETTLE_SECONDS}\ntap ${x} ${y}\n` },
  );
  if (result.status !== 0) {
    throw new Error(`HID 탭 실패: ${(result.stderr || result.stdout || "").trim().split("\n").at(-1)}`);
  }
}

// 키보드가 뜨면 iOS가 보이는 영역(visualViewport)을 옮기므로 화면 좌표는 그 영역 기준으로 계산한다.
const visibleCenter = `const visibleCenter = (r) => {
  const vv = visualViewport;
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  const sx = (x - vv.offsetLeft) * vv.scale, sy = (y - vv.offsetTop) * vv.scale;
  return { x, y, sx, sy, inside: sx >= 0 && sx <= vv.width * vv.scale && sy >= 0 && sy <= vv.height * vv.scale };
};`;

// 대상을 보이는 영역 가운데로 옮기고 화면 좌표와 화면 크기를 돌려준다. 다음 pointerdown을 기록한다.
const tapTargetScript = (selector) => `(() => {
  ${visibleCenter}
  const el = document.querySelector(${JSON.stringify(selector)});
  if (!el) return { missing: true };
  if (!visibleCenter(el.getBoundingClientRect()).inside) el.scrollIntoView({ block: "center", behavior: "instant" });
  const { x, y, sx, sy, inside } = visibleCenter(el.getBoundingClientRect());
  if (!inside) return { coveredBy: "보이는 영역 밖(키보드 아래 등)" };
  const top = document.elementFromPoint(x, y);
  if (!top || !el.contains(top)) return { coveredBy: top ? top.outerHTML.slice(0, 120) : "화면 밖" };
  window.__agentTap = null;
  window.__agentTapArmed = true;
  addEventListener("pointerdown", (e) => {
    window.__agentTap = { x: e.clientX, y: e.clientY, trusted: e.isTrusted, hit: el.contains(e.target) };
  }, { capture: true, once: true });
  return { x: sx, y: sy, screenWidth: screen.width, screenHeight: screen.height };
})()`;

// 눌러도 아무 일이 없는 글자 지점을 고른다.
const calibrationScript = `(() => {
  ${visibleCenter}
  const interactive = "a,button,input,textarea,select,label,summary,[role=button],[role=link],[tabindex],[onclick]";
  for (const el of document.querySelectorAll("h1,h2,h3,p,span,li")) {
    const r = el.getBoundingClientRect();
    if (r.width < 24 || r.height < 12) continue;
    const { x, y, sx, sy, inside } = visibleCenter(r);
    if (!inside || sy < 80 || sy > visualViewport.height * visualViewport.scale - 80) continue;
    const hitEl = document.elementFromPoint(x, y);
    if (!hitEl || hitEl.closest(interactive)) continue;
    window.__agentTap = null;
    addEventListener("pointerdown", (e) => { window.__agentTap = { x: e.clientX, y: e.clientY, trusted: e.isTrusted }; }, { capture: true, once: true });
    const vv = visualViewport;
    return { x: sx, y: sy, offsetTop: vv.offsetTop, scale: vv.scale };
  }
  return null;
})()`;

function readTapOffsets() {
  try {
    return JSON.parse(fs.readFileSync(TAP_OFFSET_FILE, "utf8"));
  } catch {
    return {};
  }
}

async function tapOffset(udid, pageUrl, viewport, js) {
  const key = tapOffsetKey(udid, pageUrl, viewport);
  const offsets = readTapOffsets();
  if (offsets[key] !== undefined) return offsets[key];
  const point = await js(calibrationScript);
  if (!point) throw new Error("보정에 쓸 글자 지점을 찾지 못했습니다.");
  // 첫 추정은 상태 표시줄 아래에서 시작하는 Safari 기준이다. 실제 값은 기록된 좌표로 고친다.
  const guess = viewport.innerHeight < viewport.screenHeight ? 50 : 0;
  hidTap(udid, ...hidPoint(point.x, point.y + guess, viewport.screenWidth, viewport.screenHeight));
  await sleep(500);
  const hit = await js("window.__agentTap");
  if (!hit) throw new Error("보정 탭이 웹 본문에 닿지 않았습니다. 화면 잠금과 앞에 뜬 창을 확인하세요.");
  const offset = Math.round(point.y + guess - (hit.y - point.offsetTop) * point.scale);
  fs.writeFileSync(TAP_OFFSET_FILE, JSON.stringify({ ...offsets, [key]: offset }));
  return offset;
}

async function iosTapCommand(args) {
  const { flags, rest } = parseFlags(args);
  const selector = rest.join(" ");
  if (!selector) throw new Error("누를 요소의 CSS selector를 주세요.");
  const device = selectIosDevice(readIosDevices(), flags.udid);
  if (majorVersion(device.osVersion) < IOS_HID_MIN_MAJOR) {
    throw new Error(
      `${device.model}은 iOS ${device.osVersion}입니다. XCTest 없는 탭은 iOS ${IOS_HID_MIN_MAJOR} 이상만 됩니다. ios -- press 를 쓰세요.`,
    );
  }
  const page = pickPage(flags.app ? await iosAppPages(device.udid, flags.app) : await iosPages(device.udid), flags.url);
  const js = async (expr) => unwrap(await evaluateIos(page.webSocketDebuggerUrl, expr));

  const viewport = await js("({ innerWidth, innerHeight, screenWidth: screen.width, screenHeight: screen.height })");
  const offsetY = await tapOffset(device.udid, page.url, viewport, js);
  const target = await js(tapTargetScript(selector));
  if (target.missing) throw new Error(`${selector} 요소가 없습니다.`);
  if (target.coveredBy) throw new Error(`${selector} 가운데를 다른 요소가 덮고 있어 누르지 않았습니다: ${target.coveredBy}`);
  hidTap(device.udid, ...hidPoint(target.x, target.y + offsetY, target.screenWidth, target.screenHeight));
  await sleep(300);
  // 누른 뒤 다른 문서로 이동했으면 표식이 사라져 armed가 null이다. 같은 문서인데 기록이 없으면 탭이 닿지 않은 것이다.
  const { tap, armed } = await js("({ tap: window.__agentTap, armed: window.__agentTapArmed ?? null })").catch(() => ({
    tap: null,
    armed: null,
  }));
  if (armed && !tap) throw new Error("HID 탭이 페이지에 닿지 않았습니다. 화면 잠금, 앞에 뜬 시스템 창, 앞에 있는 앱을 확인하세요.");
  if (tap && !tap.hit) throw new Error(`눌렀지만 ${selector}가 아닌 곳에 닿았습니다(${Math.round(tap.x)}, ${Math.round(tap.y)}).`);
  return { selector, page: page.url, offsetY, trusted: tap?.trusted ?? null, hit: tap?.hit ?? null };
}

/** 서명 값은 이미 있는 env를 덮지 않고, 플래그로 준 값만 덮는다. agent-device가 같은 env 이름을 읽는다. */
export function iosAgentDeviceEnv(env, flags, stateDir) {
  const next = { ...env, AGENT_DEVICE_STATE_DIR: stateDir };
  if (flags.team) next.AGENT_DEVICE_IOS_TEAM_ID = flags.team;
  if (flags["runner-bundle-id"]) next.AGENT_DEVICE_IOS_BUNDLE_ID = flags["runner-bundle-id"];
  return next;
}

function iosCommand(args) {
  const { flags, rest } = parseFlags(args);
  const device = selectIosDevice(readIosDevices(), flags.udid, { wireless: true });
  fs.mkdirSync(STATE_DIR, { recursive: true });
  const result = spawnSync(agentDeviceBin(), [...rest, "--platform", "ios", "--udid", device.udid], {
    stdio: "inherit",
    env: iosAgentDeviceEnv(process.env, flags, STATE_DIR),
  });
  return result.status ?? 1;
}

function stopCommand() {
  const state = readProxyState();
  if (state) {
    const result = stopProxyProcesses(state);
    console.log(
      result === "killed"
        ? `iOS WebKit 프록시(pid ${state.pid})를 종료했습니다.`
        : `iOS WebKit 프록시(pid ${state.pid})가 이미 종료됐거나 프록시가 아니어서 건드리지 않았습니다.`,
    );
  }
  spawnSync(agentDeviceBin(), ["daemon", "stop", "--state-dir", STATE_DIR], { stdio: "inherit" });
  return 0;
}

export async function main([command, ...args] = process.argv.slice(2)) {
  switch (command) {
    case "doctor": {
      const { flags } = parseFlags(args);
      const checks = flags.platform ? [flags.platform] : ["ios", "android"];
      const results = checks.map((p) => (p === "ios" ? doctorIos(flags) : doctorAndroid(flags)));
      return results.every(Boolean) ? 0 : 1;
    }
    case "ios":
      return iosCommand(args);
    case "webview":
      await webviewCommand(args, true);
      return 0;
    case "pages":
      await webviewCommand(args, false);
      return 0;
    case "tap":
      console.log(JSON.stringify(await iosTapCommand(args)));
      return 0;
    case "stop":
      return stopCommand();
    case WATCHDOG_COMMAND:
      return watchdogCommand();
    case "help":
    case "--help":
    case "-h":
    case undefined:
      console.log(HELP);
      return 0;
    default:
      console.log(HELP);
      return 1;
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().then(
    (code) => process.exit(code),
    (error) => {
      console.error(error.message);
      process.exit(1);
    },
  );
}
