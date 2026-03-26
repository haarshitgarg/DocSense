local M = {}

M.defaults = {
  backend_url = "http://localhost:8000",
  n_results = 6,
  -- "auto" tries evince → zathura → xdg-open → text buffer
  pdf_viewer = "auto",
  keymap = {
    query = "<leader>dq",
    results = "<leader>dr",
    ingest = "<leader>di",
    list_docs = "<leader>dl",
  },
}

M.options = {}

function M.setup(opts)
  M.options = vim.tbl_deep_extend("force", M.defaults, opts or {})
end

return M
