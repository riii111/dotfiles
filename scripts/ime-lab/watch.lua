-- Run with rex do in one local session. Only react to changes in its focused pane.
local helper = os.getenv("HOME") .. "/Lab/442/switch"
local lastBlock, lastPID

local function update()
	local view = rex.session.view({})
	if not view then
		return
	end
	local block
	for _, window in ipairs(view.windows) do
		if window.window_id == view.active_window_id then
			block = window.focused_block_id
		end
	end
	local info = block and rex.block.call("com.superlogical.terminal", "process", { block_id = block })
	local pid = info and info.foreground and info.foreground.pid
	if block ~= lastBlock or pid ~= lastPID then
		lastBlock, lastPID = block, pid
		rex.exec({ helper, "abc" })
	end
end

rex.on("session_view_changed", update)
rex.on("terminal.process_changed", update)
update()
