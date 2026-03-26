---
--- Query results picker — telescope-style two-pane layout.
---
--- Left pane : list of past queries (newest first) with status icons.
--- Right pane: answer preview + sources for the selected query.
---
--- Keymaps:
---   j / k / <Down> / <Up>  navigate the query list
---   <Tab>                  toggle focus between list and preview
---   <CR>  (in preview)     open the source PDF at the cursor's page
---   q / <Esc>              close the picker
---

local Layout = require("nui.layout")
local Popup = require("nui.popup")
local history = require("docsense.history")
local pdfopen = require("docsense.pdfopen")
local config = require("docsense.config")

local M = {}

local state = {
  layout = nil,
  list_popup = nil,
  preview_popup = nil,
  entries = {},
  selected = 1,
  -- sources for the currently previewed entry, in display order
  preview_sources = {},
  -- line index (1-based) where the first source line starts in preview buf
  sources_start_line = nil,
}

local function close()
  if state.layout then
    state.layout:unmount()
    state.layout = nil
  end
  state.entries = {}
  state.preview_sources = {}
  state.sources_start_line = nil
end

-- ─── list pane ────────────────────────────────────────────────────────────────

local function render_list()
  local lines = {}
  for i, e in ipairs(state.entries) do
    local icon = ({ done = "✓", pending = "⏳", error = "✗" })[e.status] or "?"
    local short = e.query:sub(1, 58)
    if #e.query > 58 then short = short .. "…" end
    local prefix = i == state.selected and "▶ " or "  "
    lines[i] = string.format("%s%s  %s", prefix, icon, short)
  end
  if #lines == 0 then lines = { "  No queries yet. Press <leader>dq to start." } end
  vim.api.nvim_buf_set_option(state.list_popup.bufnr, "modifiable", true)
  vim.api.nvim_buf_set_lines(state.list_popup.bufnr, 0, -1, false, lines)
  vim.api.nvim_buf_set_option(state.list_popup.bufnr, "modifiable", false)
end

-- ─── preview pane ─────────────────────────────────────────────────────────────

local function render_preview(idx)
  local buf = state.preview_popup.bufnr
  local function set(lines)
    vim.api.nvim_buf_set_option(buf, "modifiable", true)
    vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
    vim.api.nvim_buf_set_option(buf, "modifiable", false)
  end

  state.preview_sources = {}
  state.sources_start_line = nil

  local entry = state.entries[idx]
  if not entry then
    set({})
    return
  end

  local lines = {}

  if entry.status == "pending" then
    lines = { "", "  ⏳  Query in progress…" }
  elseif entry.status == "error" then
    lines = vim.split(entry.answer or "Unknown error", "\n")
  else
    -- Answer
    for _, l in ipairs(vim.split(entry.answer or "", "\n")) do
      table.insert(lines, l)
    end

    -- Sources section
    if #entry.sources > 0 then
      table.insert(lines, "")
      table.insert(lines, string.rep("─", 64))
      table.insert(lines, "**Sources** — press <CR> on a line to open PDF")
      table.insert(lines, "")
      state.sources_start_line = #lines + 1
      state.preview_sources = entry.sources
      for i, src in ipairs(entry.sources) do
        table.insert(lines, string.format(
          "[%d] %s  p.%d  %s",
          i,
          vim.fn.fnamemodify(src.filename or "", ":t"),
          src.page or 0,
          (src.section or ""):sub(1, 55)
        ))
      end
    end
  end

  set(lines)

  -- Scroll preview to top
  if vim.api.nvim_win_is_valid(state.preview_popup.winid) then
    vim.api.nvim_win_set_cursor(state.preview_popup.winid, { 1, 0 })
  end
end

-- ─── navigation ───────────────────────────────────────────────────────────────

local function select_entry(idx)
  if idx < 1 then idx = 1 end
  if idx > math.max(1, #state.entries) then idx = #state.entries end
  state.selected = idx
  render_list()
  -- Keep the cursor in the list pane on the selected line
  if #state.entries > 0 and vim.api.nvim_win_is_valid(state.list_popup.winid) then
    vim.api.nvim_win_set_cursor(state.list_popup.winid, { idx, 0 })
  end
  render_preview(idx)
end

-- ─── open source from preview cursor ──────────────────────────────────────────

local function open_source_at_cursor()
  if not vim.api.nvim_win_is_valid(state.preview_popup.winid) then return end
  if not state.sources_start_line or #state.preview_sources == 0 then return end

  local row = vim.api.nvim_win_get_cursor(state.preview_popup.winid)[1]
  local src_idx = row - state.sources_start_line + 1
  local src = state.preview_sources[src_idx]
  if src and src.filepath and src.filepath ~= "" then
    pdfopen.open(
      src.filepath, src.page or 1,
      src.section or "", src.text_preview or "",
      config.options.pdf_viewer
    )
  end
end

-- ─── public open ──────────────────────────────────────────────────────────────

function M.open()
  if state.layout then close() end

  state.entries = history.all()
  state.selected = 1

  state.list_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " Queries ", top_align = "left" },
    },
    buf_options = { modifiable = false },
    win_options = {
      cursorline = true,
      winhighlight = "Normal:Normal,FloatBorder:FloatBorder,CursorLine:Visual",
    },
  })

  state.preview_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " Answer ", top_align = "left" },
    },
    buf_options = { filetype = "markdown", modifiable = false },
    win_options = {
      wrap = true,
      linebreak = true,
      winhighlight = "Normal:Normal,FloatBorder:FloatBorder",
    },
  })

  state.layout = Layout(
    {
      position = "50%",
      size = { width = "88%", height = "82%" },
      relative = "editor",
    },
    Layout.Box({
      Layout.Box(state.list_popup, { size = "36%" }),
      Layout.Box(state.preview_popup, { grow = 1 }),
    }, { dir = "row" })
  )

  state.layout:mount()

  render_list()
  if #state.entries > 0 then
    vim.api.nvim_win_set_cursor(state.list_popup.winid, { 1, 0 })
    render_preview(1)
  end

  -- Close
  local function map_close(popup)
    popup:map("n", "q", close, { noremap = true, silent = true })
    popup:map("n", "<Esc>", close, { noremap = true, silent = true })
  end
  map_close(state.list_popup)
  map_close(state.preview_popup)

  -- Navigation in list pane
  state.list_popup:map("n", "j", function() select_entry(state.selected + 1) end,
    { noremap = true, silent = true })
  state.list_popup:map("n", "k", function() select_entry(state.selected - 1) end,
    { noremap = true, silent = true })
  state.list_popup:map("n", "<Down>", function() select_entry(state.selected + 1) end,
    { noremap = true, silent = true })
  state.list_popup:map("n", "<Up>", function() select_entry(state.selected - 1) end,
    { noremap = true, silent = true })

  -- Tab to toggle focus between panes
  state.list_popup:map("n", "<Tab>", function()
    if vim.api.nvim_win_is_valid(state.preview_popup.winid) then
      vim.api.nvim_set_current_win(state.preview_popup.winid)
    end
  end, { noremap = true, silent = true })
  state.preview_popup:map("n", "<Tab>", function()
    if vim.api.nvim_win_is_valid(state.list_popup.winid) then
      vim.api.nvim_set_current_win(state.list_popup.winid)
    end
  end, { noremap = true, silent = true })

  -- Enter in list: go to preview pane for scrolling
  state.list_popup:map("n", "<CR>", function()
    if vim.api.nvim_win_is_valid(state.preview_popup.winid) then
      vim.api.nvim_set_current_win(state.preview_popup.winid)
    end
  end, { noremap = true, silent = true })

  -- Enter in preview: open source PDF at cursor line
  state.preview_popup:map("n", "<CR>", open_source_at_cursor,
    { noremap = true, silent = true })

  -- Start focus on list
  vim.api.nvim_set_current_win(state.list_popup.winid)
end

return M
