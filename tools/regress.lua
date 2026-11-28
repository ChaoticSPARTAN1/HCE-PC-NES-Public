-- Mesen test-runner script for tools/regress.py (one scenario per run).
-- Env: OUT (dir), END (last frame), SCRIPT ("f1-f2:buttons;..." as tools/play.lua,
-- P prefix = player 2), SHOTS ("f1-f2" screenshot range), TF1/TF2 (trace window),
-- TRACE ("addr=name ..." exec points, logged with scanline/dot and X),
-- HOLD ("addr=val ..." written every frame from HOLDF), WATCH ("addr ..." bytes logged
-- every traced frame). Output: OUT/trace.txt, OUT/watch.txt, OUT/oam.txt, OUT/f<N>.png
local out = os.getenv("OUT")
local endf = tonumber(os.getenv("END") or "600")
local t1, t2 = tonumber(os.getenv("TF1") or "0"), tonumber(os.getenv("TF2") or "0")
local s1, s2 = 0, -1
for a, b in string.gmatch(os.getenv("SHOTS") or "", "(%d+)%-(%d+)") do s1, s2 = tonumber(a), tonumber(b) end
local events = {}
for f1, f2, b in string.gmatch(os.getenv("SCRIPT") or "", "(%d+)%-(%d+):(%a*)") do
  table.insert(events, {tonumber(f1), tonumber(f2), b})
end
local holds = {}
for a, v in string.gmatch(os.getenv("HOLD") or "", "(%x+)=(%x+)") do table.insert(holds, {tonumber(a, 16), tonumber(v, 16)}) end
local holdf = tonumber(os.getenv("HOLDF") or "0")
-- CHASE="ang xl xh yl yh flags bot dist" (hex array bases, decimal bot index and distance)
local chase = nil
if (os.getenv("CHASE") or "") ~= "" then
  local v = {}
  for t in string.gmatch(os.getenv("CHASE"), "%w+") do table.insert(v, t) end
  chase = {ang = tonumber(v[1], 16), xl = tonumber(v[2], 16), xh = tonumber(v[3], 16), yl = tonumber(v[4], 16),
           yh = tonumber(v[5], 16), fl = tonumber(v[6], 16), bot = tonumber(v[7]), dist = tonumber(v[8])}
end
local watch = {}
for a in string.gmatch(os.getenv("WATCH") or "", "%x+") do table.insert(watch, tonumber(a, 16)) end
local frames = 0
local function on() return frames + 1 >= t1 and frames + 1 <= t2 end
local tl = io.open(out .. "/trace.txt", "w")
local wl = io.open(out .. "/watch.txt", "w")
local ol = io.open(out .. "/oam.txt", "w")
local oc = io.open(out .. "/oamchk.txt", "w")
-- Snapshot the actual DMA source and destination rotation, rather than a page
-- pointer which can change on a later upload flip. Attribute bits 2..4 are absent.
local expected, oamaddr = nil, 0
emu.addMemoryCallback(function(_, value) oamaddr = value end,
  emu.callbackType.write, 0x2003, 0x2003)
emu.addMemoryCallback(function(_, page)
  expected = {}
  for i = 0, 255 do
    expected[(i + oamaddr) & 255] = emu.read(page * 256 + i, emu.memType.nesDebug)
  end
end, emu.callbackType.write, 0x4014, 0x4014)
emu.addMemoryCallback(function()
  if on() and expected then
    local n = 0
    for i = 0, 255 do
      local a, b = emu.read(i, emu.memType.nesSpriteRam), expected[i]
      if (i & 3) == 2 then a = a & 0xE3; b = b & 0xE3 end
      if a ~= b then n = n + 1 end
    end
    oc:write(string.format("%d %d\n", frames + 1, n))
  end
end, emu.callbackType.exec, tonumber(os.getenv("OAMCHK"), 16))

emu.addEventCallback(function()
  for p = 0, 1 do
    local inp = {}
    for _, e in ipairs(events) do
      if (frames + 1) >= e[1] and (frames + 1) <= e[2] then
        local b = e[3]
        local pl = 0
        if string.sub(b, 1, 1) == "P" then pl = 1; b = string.sub(b, 2) end
        if pl == p then
          if string.find(b, "U") then inp.up = true end
          if string.find(b, "D") then inp.down = true end
          if string.find(b, "L") then inp.left = true end
          if string.find(b, "R") then inp.right = true end
          if string.find(b, "A") then inp.a = true end
          if string.find(b, "B") then inp.b = true end
          if string.find(b, "T") then inp.start = true end
          if string.find(b, "E") then inp.select = true end
        end
      end
    end
    emu.setInput(inp, 0, p)
  end
end, emu.eventType.inputPolled)

for a, nm in string.gmatch(os.getenv("TRACE") or "", "(%x+)=([%w_]+)") do
  emu.addMemoryCallback(function()
    if on() then
      local st = emu.getState()
      tl:write(string.format("%d %s %d %d %d\n", frames + 1, nm, st["ppu.scanline"], st["ppu.cycle"], st["cpu.x"]))
    end
  end, emu.callbackType.exec, tonumber(a, 16))
end
local function chaseTarget()
  if not chase or frames < holdf then return end
  local function rd(a, i) return emu.read(a + i, emu.memType.nesDebug) end
  local b = chase.bot
  if rd(chase.fl, b) < 0x80 then return end
  local ang = rd(chase.ang, 0) * 2 * math.pi / 256
  local x = rd(chase.xh, 0) * 256 + rd(chase.xl, 0) + math.floor(chase.dist * math.cos(ang))
  local y = rd(chase.yh, 0) * 256 + rd(chase.yl, 0) + math.floor(chase.dist * math.sin(ang))
  emu.write(chase.xh + b, (x >> 8) & 255, emu.memType.nesDebug); emu.write(chase.xl + b, x & 255, emu.memType.nesDebug)
  emu.write(chase.yh + b, (y >> 8) & 255, emu.memType.nesDebug); emu.write(chase.yl + b, y & 255, emu.memType.nesDebug)
end
if chase and (os.getenv('CHASEPC') or '') ~= '' then
  emu.addMemoryCallback(function()
    -- Input-clock look and player movement may advance after the previous
    -- picture. Align this synthetic target with the shooter at the actual
    -- weapon action, so the soak exercises combat events instead of aim lag.
    if emu.read(0xF6, emu.memType.nesDebug) == 1 and emu.getState()['cpu.x'] == 0 then chaseTarget() end
  end, emu.callbackType.exec, tonumber(os.getenv('CHASEPC'), 16))
end
emu.addMemoryCallback(function(addr, val)
  if on() and addr == 0x2001 then
    local st = emu.getState()
    tl:write(string.format("%d w2001=%02X %d %d 0\n", frames + 1, val, st["ppu.scanline"], st["ppu.cycle"]))
  end
end, emu.callbackType.write, 0x2001, 0x2001)

emu.addEventCallback(function()
  frames = frames + 1
  if frames >= holdf then
    for _, h in ipairs(holds) do emu.write(h[1], h[2], emu.memType.nesDebug) end
    chaseTarget()
  end
  if on() then
    if #watch > 0 then
      local line = tostring(frames)
      for _, a in ipairs(watch) do line = line .. " " .. string.format("%02X", emu.read(a, emu.memType.nesDebug)) end
      wl:write(line .. "\n")
    end
    -- visible sprites with an even tile (8x16: pattern table $0000 -> extra MMC3 A12 clocks)
    local even = 0
    for i = 0, 63 do
      local y = emu.read(i * 4, emu.memType.nesSpriteRam)
      local t = emu.read(i * 4 + 1, emu.memType.nesSpriteRam)
      if y < 0xEF and (t % 2) == 0 then even = even + 1 end
    end
    if even > 0 then ol:write(string.format("%d %d\n", frames, even)) end
  end
  if frames >= s1 and frames <= s2 then
    local f = io.open(out .. "/f" .. frames .. ".png", "wb"); f:write(emu.takeScreenshot()); f:close()
  end
  if frames >= endf then tl:close(); wl:close(); ol:close(); oc:close(); emu.stop(0) end
end, emu.eventType.endFrame)
