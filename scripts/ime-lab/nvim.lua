-- Opt in only for the current local Rex editor.
if not vim.env.REX_BLOCK or vim.env.SSH_CONNECTION or vim.env.SSH_TTY then
	return
end
local group = vim.api.nvim_create_augroup("RexImeLab", { clear = true })
local focused = true
local function switch(mode)
	local result = vim.system({ vim.env.HOME .. "/Lab/442/switch", mode }, { text = true }):wait(800)
	return result.code == 0 and result.stdout == "mixed\n"
end

vim.api.nvim_create_autocmd({ "FocusLost", "FocusGained", "InsertEnter", "InsertLeave", "VimLeavePre" }, {
	group = group,
	callback = function(ev)
		if ev.event == "FocusLost" then
			focused = false
		elseif ev.event == "FocusGained" then
			focused = true
		elseif focused and ev.event == "InsertLeave" then
			vim.b.rex_mixed = switch("normal")
		elseif focused and ev.event == "InsertEnter" and vim.b.rex_mixed then
			switch("mixed")
		elseif focused and ev.event == "VimLeavePre" then
			switch("abc")
		end
	end,
})
