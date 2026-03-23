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
  vim.notify("DocSense: ingesting " .. fname .. "…", vim.log.levels.INFO)

  local pending_event = nil

  vim.fn.jobstart({
    "curl",
    "--silent", "--no-buffer", "-N",
    "-X", "POST",
    "-H", "Content-Type: application/json",
    "-H", "Accept: text/event-stream",
    "-d", payload,
    opts.backend_url .. "/ingest",
  }, {
    stdout_buffered = false,

    on_stdout = function(_, data, _)
      for _, line in ipairs(data) do
        line = line:match("^(.-)%s*$")

        if vim.startswith(line, "event: ") then
          pending_event = line:sub(8)
        elseif vim.startswith(line, "data: ") then
          local raw = line:sub(7)
          local ok, decoded = pcall(vim.fn.json_decode, raw)
          if not ok then goto continue end

          vim.schedule(function()
            if pending_event == "progress" then
              local stage = decoded.stage or ""
              local msg = decoded.message or ""
              if stage == "embedding" and decoded.pct then
                -- Update a single notification for embedding progress
                vim.notify(
                  string.format("DocSense [%s]: embedding %d/%d (%d%%)",
                    fname, decoded.done, decoded.total, decoded.pct),
                  vim.log.levels.INFO
                )
              else
                vim.notify(
                  string.format("DocSense [%s]: %s %s", fname, stage, msg),
                  vim.log.levels.INFO
                )
              end
            elseif pending_event == "done" then
              vim.notify(
                string.format("DocSense: ✓ %s ingested (%d chunks)",
                  fname, decoded.chunk_count or 0),
                vim.log.levels.INFO
              )
            elseif pending_event == "error" then
              vim.notify(
                "DocSense ingest failed: " .. (decoded.detail or "unknown"),
                vim.log.levels.ERROR
              )
            end
          end)

          pending_event = nil
        end
        ::continue::
      end
    end,

    on_stderr = function(_, data, _)
      local msg = table.concat(data, ""):match("^%s*(.-)%s*$")
      if msg ~= "" then
        vim.schedule(function()
          vim.notify("DocSense ingest error: " .. msg, vim.log.levels.ERROR)
        end)
      end
    end,
  })
end

function M.ingest_picker()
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
          table.insert(lines, string.format("  %s  (%d chunks)  %s",
            doc.doc_id, doc.chunk_count, doc.filename))
        end
        vim.notify(table.concat(lines, "\n"), vim.log.levels.INFO)
      end)
    end,
  })
end

return M
