local M = {}

local function open_evince(filepath, page)
  vim.fn.jobstart({ "evince", string.format("--page-label=%d", page), filepath })
end

local function open_zathura(filepath, page)
  -- zathura uses 0-indexed pages
  vim.fn.jobstart({ "zathura", "--page", tostring(page - 1), filepath })
end

local function open_xdg(filepath)
  vim.fn.jobstart({ "xdg-open", filepath })
end

local function open_text_fallback(filepath, page, section, text_preview)
  local lines = {
    string.format("-- DocSense Source: %s (page %d)", vim.fn.fnamemodify(filepath, ":t"), page),
    section ~= "" and string.format("-- Section: %s", section) or nil,
    "",
  }
  -- Remove nil entries
  local clean = {}
  for _, l in ipairs(lines) do
    if l then table.insert(clean, l) end
  end
  for _, line in ipairs(vim.split(text_preview or "", "\n")) do
    table.insert(clean, line)
  end

  local buf = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_buf_set_lines(buf, 0, -1, false, clean)
  vim.api.nvim_buf_set_option(buf, "buftype", "nofile")
  vim.api.nvim_buf_set_option(buf, "filetype", "markdown")
  vim.cmd("split")
  vim.api.nvim_win_set_buf(0, buf)
  vim.keymap.set("n", "q", "<cmd>bd!<CR>", { buffer = buf, silent = true })
end

function M.open(filepath, page, section, text_preview, viewer)
  viewer = viewer or "auto"
  section = section or ""
  text_preview = text_preview or ""

  if viewer == "evince" then
    open_evince(filepath, page)
  elseif viewer == "zathura" then
    open_zathura(filepath, page)
  elseif viewer == "xdg-open" then
    open_xdg(filepath)
  elseif viewer == "text" then
    open_text_fallback(filepath, page, section, text_preview)
  else
    -- auto: try in order
    if vim.fn.executable("evince") == 1 then
      open_evince(filepath, page)
    elseif vim.fn.executable("zathura") == 1 then
      open_zathura(filepath, page)
    elseif vim.fn.executable("xdg-open") == 1 then
      open_xdg(filepath)
    else
      open_text_fallback(filepath, page, section, text_preview)
    end
  end
end

return M
