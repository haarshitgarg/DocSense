---
--- Small floating input popup for submitting queries.
--- Fires a background HTTP request and dismisses immediately.
--- Use <leader>dr (query_picker) to browse results.
---

local Popup = require("nui.popup")
local config = require("docsense.config")
local client = require("docsense.client")
local history = require("docsense.history")

local M = {}

local state = { popup = nil }

local function close()
  if state.popup then
    state.popup:unmount()
    state.popup = nil
  end
end

function M.open(opts)
  opts = opts or {}
  if state.popup then close() end

  state.popup = Popup({
    position = { row = "35%", col = "50%" },
    size = { width = "55%", height = 1 },
    relative = "editor",
    border = {
      style = "rounded",
      text = { top = " DocSense ", top_align = "center" },
    },
    win_options = { winhighlight = "Normal:Normal,FloatBorder:FloatBorder" },
    enter = true,
  })

  state.popup:mount()

  state.popup:map("n", "<Esc>", close, { noremap = true, silent = true })
  state.popup:map("n", "q", close, { noremap = true, silent = true })

  local function do_submit()
    local lines = vim.api.nvim_buf_get_lines(state.popup.bufnr, 0, -1, false)
    local query_text = vim.trim(table.concat(lines, " "))
    if query_text == "" then
      close()
      return
    end

    close()

    local id = history.add(query_text, opts.context)
    vim.notify("DocSense: querying… (use <leader>dr to see results)", vim.log.levels.INFO)

    local cfg = config.options
    local payload = {
      query = query_text,
      n_results = cfg.n_results,
      context = opts.context or vim.NIL,
      doc_id = cfg.active_doc_id or vim.NIL,
    }

    client.query(cfg.backend_url, payload,
      function(answer, sources)
        history.update(id, "done", answer, sources)
        vim.notify("DocSense: answer ready — <leader>dr to view", vim.log.levels.INFO)
      end,
      function(msg)
        history.update(id, "error", "Error: " .. (msg or "unknown"), {})
        vim.notify("DocSense error: " .. (msg or "unknown"), vim.log.levels.ERROR)
      end
    )
  end

  state.popup:map("n", "<CR>", do_submit, { noremap = true, silent = true })
  state.popup:map("i", "<CR>", do_submit, { noremap = true, silent = true })

  vim.api.nvim_set_current_win(state.popup.winid)
  vim.cmd("startinsert")

  -- Pre-fill and auto-submit if query provided (e.g. from :DocSenseQuery)
  if opts.query then
    vim.api.nvim_buf_set_lines(state.popup.bufnr, 0, -1, false, { opts.query })
    -- Schedule auto-submit so popup renders first
    vim.schedule(do_submit)
  end
end

return M
