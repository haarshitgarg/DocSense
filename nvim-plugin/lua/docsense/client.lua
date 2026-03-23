---
--- Simple async HTTP client for DocSense.
--- Fires a single POST, waits for the full JSON response (stdout_buffered=true),
--- then calls back with the parsed result.
---
--- No SSE/streaming — the backend blocks until claude CLI finishes,
--- then returns {answer, sources} as plain JSON.
---

local M = {}

---@param url string  Backend base URL
---@param payload table  Will be JSON-encoded as the request body
---@param on_success fun(answer: string, sources: table[])
---@param on_error fun(msg: string)
---@return number job_id
function M.query(url, payload, on_success, on_error)
  local body = vim.fn.json_encode(payload)

  return vim.fn.jobstart({
    "curl",
    "--silent",
    "--show-error",
    "-X", "POST",
    "-H", "Content-Type: application/json",
    "-d", body,
    url .. "/query",
  }, {
    stdout_buffered = true,
    stderr_buffered = true,

    on_stdout = function(_, data, _)
      local raw = table.concat(data, "")
      if raw == "" then return end

      local ok, resp = pcall(vim.fn.json_decode, raw)
      vim.schedule(function()
        if not ok or type(resp) ~= "table" then
          on_error("Bad JSON from backend: " .. raw:sub(1, 200))
          return
        end
        if resp.detail then
          on_error(resp.detail)
          return
        end
        on_success(resp.answer or "", resp.sources or {})
      end)
    end,

    on_stderr = function(_, data, _)
      local msg = table.concat(data, ""):match("^%s*(.-)%s*$")
      if msg ~= "" then
        vim.schedule(function() on_error(msg) end)
      end
    end,

    on_exit = function(_, code, _)
      if code ~= 0 then
        vim.schedule(function() on_error("curl exited with code " .. code) end)
      end
    end,
  })
end

return M
