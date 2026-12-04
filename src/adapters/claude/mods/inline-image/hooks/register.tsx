import type { Register } from 'claude-code'

// 실험: Read로 읽은 PNG를 도구 행 아래에 그려, 터미널이 이미지를 표시하는지 본다.
const PNG = /\.png$/i

export const register: Register = on => {
  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    const row = await next(e)
    const input = e.props.input as { file_path?: unknown } | undefined
    const file = typeof input?.file_path === 'string' ? input.file_path : null
    if (e.surface !== 'terminal' || e.props.tool !== 'Read' || !file || !PNG.test(file) || e.props.isRunning || e.props.isErrored) {
      return row
    }

    const { Box, Image } = $.ui.resolve(e)
    const columns = Math.max(10, Math.min(60, (e.viewport?.columns ?? 80) - 4))

    return (
      <Box flexDirection="column">
        {row}
        <Image source={{ file, format: 'png' }} columns={columns} rows={Math.round(columns / 4)} alt={`[image: ${file}]`} />
      </Box>
    )
  })
}
