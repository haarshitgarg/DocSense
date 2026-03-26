---
--- In-memory query history for the current Neovim session.
--- Entries are newest-first. Each entry:
---   { id, query, context, status, answer, sources, timestamp }
--- status: "pending" | "done" | "error"
---

local M = {}

local entries = {}
local next_id = 1

--- Add a new pending query. Returns the entry id.
function M.add(query, context)
  local id = next_id
  next_id = next_id + 1
  table.insert(entries, 1, {
    id = id,
    query = query,
    context = context,
    status = "pending",
    answer = nil,
    sources = {},
    timestamp = os.time(),
  })
  return id
end

--- Update an existing entry with result data.
function M.update(id, status, answer, sources)
  for _, e in ipairs(entries) do
    if e.id == id then
      e.status = status
      e.answer = answer
      e.sources = sources or {}
      return
    end
  end
end

--- Return the entry with the given id, or nil.
function M.get(id)
  for _, e in ipairs(entries) do
    if e.id == id then return e end
  end
end

--- Return all entries (newest first).
function M.all()
  return entries
end

return M
