import { atom, memberOf, read, update } from 'claude-code'
import type { Register } from 'claude-code'

// 화면에서만 접는다. 모델이 받는 출력과 저장된 기록은 그대로다.
// fullscreen은 도구 행(ToolUse)이 입력과 출력을 함께 그리고(isExpanded),
// 기본 화면은 출력을 별도 결과 블록(ToolResult)으로 그린다.
const FOLD_OVER = 5
const ERROR_TAIL = 15

const isOpen = atom({ plugin: 'fold-output', key: 'isOpen' } as const, false)
const ms = atom({ plugin: 'fold-output', key: 'ms' } as const, -1)

type BashOutput = { stdout?: string; stderr?: string; interrupted?: boolean; backgroundTaskId?: string }
type Props = { tool: string; output?: unknown; isErrored: boolean; input?: unknown }

// 접는 도구: Bash, WebFetch, Agent, MCP 도구. Edit·Write diff와 Read·Grep 요약은 그대로 둔다.
const isFoldTool = (tool: string) => tool === 'Bash' || tool === 'WebFetch' || tool === 'Agent' || tool.startsWith('mcp__')

// 결과에서 사람이 읽는 텍스트만 모은다. 도구마다 모양이 달라 알려진 필드를 따라간다.
const TEXT_KEYS = ['stdout', 'stderr', 'result', 'text', 'content']
function textOf(value: unknown, depth = 0): string {
  if (depth > 4 || value == null) return ''
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(v => textOf(v, depth + 1)).filter(Boolean).join('\n')
  if (typeof value === 'object') {
    return TEXT_KEYS.map(k => textOf((value as Record<string, unknown>)[k], depth + 1)).filter(Boolean).join('\n')
  }
  return ''
}

// 같은 모양을 유지한 채 텍스트 필드만 비운다.
function blanked(value: unknown, depth = 0): unknown {
  if (depth > 4 || value == null) return value
  if (typeof value === 'string') return ''
  if (Array.isArray(value)) return value.map(v => blanked(v, depth + 1))
  if (typeof value === 'object') {
    const out: Record<string, unknown> = { ...(value as Record<string, unknown>) }
    for (const k of TEXT_KEYS) if (k in out) out[k] = blanked(out[k], depth + 1)
    return out
  }
  return value
}

function linesOf(output: unknown): string[] {
  const lines = textOf(output).replace(/\s+$/, '').split('\n')
  return lines.length === 1 && lines[0] === '' ? [] : lines
}

// 행 머리에 쓸 입력 요약: Bash는 명령, 나머지는 첫 문자열 값.
function inputLabel(props: Props): string {
  const input = (props.input ?? {}) as Record<string, unknown>
  const value = props.tool === 'Bash' ? input.command : Object.values(input).find(v => typeof v === 'string')
  return String(value ?? '').split('\n')[0] ?? ''
}

// 접기 화살표: 접힘 ▶, 펼침 ▼. 좌우 여백을 버튼 글자에 넣어 클릭 영역도 넓힌다.
const CARET_OPEN = ' ▼ '
const CARET_CLOSED = ' ▶ '
const PRESS_GAP_MS = 700
const lastPress = new Map<string, number>()

const duration = (n: number) => (n < 0 ? null : n < 1000 ? `${n}ms` : `${(n / 1000).toFixed(1)}s`)

// 접을 대상이면 줄 목록을, 아니면 null을 준다.
function foldable(props: Props): string[] | null {
  const out = props.output
  if (!isFoldTool(props.tool) || out === undefined) return null
  if (typeof out === 'object' && out !== null && ((out as BashOutput).interrupted || (out as BashOutput).backgroundTaskId)) return null
  const lines = linesOf(out)
  return props.isErrored || lines.length > FOLD_OVER || commandLines(props).length > COMMAND_OVER ? lines : null
}

// Bash 명령이 길면(heredoc 등) 접힌 상태의 행 머리에는 첫 줄만 보여 준다.
const COMMAND_OVER = 3
function commandLines(props: Props): string[] {
  const command = props.tool === 'Bash' ? (props.input as { command?: unknown } | undefined)?.command : undefined
  return typeof command === 'string' ? command.replace(/\s+$/, '').split('\n') : []
}
function shortInput(props: Props): unknown {
  const cmd = commandLines(props)
  if (cmd.length <= COMMAND_OVER) return props.input
  return { ...(props.input as object), command: `${cmd[0]} … (+${cmd.length - 1}줄)` }
}

// 접힌 성공 행에서 원래 행에 넘길 출력: 텍스트만 비운다.
function folded(props: Props): unknown {
  return props.tool === 'Bash'
    ? { ...(props.output as object), stdout: '', stderr: '', noOutputExpected: true }
    : blanked(props.output)
}

async function summary($: any, e: any, props: Props, lines: string[]) {
  const open = memberOf(isOpen, e)
  const isShown = await read($, open)
  const took = duration(await read($, memberOf(ms, e)))
  const { Box, Button, Text } = $.ui.resolve(e)
  const cmd = commandLines(props).length
  const text = [props.isErrored ? '✗ 실패' : '✓', cmd > COMMAND_OVER ? `명령 ${cmd}줄` : null, `${cmd > COMMAND_OVER ? '출력 ' : ''}${lines.length}줄`, took].filter(Boolean).join(' · ')
  return {
    isShown,
    line: (
      <Box>
        <Text>{'  '}</Text>
        <Button key="toggle" plain dimColor label={isShown ? CARET_OPEN : CARET_CLOSED} onPress={async () => {
          // 펼치면 화면이 밀려 버튼이 튀므로, 직후의 연속 클릭은 방금 동작을 되돌리지 않게 무시한다.
          const now = Date.now()
          if (now - (lastPress.get(e.requestId) ?? 0) < PRESS_GAP_MS) return
          lastPress.set(e.requestId, now)
          await update($, open, (v: boolean) => !v)
        }} />
        <Text dimColor={!props.isErrored} color={props.isErrored ? 'error' : undefined}>{' '}{text}</Text>
      </Box>
    ),
  }
}

// 다른 에이전트·세션이 보낸 메시지(from이 있는 UserMessage)를 접는다. 직접 입력한 메시지는 from이 없어 건드리지 않는다.
// 접힌 상태에서는 보고서 본문의 첫 줄만 보여 준다.
function reportHead(lines: string[]): string {
  const start = lines.findIndex(l => /report follows:\s*$/i.test(l))
  const rest = start >= 0 ? lines.slice(start + 1) : lines
  return (rest.find(l => l.trim() !== '') ?? lines[0] ?? '').trim()
}

async function messageRow($: any, e: any, next: any) {
  const lines = String(e.props.text ?? '').replace(/\s+$/, '').split('\n')
  if (!e.props.from || e.props.isExpanded !== true || lines.length <= FOLD_OVER) return next(e)
  const open = memberOf(isOpen, e)
  const isShown = await read($, open)
  const { Box, Button, Text } = $.ui.resolve(e)
  // 토글을 메시지 위에 둬서 펼쳐도 버튼이 움직이지 않게 한다.
  const line = (
    <Box>
      <Button key="toggle" plain dimColor label={isShown ? CARET_OPEN : CARET_CLOSED} onPress={async () => {
        const now = Date.now()
        if (now - (lastPress.get(e.requestId) ?? 0) < PRESS_GAP_MS) return
        lastPress.set(e.requestId, now)
        await update($, open, (v: boolean) => !v)
      }} />
      <Text dimColor>{' '}메시지 · {lines.length}줄</Text>
    </Box>
  )
  const row = await next(isShown ? e : { ...e, props: { ...e.props, text: reportHead(lines) } })
  return <Box flexDirection="column">{line}{row}</Box>
}

export const register: Register = on => {
  on('ui.render', { component: 'UserMessage' }, ($, e, next) => messageRow($, e, next))
  on('tool.call', async ($, e, next) => {
    if (!isFoldTool(String(e.tool))) return next(e)
    const startedAt = await $.clock.now()
    const result = await next(e)
    const took = Math.round((await $.clock.now()) - startedAt)
    await update($, memberOf(ms, { requestId: e.tool_use_id }), () => took)
    return result
  }).catch(($, e, next) => next(e))

  // fullscreen: 행이 출력을 함께 그린다.
  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    const lines = e.props.isExpanded === true && !e.props.isRunning ? foldable(e.props) : null
    if (!lines) return next(e)
    const { isShown, line } = await summary($, e, e.props, lines)
    const { Box, Text } = $.ui.resolve(e)
    // 버튼이 펼친 내용에 밀려 움직이지 않도록 명령 줄 → 요약·버튼 → 출력 순서로 그린다.
    // 실패 행은 넘긴 output과 isErrored를 무시하고 저장된 에러를 그리므로 명령 줄도 직접 그린다.
    const header = e.props.isErrored
      ? (
        <Box>
          <Text color="error">● </Text>
          <Text wrap="truncate-end">{e.props.tool}({inputLabel(e.props)})</Text>
        </Box>
      )
      : await next({ ...e, props: { ...e.props, output: folded(e.props), input: isShown ? e.props.input : shortInput(e.props) } })
    const color = e.props.isErrored ? 'error' : undefined
    const indent = (ls: string[]) => ls.map(l => '   ' + l).join('\n')
    let body = null
    if (isShown) {
      body = <Text color={color}>{indent(lines)}</Text>
    } else if (e.props.isErrored) {
      const tail = lines.slice(1).slice(-ERROR_TAIL)
      const skipped = lines.length - 1 - tail.length
      body = (
        <Box flexDirection="column">
          <Text color="error">{indent([lines[0] ?? ''])}</Text>
          {skipped > 0 ? <Text dimColor>{'   '}… {skipped}줄 생략 …</Text> : null}
          <Text color="error">{indent(tail)}</Text>
        </Box>
      )
    }
    return <Box flexDirection="column">{header}{line}{body}</Box>
  })

  // 기본 화면: 출력이 별도 결과 블록으로 그려진다.
  on('ui.render', { component: 'ToolResult' }, async ($, e, next) => {
    const lines = e.props.isExpanded ? null : foldable(e.props)
    if (!lines) return next(e)
    const { isShown, line } = await summary($, e, e.props, lines)
    const block = await next(isShown ? e : { ...e, props: { ...e.props, output: folded(e.props) } })
    const { Box } = $.ui.resolve(e)
    return <Box flexDirection="column">{block}{line}</Box>
  })
}
