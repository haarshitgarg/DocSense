---
--- Floating window UI: 3-pane layout (input → answer → sources).
--- Built with nui.nvim Layout + Popup.
---
--- Query flow (blocking, not streaming):
---   1. User submits → answer pane shows "Thinking...", input locks
---   2. curl POST /query fires in background (stdout_buffered)
---   3. On response: answer pane fills, sources pane fills, vim.notify fires
---

local Layout = require("nui.layout")
local Popup = require("nui.popup")

local config = require("docsense.config")
local client = require("docsense.client")
local pdfopen = require("docsense.pdfopen")

local M = {}

local state = {
  layout = nil,
  input_popup = nil,
  answer_popup = nil,
  sources_popup = nil,
  answer_buf = nil,
  sources_buf = nil,
  current_sources = {},
  job_id = nil,
  thinking = false,
}

local function close_ui()
  if state.job_id then
    vim.fn.jobstop(state.job_id)
    state.job_id = nil
  end
  if state.layout then
    state.layout:unmount()
    state.layout = nil
  end
  state.current_sources = {}
  state.thinking = false
end

local function set_answer_buf(lines, modifiable)
  if not vim.api.nvim_buf_is_valid(state.answer_buf) then return end
  vim.api.nvim_buf_set_option(state.answer_buf, "modifiable", true)
  vim.api.nvim_buf_set_lines(state.answer_buf, 0, -1, false, lines)
  vim.api.nvim_buf_set_option(state.answer_buf, "modifiable", modifiable)
end

local function set_sources_buf(lines)
  if not vim.api.nvim_buf_is_valid(state.sources_buf) then return end
  vim.api.nvim_buf_set_option(state.sources_buf, "modifiable", true)
  vim.api.nvim_buf_set_lines(state.sources_buf, 0, -1, false, lines)
  vim.api.nvim_buf_set_option(state.sources_buf, "modifiable", false)
end

local function render_sources(sources)
  state.current_sources = sources
  local lines = {}
  for i, src in ipairs(sources) do
    lines[i] = string.format(
      "[%d] %s  p.%d  %s",
      i,
      vim.fn.fnamemodify(src.filename or "", ":t"),
      src.page or 0,
      (src.section or ""):sub(1, 60)
    )
  end
  if #lines == 0 then lines = { "No sources found." } end
  table.insert(lines, "")
  table.insert(lines, "  Press <Enter> to open PDF at page")
  set_sources_buf(lines)
end

local function on_query_done(answer, sources)
  state.thinking = false
  state.job_id = nil

  -- Populate answer (markdown filetype → render-markdown.nvim renders it)
  set_answer_buf(vim.split(answer, "\n"), false)

  -- Scroll to top of answer
  if state.answer_popup and vim.api.nvim_win_is_valid(state.answer_popup.winid) then
    vim.api.nvim_win_set_cursor(state.answer_popup.winid, { 1, 0 })
  end

  render_sources(sources)

  -- Re-enable input editing
  if state.input_popup and vim.api.nvim_buf_is_valid(state.input_popup.bufnr) then
    vim.api.nvim_buf_set_option(state.input_popup.bufnr, "modifiable", true)
  end

  vim.notify("DocSense: answer ready", vim.log.levels.INFO)
end

local function on_query_error(msg)
  state.thinking = false
  state.job_id = nil

  set_answer_buf({ "", "Error: " .. (msg or "unknown") }, false)
  if state.input_popup and vim.api.nvim_buf_is_valid(state.input_popup.bufnr) then
    vim.api.nvim_buf_set_option(state.input_popup.bufnr, "modifiable", true)
  end
  vim.notify("DocSense error: " .. (msg or "unknown"), vim.log.levels.ERROR)
end

local function submit_query(query_text, context_text)
  if query_text == "" or state.thinking then return end
  state.thinking = true

  -- Show thinking indicator
  set_answer_buf({ "", "  ⏳  Thinking…" }, false)
  set_sources_buf({ "Retrieving…" })

  -- Lock input while thinking
  if state.input_popup and vim.api.nvim_buf_is_valid(state.input_popup.bufnr) then
    vim.api.nvim_buf_set_option(state.input_popup.bufnr, "modifiable", false)
  end

  local opts = config.options
  local payload = {
    query = query_text,
    n_results = opts.n_results,
    context = context_text or vim.NIL,
    doc_id = opts.active_doc_id or vim.NIL,
  }

  state.job_id = client.query(opts.backend_url, payload, on_query_done, on_query_error)
end

function M.open(opts)
  opts = opts or {}
  if state.layout then close_ui() end

  state.input_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " DocSense — Query ", top_align = "center" },
    },
    win_options = { winhighlight = "Normal:Normal,FloatBorder:FloatBorder" },
  })

  state.answer_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " Answer ", top_align = "left" },
    },
    buf_options = { filetype = "markdown", modifiable = true },
    win_options = {
      wrap = true,
      linebreak = true,
      winhighlight = "Normal:Normal,FloatBorder:FloatBorder",
    },
  })

  state.sources_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " Sources ", top_align = "left" },
    },
    buf_options = { modifiable = false },
    win_options = { winhighlight = "Normal:Normal,FloatBorder:FloatBorder" },
  })

  state.layout = Layout(
    {
      position = "50%",
      size = { width = "82%", height = "82%" },
      relative = "editor",
    },
    Layout.Box({
      Layout.Box(state.input_popup, { size = 5 }),
      Layout.Box(state.answer_popup, { size = "65%" }),
      Layout.Box(state.sources_popup, { grow = 1 }),
    }, { dir = "col" })
  )

  state.layout:mount()

  state.answer_buf = state.answer_popup.bufnr
  state.sources_buf = state.sources_popup.bufnr

  -- Close keymaps on all panes
  for _, popup in ipairs({ state.input_popup, state.answer_popup, state.sources_popup }) do
    for _, key in ipairs({ "q", "<Esc>" }) do
      popup:map("n", key, close_ui, { noremap = true, silent = true })
    end
  end

  -- Sources: <Enter> opens PDF at page
  state.sources_popup:map("n", "<CR>", function()
    local line_nr = vim.api.nvim_win_get_cursor(state.sources_popup.winid)[1]
    local src = state.current_sources[line_nr]
    if src and src.filepath and src.filepath ~= "" then
      pdfopen.open(
        src.filepath, src.page or 1,
        src.section or "", src.text_preview or "",
        config.options.pdf_viewer
      )
    end
  end, { noremap = true, silent = true })

  -- Input: submit on <CR> (normal) or <Enter> (insert)
  local function do_submit()
    if state.thinking then return end
    vim.cmd("stopinsert")
    local lines = vim.api.nvim_buf_get_lines(state.input_popup.bufnr, 0, -1, false)
    submit_query(vim.trim(table.concat(lines, " ")), opts.context)
  end

  state.input_popup:map("n", "<CR>", do_submit, { noremap = true, silent = true })
  state.input_popup:map("i", "<CR>", do_submit, { noremap = true, silent = true })
  state.input_popup:map("i", "<C-CR>", do_submit, { noremap = true, silent = true })

  -- Focus input in insert mode
  vim.api.nvim_set_current_win(state.input_popup.winid)
  vim.cmd("startinsert")

  -- Pre-filled query (e.g. from :DocSenseQuery some question)
  if opts.query then
    vim.api.nvim_buf_set_lines(state.input_popup.bufnr, 0, -1, false, { opts.query })
    vim.cmd("stopinsert")
    submit_query(opts.query, opts.context)
  end
end

function M.close()
  close_ui()
end

return M
