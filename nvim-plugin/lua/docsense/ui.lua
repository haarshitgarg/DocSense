---
--- Floating window UI: 3-pane layout (input → answer → sources).
--- Built with nui.nvim Layout + Popup.
---

local Layout = require("nui.layout")
local Popup = require("nui.popup")
local event = require("nui.utils.autocmd").event

local config = require("docsense.config")
local stream = require("docsense.stream")
local pdfopen = require("docsense.pdfopen")

local M = {}

-- Active state
local state = {
  layout = nil,
  input_popup = nil,
  answer_popup = nil,
  sources_popup = nil,
  answer_buf = nil,
  sources_buf = nil,
  current_sources = {},
  job_id = nil,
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
end

local function append_token(buf, token)
  if not vim.api.nvim_buf_is_valid(buf) then return end
  local line_count = vim.api.nvim_buf_line_count(buf)
  local last_line = vim.api.nvim_buf_get_lines(buf, line_count - 1, line_count, false)[1] or ""

  local parts = vim.split(token, "\n", { plain = true })
  if #parts == 1 then
    vim.api.nvim_buf_set_lines(buf, line_count - 1, line_count, false, { last_line .. parts[1] })
  else
    local new_lines = { last_line .. parts[1] }
    for i = 2, #parts do
      table.insert(new_lines, parts[i])
    end
    vim.api.nvim_buf_set_lines(buf, line_count - 1, -1, false, new_lines)
  end

  -- Auto-scroll answer window
  if state.answer_popup and state.answer_popup.winid and vim.api.nvim_win_is_valid(state.answer_popup.winid) then
    local new_count = vim.api.nvim_buf_line_count(buf)
    vim.api.nvim_win_set_cursor(state.answer_popup.winid, { new_count, 0 })
  end
end

local function render_sources(sources)
  state.current_sources = sources
  if not vim.api.nvim_buf_is_valid(state.sources_buf) then return end

  local lines = {}
  for i, src in ipairs(sources) do
    local line = string.format(
      "[%d] %s  p.%d  %s",
      i,
      vim.fn.fnamemodify(src.filename or "", ":t"),
      src.page or 0,
      src.section and src.section:sub(1, 50) or ""
    )
    table.insert(lines, line)
  end
  if #lines == 0 then
    lines = { "No sources found." }
  end
  table.insert(lines, "")
  table.insert(lines, "  <Enter> to open PDF at page")

  vim.api.nvim_buf_set_option(state.sources_buf, "modifiable", true)
  vim.api.nvim_buf_set_lines(state.sources_buf, 0, -1, false, lines)
  vim.api.nvim_buf_set_option(state.sources_buf, "modifiable", false)
end

local function submit_query(query_text)
  if query_text == "" then return end

  -- Clear answer buffer
  vim.api.nvim_buf_set_option(state.answer_buf, "modifiable", true)
  vim.api.nvim_buf_set_lines(state.answer_buf, 0, -1, false, { "" })

  -- Clear sources buffer
  vim.api.nvim_buf_set_option(state.sources_buf, "modifiable", true)
  vim.api.nvim_buf_set_lines(state.sources_buf, 0, -1, false, { "Retrieving..." })
  vim.api.nvim_buf_set_option(state.sources_buf, "modifiable", false)

  local opts = config.options
  local payload = {
    query = query_text,
    n_results = opts.n_results,
    stream = true,
  }

  state.job_id = stream.query_stream(
    opts.backend_url,
    payload,
    function(token) -- on_token
      append_token(state.answer_buf, token)
    end,
    function(sources) -- on_sources
      vim.api.nvim_buf_set_option(state.answer_buf, "modifiable", false)
      render_sources(sources)
    end,
    function() -- on_done
      state.job_id = nil
    end,
    function(err) -- on_error
      state.job_id = nil
      vim.api.nvim_buf_set_option(state.answer_buf, "modifiable", true)
      vim.api.nvim_buf_set_lines(state.answer_buf, -1, -1, false, {
        "",
        "-- Error: " .. (err or "unknown"),
      })
      vim.api.nvim_buf_set_option(state.answer_buf, "modifiable", false)
      vim.notify("DocSense error: " .. (err or "unknown"), vim.log.levels.ERROR)
    end
  )
end

function M.open(opts)
  opts = opts or {}
  if state.layout then
    close_ui()
  end

  -- Input popup
  state.input_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " DocSense — Query ", top_align = "center" },
    },
    win_options = { winhighlight = "Normal:Normal,FloatBorder:FloatBorder" },
  })

  -- Answer popup
  state.answer_popup = Popup({
    border = {
      style = "rounded",
      text = { top = " Answer ", top_align = "left" },
    },
    buf_options = { filetype = "markdown", modifiable = true },
    win_options = { wrap = true, linebreak = true, winhighlight = "Normal:Normal,FloatBorder:FloatBorder" },
  })

  -- Sources popup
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

  -- Keymaps: close
  local close_keys = { "q", "<Esc>" }
  for _, popup in ipairs({ state.input_popup, state.answer_popup, state.sources_popup }) do
    for _, key in ipairs(close_keys) do
      popup:map("n", key, close_ui, { noremap = true, silent = true })
    end
  end

  -- Sources: <Enter> opens PDF at page
  state.sources_popup:map("n", "<CR>", function()
    local cursor = vim.api.nvim_win_get_cursor(state.sources_popup.winid)
    local line_nr = cursor[1]
    local src = state.current_sources[line_nr]
    if src and src.filepath and src.filepath ~= "" then
      pdfopen.open(src.filepath, src.page or 1, src.section or "", src.text_preview or "", config.options.pdf_viewer)
    end
  end, { noremap = true, silent = true })

  -- Input: <Enter> in normal mode submits
  state.input_popup:map("n", "<CR>", function()
    local lines = vim.api.nvim_buf_get_lines(state.input_popup.bufnr, 0, -1, false)
    local query_text = vim.trim(table.concat(lines, " "))
    submit_query(query_text)
  end, { noremap = true, silent = true })

  -- Input: <C-CR> or <S-Enter> in insert mode submits
  state.input_popup:map("i", "<C-CR>", function()
    vim.cmd("stopinsert")
    local lines = vim.api.nvim_buf_get_lines(state.input_popup.bufnr, 0, -1, false)
    local query_text = vim.trim(table.concat(lines, " "))
    submit_query(query_text)
  end, { noremap = true, silent = true })

  -- Also allow Enter in insert mode to submit (since it's a query box, not a text area)
  state.input_popup:map("i", "<CR>", function()
    vim.cmd("stopinsert")
    local lines = vim.api.nvim_buf_get_lines(state.input_popup.bufnr, 0, -1, false)
    local query_text = vim.trim(table.concat(lines, " "))
    submit_query(query_text)
  end, { noremap = true, silent = true })

  -- Focus input in insert mode
  vim.api.nvim_set_current_win(state.input_popup.winid)
  vim.cmd("startinsert")

  -- If pre-filled query provided (e.g. from visual selection), submit immediately
  if opts.query then
    vim.api.nvim_buf_set_lines(state.input_popup.bufnr, 0, -1, false, { opts.query })
    vim.cmd("stopinsert")
    submit_query(opts.query)
  end
end

function M.close()
  close_ui()
end

return M
