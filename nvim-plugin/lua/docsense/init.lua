local M = {}

function M.setup(opts)
  require("docsense.config").setup(opts)

  local cfg = require("docsense.config").options
  local input = require("docsense.query_input")
  local picker = require("docsense.query_picker")
  local ingest = require("docsense.ingest")

  -- Query: open small input popup
  vim.keymap.set("n", cfg.keymap.query, function()
    input.open()
  end, { desc = "DocSense: query documentation", noremap = true, silent = true })

  -- Query with visual selection as context
  vim.keymap.set("v", cfg.keymap.query, function()
    local start_pos = vim.fn.getpos("'<")
    local end_pos = vim.fn.getpos("'>")
    local lines = vim.api.nvim_buf_get_lines(0, start_pos[2] - 1, end_pos[2], false)
    if #lines > 0 then
      lines[#lines] = lines[#lines]:sub(1, end_pos[3])
      lines[1] = lines[1]:sub(start_pos[3])
    end
    local selected_text = table.concat(lines, "\n")
    input.open({ context = selected_text })
  end, { desc = "DocSense: query with selection as context", noremap = true, silent = true })

  -- Results: open query history picker
  vim.keymap.set("n", cfg.keymap.results, function()
    picker.open()
  end, { desc = "DocSense: browse query results", noremap = true, silent = true })

  -- Ingest a PDF
  vim.keymap.set("n", cfg.keymap.ingest, function()
    ingest.ingest_picker()
  end, { desc = "DocSense: ingest PDF", noremap = true, silent = true })

  -- List ingested documents
  vim.keymap.set("n", cfg.keymap.list_docs, function()
    ingest.list_docs()
  end, { desc = "DocSense: list documents", noremap = true, silent = true })

  -- User commands
  vim.api.nvim_create_user_command("DocSenseQuery", function(cmd_opts)
    if cmd_opts.args and cmd_opts.args ~= "" then
      input.open({ query = cmd_opts.args })
    else
      input.open()
    end
  end, { nargs = "?", desc = "DocSense: query documentation" })

  vim.api.nvim_create_user_command("DocSenseResults", function()
    picker.open()
  end, { desc = "DocSense: browse query results" })

  vim.api.nvim_create_user_command("DocSenseIngest", function(cmd_opts)
    if cmd_opts.args and cmd_opts.args ~= "" then
      local path = vim.fn.expand(cmd_opts.args)
      require("docsense.ingest").ingest_file(path)
    else
      ingest.ingest_picker()
    end
  end, { nargs = "?", complete = "file", desc = "DocSense: ingest PDF" })

  vim.api.nvim_create_user_command("DocSenseDocs", function()
    ingest.list_docs()
  end, { desc = "DocSense: list ingested documents" })
end

return M
