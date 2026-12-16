local out = os.getenv("REF_OUT")
local frames = 0
local buttons = {}

emu.addEventCallback(function()
  emu.setInput(buttons, 0, 0)
end, emu.eventType.inputPolled)

emu.addEventCallback(function()
  frames = frames + 1
  if frames == 60 then
    buttons = {start = true}
  elseif frames == 64 then
    buttons = {}
  elseif frames == 110 then
    buttons = {up = true}
  elseif frames == 125 then
    buttons = {}
  end

  if frames == 30 or frames == 90 or frames == 120 or frames == 175 then
    local f = assert(io.open(string.format("%s/f%04d.png", out, frames), "wb"))
    f:write(emu.takeScreenshot())
    f:close()
  end

  if frames >= 180 then
    emu.stop(0)
  end
end, emu.eventType.endFrame)
