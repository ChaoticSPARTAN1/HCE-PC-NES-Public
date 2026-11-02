-- Exclusive CPU cycle profile by labelled region, with interrupts accounted
-- separately. PROF="name=addr,..." marks region starts (hex CPU addresses).
-- NMI / IRQ time is charged to "nmi"/"irq" and the interrupted region resumes
-- when the CPU returns to the pushed address.
local dir = os.getenv("SHOT_DIR") or "."
local endf = tonumber(os.getenv("END") or "600")
local acc, stack = {}, {}
local cur, start = "main", 0
local frames = 0
local function cyc() return emu.getState()["cpu.cycleCount"] end
local function switch(to)
  local c = cyc()
  acc[cur] = (acc[cur] or 0) + (c - start)
  cur = to; start = c
end
for n, a, b in string.gmatch(os.getenv("PROF") or "", "([%w_]+)=(%x+)@([%-%d]+)") do
  local addr = tonumber(a, 16)
  local bank = tonumber(b)
  emu.addMemoryCallback(function()
    if #stack ~= 0 then return end
    if bank and emu.read(0xF6, emu.memType.nesDebug) ~= bank then return end
    switch(n)
  end, emu.callbackType.exec, addr, addr)
end
local function on_int(kind)
  return function()
    local st = emu.getState()
    local sp = st["cpu.sp"]
    local lo = emu.read(0x100 + ((sp + 2) & 0xFF), emu.memType.nesDebug)
    local hi = emu.read(0x100 + ((sp + 3) & 0xFF), emu.memType.nesDebug)
    local ret = hi * 256 + lo
    table.insert(stack, {cur, ret})
    switch(kind)
    local id
    id = emu.addMemoryCallback(function()
      local top = stack[#stack]
      if top and top[2] == ret then
        table.remove(stack)
        switch(top[1])
        emu.removeMemoryCallback(id, emu.callbackType.exec, ret, ret)
      end
    end, emu.callbackType.exec, ret, ret)
  end
end
emu.addEventCallback(on_int("nmi"), emu.eventType.nmi)
emu.addEventCallback(on_int("irq"), emu.eventType.irq)
local script = os.getenv("SCRIPT") or ""
local events = {}
for f1, f2, b in string.gmatch(script, "(%d+)%-(%d+):(%a*)") do table.insert(events, {tonumber(f1), tonumber(f2), b}) end
emu.addEventCallback(function()
  for p = 0, 1 do
    local inp = {}
    for _, e in ipairs(events) do
      if frames + 1 >= e[1] and frames + 1 <= e[2] then
        local b = e[3]; local pl = 0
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
emu.addEventCallback(function()
  frames = frames + 1
  if frames >= endf then
    switch(cur)
    local total = 0
    for _, v in pairs(acc) do total = total + v end
    local keys = {}
    for k in pairs(acc) do table.insert(keys, k) end
    table.sort(keys, function(a, b) return acc[a] > acc[b] end)
    local f = io.open(dir .. "/profile.txt", "w")
    for _, k in ipairs(keys) do
      f:write(string.format("%-14s %10d cyc %5.1f%%  %6.0f/frame\n", k, acc[k], 100 * acc[k] / total, acc[k] / frames))
    end
    f:close()
    emu.stop(0)
  end
end, emu.eventType.endFrame)
