-- RexTour: interactive code walkthrough inside Neovim for Rex panes.
-- Structured as a standard Neovim Lua module so it works both when loaded from
-- a harness skill bundle (`dofile(...)`) and if later extracted as a standalone
-- plugin (`require("rex_tour").setup(...)`).

local M = {}

local NS = vim.api.nvim_create_namespace("rex_tour")

local DEFAULT_KEYMAPS = {
  next = "]t",
  prev = "[t",
  ask = "<leader>xa",
  done = "<leader>xd",
  list = "<leader>xl",
  toggle_note = "<leader>xn",
  stop = "<leader>xq",
}

local state = {
  active = false,
  title = "",
  root = vim.fn.getcwd(),
  steps = {},
  index = 0,
  show_note = true,
  temp_jump = nil,
  agent_block = vim.env.REX_TOUR_AGENT_BLOCK or "",
  rex_bin = vim.env.REX_TOUR_REX_BIN or "",
  keymaps = vim.deepcopy(DEFAULT_KEYMAPS),
  keymaps_bound = false,
  prev_winbar = nil,
  commands_registered = false,
}

local function blend_hex(bg, fg, alpha)
  local r1, g1, b1 = math.floor(bg / 65536) % 256, math.floor(bg / 256) % 256, bg % 256
  local r2, g2, b2 = math.floor(fg / 65536) % 256, math.floor(fg / 256) % 256, fg % 256
  local r = math.floor(r1 + (r2 - r1) * alpha + 0.5)
  local g = math.floor(g1 + (g2 - g1) * alpha + 0.5)
  local b = math.floor(b1 + (b2 - b1) * alpha + 0.5)
  return r * 65536 + g * 256 + b
end

local function setup_highlights()
  local normal = vim.api.nvim_get_hl(0, { name = "Normal", link = false })
  local info = vim.api.nvim_get_hl(0, { name = "DiagnosticInfo", link = false })
  local hint = vim.api.nvim_get_hl(0, { name = "DiagnosticHint", link = false })
  local warn = vim.api.nvim_get_hl(0, { name = "DiagnosticWarn", link = false })
  local title = vim.api.nvim_get_hl(0, { name = "Title", link = false })
  local comment = vim.api.nvim_get_hl(0, { name = "Comment", link = false })

  local card_bg = (normal.bg and info.fg) and blend_hex(normal.bg, info.fg, 0.08) or nil
  local line_bg = (normal.bg and info.fg) and blend_hex(normal.bg, info.fg, 0.16) or nil

  if line_bg then
    vim.api.nvim_set_hl(0, "RexTourLine", { bg = line_bg, default = true })
  else
    vim.api.nvim_set_hl(0, "RexTourLine", { link = "CursorLine", default = true })
  end
  vim.api.nvim_set_hl(0, "RexTourSign", { link = "DiagnosticInfo", default = true })

  if card_bg then
    vim.api.nvim_set_hl(0, "RexTourBorder", { fg = info.fg, bg = card_bg, default = true })
    vim.api.nvim_set_hl(0, "RexTourHeader", { fg = warn.fg or title.fg or info.fg, bg = card_bg, bold = true, default = true })
    local tint = hint.fg or info.fg
    local body_fg = (tint and normal.fg and blend_hex(tint, normal.fg, 0.30)) or tint or normal.fg
    vim.api.nvim_set_hl(0, "RexTourBody", { fg = body_fg, bg = card_bg, default = true })
    vim.api.nvim_set_hl(0, "RexTourHint", { fg = comment.fg or info.fg, bg = card_bg, italic = true, default = true })
  else
    vim.api.nvim_set_hl(0, "RexTourBorder", { link = "DiagnosticInfo", default = true })
    vim.api.nvim_set_hl(0, "RexTourHeader", { link = "DiagnosticWarn", default = true })
    vim.api.nvim_set_hl(0, "RexTourBody", { link = "DiagnosticHint", default = true })
    vim.api.nvim_set_hl(0, "RexTourHint", { link = "Comment", default = true })
  end
end

local function resolve_rex_bin()
  if state.rex_bin ~= "" and vim.fn.executable(state.rex_bin) == 1 then
    return state.rex_bin
  end
  local from_path = vim.fn.exepath("rex")
  if from_path ~= "" then
    return from_path
  end
  local home = vim.env.HOME or ""
  local mac_app = home
    .. "/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex"
  if vim.fn.executable(mac_app) == 1 then
    return mac_app
  end
  return nil
end

local function resolve_file(file)
  if type(file) ~= "string" or file == "" then
    return nil
  end
  if vim.startswith(file, "/") or vim.startswith(file, "~") then
    return vim.fn.expand(file)
  end
  local root = state.root or vim.fn.getcwd()
  return root .. "/" .. file
end

local function display_path(abs_path)
  local root = state.root or ""
  if root ~= "" and vim.startswith(abs_path, root .. "/") then
    return abs_path:sub(#root + 2)
  end
  return vim.fn.fnamemodify(abs_path, ":.")
end

local function clear_extmarks()
  for _, bufnr in ipairs(vim.api.nvim_list_bufs()) do
    if vim.api.nvim_buf_is_loaded(bufnr) then
      vim.api.nvim_buf_clear_namespace(bufnr, NS, 0, -1)
    end
  end
end

local function truncate_width(text, max_width)
  if vim.fn.strdisplaywidth(text) <= max_width then
    return text
  end
  local out = ""
  local w = 0
  local chars = vim.fn.split(text, "\\zs")
  for _, ch in ipairs(chars) do
    local cw = vim.fn.strdisplaywidth(ch)
    if w + cw + 1 > max_width then
      return out .. "…"
    end
    out = out .. ch
    w = w + cw
  end
  return out
end

local function wrap_line(text, max_width)
  if text == "" then
    return { "" }
  end
  local out = {}
  local cur = ""
  local cur_w = 0
  for token in text:gmatch("%S+%s*") do
    local w = vim.fn.strdisplaywidth(token)
    if cur_w > 0 and cur_w + w > max_width then
      table.insert(out, (cur:gsub("%s+$", "")))
      cur = ""
      cur_w = 0
    end
    if w > max_width then
      local trimmed = token:gsub("%s+$", "")
      for _, ch in ipairs(vim.fn.split(trimmed, "\\zs")) do
        local cw = vim.fn.strdisplaywidth(ch)
        if cur_w > 0 and cur_w + cw > max_width then
          table.insert(out, cur)
          cur = ch
          cur_w = cw
        else
          cur = cur .. ch
          cur_w = cur_w + cw
        end
      end
    else
      cur = cur .. token
      cur_w = cur_w + w
    end
  end
  if cur ~= "" then
    table.insert(out, (cur:gsub("%s+$", "")))
  end
  return out
end

local function build_callout(badge, title, note)
  local win = vim.api.nvim_get_current_win()
  local win_w = vim.api.nvim_win_get_width(win)
  local info = vim.fn.getwininfo(win)[1]
  local textoff = (info and info.textoff) or 6
  local text_w = math.max(36, win_w - textoff - 2)
  local max_inner = math.max(30, math.min(76, text_w - 6))

  local header = string.format(" %s %s ", badge, title or "")
  local wrapped_lines = {}
  local max_body_w = 0
  if type(note) == "string" and note ~= "" then
    for _, raw in ipairs(vim.split(note, "\n", { plain = true })) do
      for _, wrapped in ipairs(wrap_line(raw, max_inner)) do
        table.insert(wrapped_lines, wrapped)
        max_body_w = math.max(max_body_w, vim.fn.strdisplaywidth(wrapped))
      end
    end
  end

  local inner_w = math.min(
    max_inner,
    math.max(vim.fn.strdisplaywidth(header) + 1, max_body_w, 40)
  )

  local safe_header = truncate_width(header, inner_w + 1)
  local header_w = vim.fn.strdisplaywidth(safe_header)
  local top_rule = math.max(1, inner_w + 3 - header_w)

  local blank_row = {
    { "│  ", "RexTourBorder" },
    { string.rep(" ", inner_w), "RexTourBody" },
    { "  │", "RexTourBorder" },
  }

  local lines = {}
  table.insert(lines, {
    { "╭─", "RexTourBorder" },
    { safe_header, "RexTourHeader" },
    { string.rep("─", top_rule) .. "╮", "RexTourBorder" },
  })

  if #wrapped_lines > 0 then
    table.insert(lines, blank_row)
    for _, wrapped in ipairs(wrapped_lines) do
      local pad = math.max(0, inner_w - vim.fn.strdisplaywidth(wrapped))
      table.insert(lines, {
        { "│  ", "RexTourBorder" },
        { wrapped .. string.rep(" ", pad), "RexTourBody" },
        { "  │", "RexTourBorder" },
      })
    end
  end

  table.insert(lines, {
    { "╰" .. string.rep("─", inner_w + 4) .. "╯", "RexTourBorder" },
  })
  return lines
end

local function update_winbar(badge, title)
  if state.prev_winbar == nil then
    state.prev_winbar = vim.wo.winbar
  end
  local safe_title = (title or ""):gsub("%%", "%%%%")
  local km = state.keymaps
  vim.wo.winbar = string.format(
    "%%#RexTourHeader# RexTour %s %%#Normal#%s %%=%%#RexTourHint#%s/%s 이동  %s 질문  %s 완료  %s 목차  %s 노트  %s 종료 ",
    badge,
    safe_title,
    km.prev,
    km.next,
    km.ask,
    km.done,
    km.list,
    km.toggle_note,
    km.stop
  )
end

local function render_spot(spot, badge)
  setup_highlights()
  local abs_path = resolve_file(spot.file)
  if not abs_path or vim.fn.filereadable(abs_path) ~= 1 then
    vim.notify("RexTour: 파일을 읽을 수 없습니다: " .. tostring(spot.file), vim.log.levels.ERROR)
    return false
  end

  local current_path = vim.api.nvim_buf_get_name(0)
  if current_path ~= abs_path then
    vim.cmd("silent edit " .. vim.fn.fnameescape(abs_path))
  end

  clear_extmarks()

  local bufnr = vim.api.nvim_get_current_buf()
  if not vim.treesitter.highlighter.active[bufnr] then
    pcall(vim.treesitter.start, bufnr)
  end
  local line_count = vim.api.nvim_buf_line_count(bufnr)
  local s_line = math.max(1, math.min(tonumber(spot.start_line) or 1, line_count))
  local e_line = math.max(s_line, math.min(tonumber(spot.end_line) or s_line, line_count))

  for lnum = s_line, e_line do
    vim.api.nvim_buf_set_extmark(bufnr, NS, lnum - 1, 0, {
      line_hl_group = "RexTourLine",
      sign_text = "▎",
      sign_hl_group = "RexTourSign",
      priority = 90,
    })
  end

  if state.show_note then
    vim.api.nvim_buf_set_extmark(bufnr, NS, s_line - 1, 0, {
      virt_lines = build_callout(badge, spot.title, spot.note),
      virt_lines_above = true,
      priority = 100,
    })
  end

  vim.api.nvim_win_set_cursor(0, { s_line, 0 })
  pcall(vim.cmd, "normal! zvzz")
  update_winbar(badge, spot.title)
  vim.cmd("redraw")
  return true
end

local function bind_keymaps()
  if state.keymaps_bound then
    return
  end
  local km = state.keymaps
  vim.keymap.set("n", km.next, function() M.next() end, { desc = "RexTour: next step", silent = true })
  vim.keymap.set("n", km.prev, function() M.prev() end, { desc = "RexTour: previous step", silent = true })
  vim.keymap.set("n", km.ask, function() M.ask(false) end, { desc = "RexTour: ask agent", silent = true })
  vim.keymap.set("x", km.ask, function() M.ask(true) end, { desc = "RexTour: ask agent about selection", silent = true })
  vim.keymap.set("n", km.done, function() M.done() end, { desc = "RexTour: signal done/continue", silent = true })
  vim.keymap.set("n", km.list, function() M.list() end, { desc = "RexTour: step list", silent = true })
  vim.keymap.set("n", km.toggle_note, function() M.toggle_note() end, { desc = "RexTour: toggle inline note", silent = true })
  vim.keymap.set("n", km.stop, function() M.stop() end, { desc = "RexTour: stop tour", silent = true })
  state.keymaps_bound = true
end

local function unbind_keymaps()
  if not state.keymaps_bound then
    return
  end
  local km = state.keymaps
  pcall(vim.keymap.del, "n", km.next)
  pcall(vim.keymap.del, "n", km.prev)
  pcall(vim.keymap.del, "n", km.ask)
  pcall(vim.keymap.del, "x", km.ask)
  pcall(vim.keymap.del, "n", km.done)
  pcall(vim.keymap.del, "n", km.list)
  pcall(vim.keymap.del, "n", km.toggle_note)
  pcall(vim.keymap.del, "n", km.stop)
  state.keymaps_bound = false
end

local function send_to_agent(message, ok_notice)
  if state.agent_block == "" then
    vim.notify("RexTour: REX_TOUR_AGENT_BLOCK이 설정되지 않아 전송할 수 없습니다.", vim.log.levels.WARN)
    return false
  end
  local rex_bin = resolve_rex_bin()
  if not rex_bin then
    vim.notify("RexTour: rex CLI를 찾을 수 없습니다.", vim.log.levels.ERROR)
    return false
  end

  local clean_msg = message:gsub("[\r\n]+", " "):gsub("%s+", " ")
  vim.system({ rex_bin, "send", "-b", state.agent_block, clean_msg }, { text = true }, function(res)
    if res.code ~= 0 then
      vim.schedule(function()
        vim.notify("RexTour: rex send 실패: " .. (res.stderr or ""), vim.log.levels.ERROR)
      end)
      return
    end
    vim.system({ rex_bin, "send-key", "-b", state.agent_block, "enter" }, { text = true }, function(kres)
      vim.schedule(function()
        if kres.code ~= 0 then
          vim.notify("RexTour: rex send-key 실패: " .. (kres.stderr or ""), vim.log.levels.ERROR)
        else
          vim.notify(ok_notice or "RexTour: 에이전트에게 전송했습니다.", vim.log.levels.INFO)
        end
      end)
    end)
  end)
  return true
end

local function read_json_file(json_path)
  local f, err = io.open(json_path, "r")
  if not f then
    error("RexTour: cannot read " .. tostring(json_path) .. ": " .. tostring(err))
  end
  local raw = f:read("*a")
  f:close()
  return vim.json.decode(raw)
end

function M.goto_step(idx)
  if #state.steps == 0 then
    vim.notify("RexTour: 로드된 스텝이 없습니다.", vim.log.levels.WARN)
    return "empty"
  end
  local target = math.max(1, math.min(tonumber(idx) or 1, #state.steps))
  state.index = target
  state.temp_jump = nil
  local step = state.steps[target]
  local badge = string.format("[%d/%d]", target, #state.steps)
  render_spot(step, badge)
  return "ok"
end

function M.next()
  if not state.active or #state.steps == 0 then
    return
  end
  if state.temp_jump then
    M.goto_step(state.index)
    return
  end
  if state.index >= #state.steps then
    vim.notify(
      string.format("마지막 스텝(%d/%d)입니다. %s로 확인 완료를 보내거나 %s로 종료하세요.", state.index, #state.steps, state.keymaps.done, state.keymaps.stop),
      vim.log.levels.INFO
    )
    return
  end
  M.goto_step(state.index + 1)
end

function M.prev()
  if not state.active or #state.steps == 0 then
    return
  end
  if state.temp_jump then
    M.goto_step(state.index)
    return
  end
  if state.index <= 1 then
    vim.notify("첫 번째 스텝입니다.", vim.log.levels.INFO)
    return
  end
  M.goto_step(state.index - 1)
end

function M.toggle_note()
  state.show_note = not state.show_note
  if state.temp_jump then
    render_spot(state.temp_jump, "[jump]")
  elseif state.index >= 1 and state.index <= #state.steps then
    M.goto_step(state.index)
  end
end

function M.list()
  if #state.steps == 0 then
    vim.notify("RexTour: 로드된 스텝이 없습니다.", vim.log.levels.WARN)
    return
  end
  local items = {}
  for i, s in ipairs(state.steps) do
    local mark = (i == state.index and not state.temp_jump) and "*" or " "
    table.insert(items, {
      idx = i,
      label = string.format("%s [%d/%d] %s  (%s:%d)", mark, i, #state.steps, s.title or "", s.file or "", tonumber(s.start_line) or 1),
    })
  end
  vim.ui.select(items, {
    prompt = "RexTour Steps:",
    format_item = function(item) return item.label end,
  }, function(choice)
    if choice then
      M.goto_step(choice.idx)
    end
  end)
end

function M.ask(is_visual)
  local s_line, e_line
  if is_visual then
    local vpos = vim.fn.getpos("v")[2]
    local cpos = vim.fn.getpos(".")[2]
    s_line = math.min(vpos, cpos)
    e_line = math.max(vpos, cpos)
    local esc = vim.api.nvim_replace_termcodes("<Esc>", true, false, true)
    vim.api.nvim_feedkeys(esc, "nx", false)
  else
    local cur = vim.api.nvim_win_get_cursor(0)[1]
    s_line, e_line = cur, cur
  end

  local cur_abs = vim.api.nvim_buf_get_name(0)
  local cur_rel = cur_abs ~= "" and display_path(cur_abs) or "(unnamed)"
  local loc = s_line == e_line
    and string.format("%s:%d", cur_rel, s_line)
    or string.format("%s:%d-%d", cur_rel, s_line, e_line)

  local step_tag = ""
  if state.active and state.index >= 1 and state.index <= #state.steps then
    local st = state.steps[state.index]
    step_tag = string.format("step %d/%d (%s) | ", state.index, #state.steps, st.title or "")
  end

  vim.ui.input({ prompt = string.format("Ask agent [%s]: ", loc) }, function(question)
    if not question or vim.trim(question) == "" then
      return
    end
    local msg = string.format("[rex-tour %s%s] %s", step_tag, loc, vim.trim(question))
    send_to_agent(msg, "RexTour: 질문을 에이전트에게 보냈습니다.")
  end)
end

function M.done()
  if not state.active or #state.steps == 0 then
    vim.notify("RexTour: 진행 중인 투어가 없습니다.", vim.log.levels.WARN)
    return
  end
  local st = state.steps[state.index] or {}
  local loc = string.format("%s:%d-%d", st.file or "", tonumber(st.start_line) or 1, tonumber(st.end_line) or tonumber(st.start_line) or 1)
  local msg
  if state.index >= #state.steps then
    msg = string.format("[rex-tour done %d/%d | %s] 투어 스텝을 전부 확인했어. 이어지는 다음 흐름이 있으면 계속 보여주고, 없으면 정리해 줘.", state.index, #state.steps, loc)
  else
    msg = string.format("[rex-tour done %d/%d | %s | %s] 여기까지 확인했어. 여기서 더 깊게 봐야 할 분기나 다음 내용을 이어서 설명해 줘.", state.index, #state.steps, loc, st.title or "")
  end
  send_to_agent(msg, "RexTour: 확인 완료 신호를 에이전트에게 보냈습니다.")
end

function M.load(payload)
  if type(payload) ~= "table" or type(payload.steps) ~= "table" or #payload.steps == 0 then
    error("RexTour: payload must contain a non-empty steps array")
  end
  state.active = true
  state.title = payload.title or "Code Tour"
  if type(payload.root) == "string" and payload.root ~= "" then
    state.root = payload.root
  end
  if type(payload.agent_block) == "string" and payload.agent_block ~= "" then
    state.agent_block = payload.agent_block
  end
  state.steps = payload.steps
  state.temp_jump = nil
  bind_keymaps()
  return M.goto_step(payload.start_index or 1)
end

function M.load_file(json_path)
  local payload = read_json_file(json_path)
  return M.load(payload)
end

function M.insert_file(json_path)
  local payload = read_json_file(json_path)
  local new_steps = payload.steps
  if type(new_steps) ~= "table" or #new_steps == 0 then
    error("RexTour: insert payload must contain a non-empty steps array")
  end
  local insert_at = state.index > 0 and (state.index + 1) or 1
  for offset, step in ipairs(new_steps) do
    table.insert(state.steps, insert_at + offset - 1, step)
  end
  state.active = true
  bind_keymaps()
  if payload.goto_first ~= false then
    return M.goto_step(insert_at)
  end
  return "ok"
end

function M.jump_file(json_path)
  local spot = read_json_file(json_path)
  state.active = true
  state.temp_jump = spot
  bind_keymaps()
  render_spot(spot, "[jump]")
  return "ok"
end

function M.stop()
  clear_extmarks()
  unbind_keymaps()
  if state.prev_winbar ~= nil then
    pcall(function() vim.wo.winbar = state.prev_winbar end)
    state.prev_winbar = nil
  end
  state.active = false
  state.steps = {}
  state.index = 0
  state.temp_jump = nil
  vim.notify("RexTour: 종료했습니다.", vim.log.levels.INFO)
  return "ok"
end

function M.status_json()
  local cur_abs = vim.api.nvim_buf_get_name(0)
  local cur_pos = vim.api.nvim_win_get_cursor(0)
  local st = (state.index >= 1 and state.index <= #state.steps) and state.steps[state.index] or nil
  return vim.json.encode({
    active = state.active,
    title = state.title,
    index = state.index,
    total = #state.steps,
    step = st,
    temp_jump = state.temp_jump,
    current_file = cur_abs ~= "" and display_path(cur_abs) or nil,
    current_line = cur_pos[1],
    agent_block = state.agent_block,
  })
end

function M.setup(opts)
  opts = opts or {}
  if type(opts.keymaps) == "table" then
    state.keymaps = vim.tbl_extend("force", vim.deepcopy(DEFAULT_KEYMAPS), opts.keymaps)
  end
  if type(opts.agent_block) == "string" and opts.agent_block ~= "" then
    state.agent_block = opts.agent_block
  end
  if type(opts.rex_bin) == "string" and opts.rex_bin ~= "" then
    state.rex_bin = opts.rex_bin
  end
  setup_highlights()

  if not state.commands_registered then
    vim.api.nvim_create_user_command("RexTourNext", function() M.next() end, {})
    vim.api.nvim_create_user_command("RexTourPrev", function() M.prev() end, {})
    vim.api.nvim_create_user_command("RexTourAsk", function() M.ask(false) end, {})
    vim.api.nvim_create_user_command("RexTourDone", function() M.done() end, {})
    vim.api.nvim_create_user_command("RexTourList", function() M.list() end, {})
    vim.api.nvim_create_user_command("RexTourToggleNote", function() M.toggle_note() end, {})
    vim.api.nvim_create_user_command("RexTourStop", function() M.stop() end, {})
    vim.api.nvim_create_user_command("RexTourGoto", function(cmd)
      M.goto_step(tonumber(cmd.args))
    end, { nargs = 1 })
    state.commands_registered = true
  end
  return M
end

M.setup()
_G.RexTour = M
return M
