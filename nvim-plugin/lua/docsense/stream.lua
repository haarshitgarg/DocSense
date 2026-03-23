---
--- SSE consumer via vim.fn.jobstart + curl.
--- Uses `curl --no-buffer -N` so tokens arrive as they are generated.
--- All buffer mutations happen inside vim.schedule() — jobstart callbacks
--- fire from a libuv thread and cannot touch the UI directly.
---

local M = {}

---@param url string  Backend base URL
---@param payload table  Query request body (will be JSON-encoded)
---@param on_token fun(token: string)  Called for each streamed token
---@param on_sources fun(sources: table[])  Called once with the sources list
---@param on_done fun()  Called when the stream ends
---@param on_error fun(msg: string)  Called on HTTP or parse error
---@return number job_id  Pass to vim.fn.jobstop() to cancel
function M.query_stream(url, payload, on_token, on_sources, on_done, on_error)
  local body = vim.fn.json_encode(payload)
  local pending_event = nil

  local job_id = vim.fn.jobstart({
    "curl",
    "--silent",
    "--no-buffer",
    "-N",
    "-X", "POST",
    "-H", "Content-Type: application/json",
    "-H", "Accept: text/event-stream",
    "-d", body,
    url .. "/query",
  }, {
    on_stdout = function(_, data, _)
      for _, line in ipairs(data) do
        line = line:match("^(.-)%s*$") -- trim trailing whitespace

        if vim.startswith(line, "event: ") then
          pending_event = line:sub(8)
        elseif vim.startswith(line, "data: ") then
          local json_str = line:sub(7)
          local ok, decoded = pcall(vim.fn.json_decode, json_str)
          if not ok then goto continue end

          if pending_event == "token" and decoded.token then
            vim.schedule(function() on_token(decoded.token) end)
          elseif pending_event == "sources" and decoded.sources then
            vim.schedule(function() on_sources(decoded.sources) end)
          elseif pending_event == "done" and decoded.done then
            vim.schedule(function() on_done() end)
          elseif pending_event == "error" and decoded.error then
            vim.schedule(function() on_error(decoded.error) end)
          end

          pending_event = nil
        end
        ::continue::
      end
    end,
    on_stderr = function(_, data, _)
      local msg = table.concat(data, "\n"):match("^(.-)%s*$")
      if msg ~= "" then
        vim.schedule(function() on_error(msg) end)
      end
    end,
    on_exit = function(_, code, _)
      if code ~= 0 then
        vim.schedule(function() on_error("curl exited with code " .. code) end)
      end
    end,
    stdout_buffered = false,
  })

  return job_id
end

return M
