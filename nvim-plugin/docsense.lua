-- lazy.nvim plugin spec for DocSense
-- Copy or symlink this file to ~/.config/nvim/lua/plugins/docsense.lua

return {
  {
    dir = vim.fn.expand("~/Documents/vibecoding/DocSense/nvim-plugin"),
    name = "docsense",
    dependencies = {
      "nvim-lua/plenary.nvim",
      "MunifTanjim/nui.nvim",
    },
    config = function()
      require("docsense").setup({
        backend_url = "http://localhost:8000",
        n_results = 6,
        pdf_viewer = "auto", -- auto | evince | zathura | xdg-open | text
        keymap = {
          query = "<leader>dq",
          results = "<leader>dr",
          ingest = "<leader>di",
          list_docs = "<leader>dl",
        },
      })
    end,
  },
}
