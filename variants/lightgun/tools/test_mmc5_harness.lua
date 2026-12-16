local out = os.getenv("H_OUT")
local sym = {}
for k, v in string.gmatch(os.getenv("H_SYMS"), "([%w_]+)=(%d+)") do
  sym[k] = tonumber(v)
end
local function rd(name) return emu.read(sym[name], emu.memType.nesDebug) end

local aim = {x = 128, y = 96}
emu.addEventCallback(function()
  emu.setInput({}, 0, 0)
  emu.setInput({x = aim.x, y = aim.y, trigger = false}, 0, 1)
end, emu.eventType.inputPolled)

local points = {
  {x = 50,  y = 28,  band = 0},
  {x = 128, y = 82,  band = 1},
  {x = 200, y = 136, band = 2},
  {x = 90,  y = 188, band = 3},
  {x = 170, y = 110, band = 1},
}

local nt_flips = 0
local last_nt = nil

local script = coroutine.create(function()
  for _ = 1, 30 do coroutine.yield() end

  local pres = rd("zap_present")
  print(string.format("BOOT: zap_present=%d frame=%d nt_flips=%d", pres, rd("frame_lo"), nt_flips))
  assert(pres == 1, "Expected zap_present == 1")

  for idx, pt in ipairs(points) do
    aim.x, aim.y = pt.x, pt.y
    for _ = 1, 18 do coroutine.yield() end
    local valid = rd("zap_valid")
    local zx, zy = rd("zap_x"), rd("zap_y")
    local dx, dy = math.abs(zx - pt.x), math.abs(zy - pt.y)
    print(string.format("PT%d target=(%d,%d) read=(%d,%d) valid=%d err=(%d,%d) nt_flips=%d",
      idx, pt.x, pt.y, zx, zy, valid, dx, dy, nt_flips))
    if idx == 3 then
      local f = assert(io.open(out .. "/harness_frame.png", "wb"))
      f:write(emu.takeScreenshot())
      f:close()
    end
    assert(valid == 1, "Expected zap_valid == 1")
    assert(dx <= 8 and dy <= 6, string.format("Zapper error too large: dx=%d dy=%d", dx, dy))
  end

  assert(nt_flips >= 5, "Expected 30 FPS nametable flips >= 5")
  print("ALL MMC5 HARNESS CHECKS PASSED!")
end)

emu.addEventCallback(function()
  if coroutine.status(script) == "dead" then return end
  local cur_nt = rd("nt_show_bit")
  if last_nt ~= nil and cur_nt ~= last_nt then
    nt_flips = nt_flips + 1
  end
  last_nt = cur_nt

  local ok, err = coroutine.resume(script)
  if not ok then
    print("FAIL:", err)
    emu.stop(1)
  elseif coroutine.status(script) == "dead" then
    emu.stop(0)
  end
end, emu.eventType.endFrame)
