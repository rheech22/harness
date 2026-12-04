// Rex pane을 열고 배치하는 공용 코드. delegate와 fork 번들이 함께 쓴다.

import { execFileSync } from "node:child_process";

export function rex(args) {
  return execFileSync("rex", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
}

// 대화형 CLI가 처음 여는 폴더에서 묻는 신뢰 확인 화면의 문구.
export const TRUST_PROMPT = /trust (this|the contents of this) (folder|project)/i;

// 대상 CLI별 대화형 실행 명령의 앞부분. 권한 확인을 끄고, 세션 한정 설정이 있는 시작 확인은 건너뛴다.
// codex와 claude의 폴더 신뢰는 저장된 값만 읽으므로 여기서 건너뛸 수 없다.
export const BYPASS = {
  codex: () => ["--dangerously-bypass-approvals-and-sandbox"],
  claude: () => ["--dangerously-skip-permissions", "--settings", JSON.stringify({ skipDangerousModePermissionPrompt: true })],
  agy: ({ cwd }) => ["--dangerously-skip-permissions", "--settings", JSON.stringify({ trustedWorkspaces: [cwd] })],
};

// 첫 프롬프트를 받아 대화형 세션을 시작하는 명령.
export const TARGETS = {
  codex: ({ model, prompt, cwd }) => ["codex", ...BYPASS.codex({ cwd }), ...(model ? ["-m", model] : []), prompt],
  claude: ({ model, prompt, cwd }) => ["claude", ...BYPASS.claude({ cwd }), ...(model ? ["--model", model] : []), prompt],
  agy: ({ model, prompt, cwd }) => ["agy", ...BYPASS.agy({ cwd }), ...(model ? ["--model", model] : []), "-i", prompt],
};

// Rex의 Split Pane Best Fit처럼 pane의 긴 쪽을 나눈다. 크기를 읽지 못하면 오른쪽으로 나눈다.
export function fitSplit(block) {
  try {
    const size = JSON.parse(rex(["api", "call", "-s", block, "block.method", JSON.stringify({ block_id: block, method: "size", args: {} })]));
    const width = size.columns * size.cell_width_px;
    const height = size.rows * size.cell_height_px;
    return width >= height ? "right" : "below";
  } catch {
    return "right";
  }
}

// parent와 같은 탭에 있는 pane 중 label이 prefix로 시작하는 것.
export function tabPanes(parent, prefix) {
  try {
    const view = JSON.parse(rex(["api", "call", "-s", parent, "session.view"]));
    for (const window of view.windows ?? []) {
      const blocks = (window.layers ?? []).flatMap((layer) => layer.blocks ?? []);
      if (!blocks.some((b) => b.block_id === parent)) continue;
      return blocks.filter((b) => (b.label ?? "").startsWith(prefix));
    }
  } catch {
    // 배치를 조회하지 못하면 부모 기준으로 연다.
  }
  return [];
}

export function openPane({ anchor, cwd, label, command, focus }) {
  const split = fitSplit(anchor);
  const created = JSON.parse(rex([
    "split", "-b", anchor, "--split", split, `--focus=${focus}`, "--cwd", cwd, "--label", label, "--json", "--", ...command,
  ]));
  const block = created.block_ids?.[0];
  if (!block) throw new Error(`rex split returned no block: ${JSON.stringify(created)}`);
  return { block, split };
}
