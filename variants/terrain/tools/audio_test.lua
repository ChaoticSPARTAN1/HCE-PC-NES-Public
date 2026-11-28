-- Mesen 2 --testRunner script for build/audio_test.nes.
-- env: AUDIO_LABELS = ld65 -Ln label file, AUDIO_OUT = output dir, AUDIO_FRAMES = frames to run.
-- Writes AUDIO_OUT/apu_log.txt (frame addr value for every $4000-$4017 / $8000-$8001 write)
-- and AUDIO_OUT/audio_test_result.txt; exit code 0 = pass, 1 = fail.
local out = os.getenv("AUDIO_OUT") or "."
local maxFrames = tonumber(os.getenv("AUDIO_FRAMES") or "7800")
local costLimit = tonumber(os.getenv("AUDIO_COST_LIMIT") or "1500")
local addr = {}
for line in io.lines(os.getenv("AUDIO_LABELS")) do
  local a, name = line:match("^al%s+(%x+)%s+%.(%S+)")
  if a then addr[name] = tonumber(a, 16) end
end

local log = io.open(out .. "/apu_log.txt", "w")
local costlog = io.open(out .. "/audio_cost.txt", "w")
local frame = 0
local t0 = nil
local maxCost, maxCostFrame, sumCost, nCost = 0, 0, 0, 0
local hist = {}
local select, r6, dmcBank = 0, -1, -1
local dmcStarts, swapsWhileDmc, r6BadFrames, dmcActiveFrames = 0, 0, 0, 0
local swapRem, wrongFetches = nil, 0
local lastMain, mainStalls, nmiStalls, lastNmi = -1, 0, 0, -1
local levels = {}

local function st() return emu.getState() end

emu.addMemoryCallback(function() t0 = st()["cpu.cycleCount"] end, emu.callbackType.exec, addr.nmi_audio)
emu.addMemoryCallback(function()
  if t0 then
    local c = st()["cpu.cycleCount"] - t0
    t0 = nil
    sumCost = sumCost + c; nCost = nCost + 1
    if c > maxCost then maxCost = c; maxCostFrame = frame end
    costlog:write(frame, " ", c, "\n")
    local b = math.floor(c / 100) * 100
    hist[b] = (hist[b] or 0) + 1
  end
end, emu.callbackType.exec, addr.nmi_after_audio)

emu.addMemoryCallback(function(a, v)
  log:write(frame, " ", string.format("%04X %02X", a, v), "\n")
  if a == 0x4015 and (v & 0x10) ~= 0 then dmcStarts = dmcStarts + 1; dmcBank = r6 end
end, emu.callbackType.write, 0x4000, 0x4017)

emu.addMemoryCallback(function(a, v)
  if a == 0x8000 then select = v
  elseif (select & 7) == 6 then
    log:write(frame, " ", string.format("R6 %02X", v), "\n")
    r6 = v
    local rem = st()["apu.dmc.bytesRemaining"]
    if v ~= dmcBank and rem > 0 then
      swapsWhileDmc = swapsWhileDmc + 1
      swapRem = rem
    elseif v == dmcBank and swapRem then
      -- the DMC fetched a byte while R6 pointed at the song bank: one wrong sample byte
      if rem ~= swapRem then wrongFetches = wrongFetches + 1 end
      swapRem = nil
    end
  end
end, emu.callbackType.write, 0x8000, 0x8001)

local function u16(a) return emu.read(a, emu.memType.nesMemory) + 256 * emu.read(a + 1, emu.memType.nesMemory) end

emu.addEventCallback(function()
  frame = frame + 1
  local s = st()
  if s["apu.dmc.bytesRemaining"] > 0 then
    dmcActiveFrames = dmcActiveFrames + 1
    if r6 ~= dmcBank then r6BadFrames = r6BadFrames + 1 end
  end
  levels[s["apu.dmc.outputLevel"]] = true
  local m = u16(0x0306)
  if frame > 10 then
    if m == lastMain then mainStalls = mainStalls + 1 end
    local n = u16(0x0304)
    if n == lastNmi then nmiStalls = nmiStalls + 1 end
    lastNmi = n
  end
  lastMain = m
  if frame >= maxFrames then
    local magic = string.char(emu.read(0x300, emu.memType.nesMemory), emu.read(0x301, emu.memType.nesMemory),
                              emu.read(0x302, emu.memType.nesMemory), emu.read(0x303, emu.memType.nesMemory))
    local r7err = emu.read(0x308, emu.memType.nesMemory)
    local brk = emu.read(0x309, emu.memType.nesMemory)
    local loops = emu.read(0x30A, emu.memType.nesMemory)
    local nlev = 0
    for _ in pairs(levels) do nlev = nlev + 1 end
    local fails = {}
    if magic ~= "AUD!" then table.insert(fails, "magic") end
    if r7err ~= 0 then table.insert(fails, "R7/shadow corruption " .. r7err) end
    if brk ~= 0 then table.insert(fails, "BRK/IRQ " .. brk) end
    if loops < 1 then table.insert(fails, "script did not complete") end
    if mainStalls > 0 then table.insert(fails, "main loop stalled " .. mainStalls) end
    if nmiStalls > 0 then table.insert(fails, "NMI stalled " .. nmiStalls) end
    if wrongFetches > 0 then table.insert(fails, "DMC fetched from a swapped-out bank " .. wrongFetches) end
    if r6BadFrames > 0 then table.insert(fails, "R6 not on DMC bank at frame end " .. r6BadFrames) end
    if dmcStarts < 30 then table.insert(fails, "too few DMC starts " .. dmcStarts) end
    if nlev < 20 then table.insert(fails, "DMC output barely moved") end
    if maxCost > costLimit then table.insert(fails, "audio_update over budget " .. maxCost) end
    local f = io.open(out .. "/audio_test_result.txt", "w")
    f:write(string.format("frames=%d nmi=%d script_loops=%d\n", frame, u16(0x0304), loops))
    f:write(string.format("audio_update cycles (incl. jsr/rts): max=%d (frame %d) avg=%.1f n=%d\n",
                          maxCost, maxCostFrame, sumCost / math.max(1, nCost), nCost))
    local ks = {}
    for k in pairs(hist) do table.insert(ks, k) end
    table.sort(ks)
    for _, k in ipairs(ks) do f:write(string.format("  %4d-%4d: %d\n", k, k + 99, hist[k])) end
    f:write(string.format("dmc_starts=%d dmc_active_frames=%d dmc_levels_seen=%d swaps_while_dmc=%d dmc_fetches_during_swap=%d r6_bad_frames=%d\n",
                          dmcStarts, dmcActiveFrames, nlev, swapsWhileDmc, wrongFetches, r6BadFrames))
    f:write(string.format("r7_errors=%d brk=%d main_stalls=%d nmi_stalls=%d\n", r7err, brk, mainStalls, nmiStalls))
    f:write(#fails == 0 and "RESULT PASS\n" or ("RESULT FAIL: " .. table.concat(fails, "; ") .. "\n"))
    f:close()
    log:close()
    costlog:close()
    emu.stop(#fails == 0 and 0 or 1)
  end
end, emu.eventType.endFrame)
