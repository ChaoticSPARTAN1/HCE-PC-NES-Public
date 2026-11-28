-- Scripted input + screenshots. Env: SHOT_DIR, SCRIPT (inline "frame:buttons;..." where buttons letters U D L R A B S T(start) E(select))
local dir = os.getenv("SHOT_DIR") or "."
local script = os.getenv("SCRIPT") or ""
local shots = {}
for s in string.gmatch(os.getenv("SHOTS") or "", "%d+") do shots[tonumber(s)] = true end
local endf = tonumber(os.getenv("END") or "600")
local events = {}
for f1, f2, b in string.gmatch(script, "(%d+)%-(%d+):(%a*)") do table.insert(events, {tonumber(f1), tonumber(f2), b}) end
local frames = 0
local pokes = {}
for f, a, v in string.gmatch(os.getenv("POKE") or "", "(%d+):(%x+):(%x+)") do table.insert(pokes, {tonumber(f), tonumber(a,16), tonumber(v,16)}) end
local watch = nil
if os.getenv("WATCH") then watch = {} for h in string.gmatch(os.getenv("WATCH"), "%x+") do table.insert(watch, tonumber(h, 16)) end end
local every = tonumber(os.getenv("EVERY") or "60")
local log = io.open(dir.."/watch.txt","w")
local function applyInput()
  for p = 0, 1 do
    local inp = {}
    for _, e in ipairs(events) do
      if (frames+1) >= e[1] and (frames+1) <= e[2] then
        local b = e[3]
        local pl = 0
        if string.sub(b,1,1) == "P" then pl = 1; b = string.sub(b,2) end
        if pl == p then
          if string.find(b,"U") then inp.up=true end
          if string.find(b,"D") then inp.down=true end
          if string.find(b,"L") then inp.left=true end
          if string.find(b,"R") then inp.right=true end
          if string.find(b,"A") then inp.a=true end
          if string.find(b,"B") then inp.b=true end
          if string.find(b,"T") then inp.start=true end
          if string.find(b,"E") then inp.select=true end
        end
      end
    end
    emu.setInput(inp, 0, p)
  end
end
emu.addEventCallback(applyInput, emu.eventType.inputPolled)
emu.addEventCallback(function()
  frames = frames + 1
  if watch and (frames % every == 0) then
    local line = tostring(frames)
    for _, a in ipairs(watch) do line = line .. " " .. string.format("%02X", emu.read(a, emu.memType.nesDebug)) end
    local st = emu.getState()
    line = line .. string.format(" pc=%04X", st["cpu.pc"])
    log:write(line .. string.char(10)); log:flush()
  end
  for _, pk in ipairs(pokes) do if pk[1] == frames then emu.write(pk[2], pk[3], emu.memType.nesDebug) end end
  if shots[frames] then local f = io.open(dir.."/f"..frames..".png","wb"); f:write(emu.takeScreenshot()); f:close() end
  if frames >= endf then emu.stop(0) end
end, emu.eventType.endFrame)
-- Optional trace: TRACE="addr=name ..." logs exec scanline/cycle, plus PPUMASK/PPUCTRL
-- writes, for frames TF1..TF2 (to SHOT_DIR/trace.txt)
if os.getenv("TRACE") then
  local t1, t2 = tonumber(os.getenv("TF1") or "0"), tonumber(os.getenv("TF2") or "0")
  local tl = io.open(dir.."/trace.txt","w")
  local function on() return frames+1 >= t1 and frames+1 <= t2 end
  for a, nm in string.gmatch(os.getenv("TRACE"), "(%x+)=([%w_]+)") do
    emu.addMemoryCallback(function()
      if on() then local st = emu.getState(); tl:write(string.format("%d %s sl=%d cyc=%d\n", frames+1, nm, st["ppu.scanline"], st["ppu.cycle"])); tl:flush() end
    end, emu.callbackType.exec, tonumber(a, 16))
  end
  emu.addMemoryCallback(function(addr, val)
    if on() then local st = emu.getState(); tl:write(string.format("%d   w%04X=%02X sl=%d cyc=%d\n", frames+1, addr, val, st["ppu.scanline"], st["ppu.cycle"])); tl:flush() end
  end, emu.callbackType.write, 0x2000, 0x2001)
  if os.getenv("TMMC") then emu.addMemoryCallback(function(addr, val)
    if on() then local st = emu.getState(); tl:write(string.format("%d   m%04X=%02X sl=%d cyc=%d\n", frames+1, addr, val, st["ppu.scanline"], st["ppu.cycle"])); tl:flush() end
  end, emu.callbackType.write, 0xC000, 0xFFFF) end
end
-- Optional: OAMF=frame dumps sprite RAM (index y tile attr x) to SHOT_DIR/oam.txt
if os.getenv("OAMF") then
  local of = tonumber(os.getenv("OAMF"))
  emu.addEventCallback(function()
    if frames == of then
      local o = io.open(dir.."/oam.txt","w")
      for i = 0, 63 do
        o:write(string.format("%d %d %02X %02X %d\n", i, emu.read(i*4, emu.memType.nesSpriteRam), emu.read(i*4+1, emu.memType.nesSpriteRam), emu.read(i*4+2, emu.memType.nesSpriteRam), emu.read(i*4+3, emu.memType.nesSpriteRam)))
      end
      o:close()
    end
  end, emu.eventType.endFrame)
end
-- Optional: OAMCHK="<irq_blank addr>" counts, each frame just before the blank's OAM DMA,
-- the bytes where the PPU's OAM differs from the CPU page it was DMA'd from (oam_page,
-- zero-page $14 or OAMPAGE=<hex addr>): hardware OAM corruption/decay (enable Mesen's
-- OamDecay / PpuOamRowCorruption). Per-frame counts go to SHOT_DIR/oamchk.txt.
if os.getenv("OAMCHK") then
  local pg_addr = tonumber(os.getenv("OAMPAGE") or "14", 16)
  local oc = io.open(dir.."/oamchk.txt","w")
  emu.addMemoryCallback(function()
    local page = emu.read(pg_addr, emu.memType.nesDebug)
    local n, ent = 0, {}
    for i = 0, 255 do
      local a, b = emu.read(i, emu.memType.nesSpriteRam), emu.read(page*256 + i, emu.memType.nesDebug)
      if (i & 3) == 2 then a = a & 0xE3; b = b & 0xE3 end   -- attribute bits 2-4 don't exist in OAM
      if a ~= b then
        n = n + 1; ent[(i >> 2)] = true
      end
    end
    local list = {}
    for e, _ in pairs(ent) do table.insert(list, e) end
    table.sort(list)
    oc:write(string.format("%d %d %s\n", frames+1, n, table.concat(list, ",")))
  end, emu.callbackType.exec, tonumber(os.getenv("OAMCHK"), 16))
end
