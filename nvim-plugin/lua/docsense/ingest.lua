local config = require("docsense.config")

local M = {}

function M.ingest_file(filepath, doc_id, force)
  local opts = config.options
  local payload = vim.fn.json_encode({
    filepath = filepath,
    doc_id = doc_id or vim.NIL,
    force = force or false,
  })

  local fname = vim.fn.fnamemodify(filepath, ":t")
  vim.notify("DocSense: ingesting " .. fname .. "...", vim.log.levels.INFO)

  vim.fn.jobstart({
    "curl", "--silent", "-X", "POST",
    "-H", "Content-Type: application/json",
    "-d", payload,
    opts.backend_url .. "/ingest",
  }, {
    stdout_buffered = true,
    on_stdout = function(_, data, _)
      local body = table.concat(data, "")
      local ok, resp = pcall(vim.fn.json_decode, body)
      vim.schedule(function()
        if ok and resp and resp.status == "ok" then
          vim.notify(
            string.format("DocSense: ingested %s (%d chunks)", fname, resp.chunk_count),
            vim.log.levels.INFO
          )
        else
          local err = (ok and resp and resp.detail) or body or "unknown error"
          vim.notify("DocSense ingest failed: " .. err, vim.log.levels.ERROR)
        end
      end)
    end,
    on_stderr = function(_, data, _)
      local msg = table.concat(data, ""):match("^(.-)%s*$")
      if msg ~= "" then
        vim.schedule(function()
          vim.notify("DocSense ingest error: " .. msg, vim.log.levels.ERROR)
        end)
      end
    end,
  })
end

function M.ingest_picker()
  -- Use vim.ui.input to ask for a file path
  -- (integrates with telescope/fzf-lua/snacks pickers that override vim.ui.input)
  vim.ui.input({ prompt = "PDF path to ingest: ", completion = "file" }, function(input)
    if not input or input == "" then return end
    local path = vim.fn.expand(input)
    if vim.fn.filereadable(path) == 0 then
      vim.notify("DocSense: file not found: " .. path, vim.log.levels.ERROR)
      return
    end
    M.ingest_file(path)
  end)
end

function M.list_docs()
  local opts = config.options
  vim.fn.jobstart({
    "curl", "--silent", opts.backend_url .. "/ingest/documents",
  }, {
    stdout_buffered = true,
    on_stdout = function(_, data, _)
      local body = table.concat(data, "")
      local ok, resp = pcall(vim.fn.json_decode, body)
      vim.schedule(function()
        if not ok or not resp or not resp.documents then
          vim.notify("DocSense: failed to list documents", vim.log.levels.WARN)
          return
        end
        if #resp.documents == 0 then
          vim.notify("DocSense: no documents ingested yet", vim.log.levels.INFO)
          return
        end
        local lines = { "DocSense — Ingested Documents:", "" }
        for _, doc in ipairs(resp.documents) do
          table.insert(lines, string.format("  %s  (%d chunks)  %s", doc.doc_id, doc.chunk_count, doc.filename))
        end
        vim.notify(table.concat(lines, "\n"), vim.log.levels.INFO)
      end)
    end,
  })
end

return M
