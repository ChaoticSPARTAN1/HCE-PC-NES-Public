-- Usage: Mesen --testRunner shot.lua rom ; env SHOT_DIR, frames list
local dir = os.getenv("SHOT_DIR") or "."
local frames = 0
local marks = {120, 400, 700, 1000, 1400}
local pressStart = {[200]=true,[201]=true,[202]=true,[500]=true,[501]=true,[502]=true}
emu.addEventCallback(function()
  frames = frames + 1
  if pressStart[frames] then emu.setInput({start=true}, 0) end
  if frames > 800 and frames < 1300 then emu.setInput({up=true, right=(frames%60<30)}, 0) end
  for i,m in ipairs(marks) do
    if frames == m then local f = io.open(dir.."/f"..m..".png","wb"); f:write(emu.takeScreenshot()); f:close() end
  end
  if frames >= 1450 then emu.stop(0) end
end, emu.eventType.endFrame)
