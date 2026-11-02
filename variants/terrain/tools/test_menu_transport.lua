-- Actual Mesen 2 execution verifier. Expected synthetic bytes stay private.
local out, case = os.getenv('TRANSPORT_OUT'), os.getenv('TRANSPORT_CASE')
local fixture = dofile(out .. '/expected.lua')
local labels = {}
for line in io.lines(out .. '/labels.txt') do
  local a,n = line:match('^al%s+(%x+)%s+%.(%S+)')
  if a then labels[n] = tonumber(a,16) end
end
local trace = assert(io.open(out .. '/' .. case .. '.trace', 'w'))
local failures, seen = {}, {}
local function fail(s)
  if not seen[s] then failures[#failures+1]=s; seen[s]=true end
end
local function rd(a) return emu.read(a,emu.memType.nesMemory) end
local function wr(a,v) emu.write(a,v,emu.memType.nesMemory) end
local function state() return emu.getState() end
local function cycle() return state()['cpu.cycleCount'] end
local period = case == 'finite-slow' and 428 or 54
local rate = case == 'finite-slow' and 0 or 15
local select,r6,r7 = 0,-1,-1
local reg10,reg12,reg13 = 0,0,0
local ready, frame, startFrame, stage, triggerFrame = false,0,0,0,0
local runs, singleRuns, fetches, boundaries, aborts = 0,0,0,0,0
local index, active, lastFetch, streamFetches = 0,nil,nil,0
local maxLatency, maxDeltaError = 0,0
local terminal, stopped, triggered = false,false,false
local bitBytes, bitCount = {},0
local irqEntries, bufferedIrqs, nmiCollisions = 0,0,0
local nmiActive=false
emu.addMemoryCallback(function() nmiActive=true end,emu.callbackType.exec,labels.nmi)
emu.addMemoryCallback(function() nmiActive=false end,emu.callbackType.exec,labels.nmi_exit)
emu.addMemoryCallback(function()
  local s=state()
  irqEntries=irqEntries+1
  if s['apu.dmc.bytesRemaining'] ~= 0 then fail('DMC IRQ before final fetch') end
  if not s['apu.dmc.bufferEmpty'] then bufferedIrqs=bufferedIrqs+1 end
end,emu.callbackType.exec,labels.menu_stream_irq)
local function issue(cmd)
  if rd(0x300) ~= 0 then fail('command overwrite') end
  if cmd == 1 or cmd == 2 or cmd == 7 then
    index=0; lastFetch=nil; streamFetches=0; terminal=false
  end
  wr(0x302,rate); wr(0x300,cmd)
end
emu.addMemoryCallback(function()
  if ready then return end
  ready=true; startFrame=frame
  local keys={}
  for k,_ in pairs(state()) do if k:match('^apu%.dmc') then keys[#keys+1]=k end end
  table.sort(keys)
  local f=assert(io.open(out .. '/state-fields.txt','w')); f:write(table.concat(keys,',')); f:close()
  if case == 'deadline-negative' then wr(0x309,1) end
  issue((case == 'loop' or case == 'irq-stress' or case == 'deadline-negative') and 2 or case == 'max-run' and 7 or 1)
end,emu.callbackType.exec,labels.test_ready)

emu.addMemoryCallback(function(a,v)
  if a == 0x8000 then select=v
  elseif (select & 7) == 6 then
    if ready and state()['apu.dmc.bytesRemaining'] > 0 then fail('R6 switched before last fetch') end
    r6=v
    if ready then trace:write('B ',cycle(),' ',v,'\n') end
  elseif (select & 7) == 7 then r7=v end
end,emu.callbackType.write,0x8000,0x8001)

emu.addMemoryCallback(function(a,v)
  if not ready then return end
  local c=cycle()
  trace:write('W ',c,' ',string.format('%04X %02X',a,v),' ',state()['apu.dmc.bytesRemaining'],'\n')
  if a == 0x4010 then
    if active and rd(0xE9) ~= 3 and (v & 15) ~= (reg10 & 15) then fail('rate changed under buffered stream') end
    if active and (v & 0x80) == 0 and rd(0xE9) ~= 3 then
      if active.got ~= active.length then fail('terminal before last fetch') end
      terminal=true
    end
    reg10=v
  elseif a == 0x4011 then
    if rd(0xE9) ~= 0 then fail('DAC reset during transport lifetime')
    elseif case ~= 'preempt-dmc' or v ~= 0x40 then fail('unexpected legacy DAC write') end
  elseif a == 0x4012 then reg12=v
  elseif a == 0x4013 then reg13=v
  elseif a == 0x4015 then
    if (v & 16) == 0 then
      if active then aborts=aborts+1 end
      active=nil; lastFetch=nil; stopped=true
    elseif rd(0xE9) == 1 then
      if active then
        if active.got ~= active.length then fail('rearm truncated previous run') end
        boundaries=boundaries+1
        local latency=c-lastFetch
        maxLatency=math.max(maxLatency,latency)
        if latency >= period*8 then fail('rearm missed byte-buffer deadline') end
      end
      index=index+1; runs=runs+1
      local bank=(index-1)%4
      local length=fixture.lengths[bank+1]
      local address=0xC000
      if case == 'max-run' then bank=0; length=4081; address=0xD000 end
      if r6 ~= bank or reg12 ~= (address-0xC000)//64 or reg13 ~= (length-1)//16 then fail('wrong descriptor registers/bank') end
      if reg10 ~= (0x80 | rate) then fail('wrong stream rate/IRQ/loop register') end
      active={bank=bank,address=address,length=length,got=0,stream=true}
    else
      singleRuns=singleRuns+1
      if case ~= 'preempt-dmc' then fail('unexpected legacy single-run') end
      if r6 ~= 4 or reg12 ~= 16 or reg13 ~= 4 or reg10 ~= 8 then fail('wrong ordinary DMC preemption registers') end
      active={bank=4,address=0xC400,length=65,got=0,stream=false}
    end
  end
end,emu.callbackType.write,0x4010,0x4015)

emu.addMemoryCallback(function(a,v)
  if not ready then return end
  -- Only the ordinary driver's resident table reads are excluded, never DMA.
  if rd(0xE9) == 0 and r6 == 4 and a < 0xC400 then return end
  if not active then fail('unexpected sample fetch after stop'); return end
  local c,s=cycle(),state()
  if active.got >= active.length then fail('too many sample fetches'); return end
  local address=active.address+active.got
  local expected=fixture.banks[active.bank+1][address-0xC000+1]
  if r6 ~= active.bank or a ~= address or v ~= expected then fail('actual DMC byte/address/bank mismatch') end
  trace:write('F ',c,' ',r6,' ',string.format('%04X %02X',a,v),' ',s['apu.dmc.outputLevel'],'\n')
  active.got=active.got+1; fetches=fetches+1
  if case == 'bitstream' then bitBytes[#bitBytes+1]=expected end
  if active.stream and active.got == active.length and nmiActive then nmiCollisions=nmiCollisions+1 end
  if active.stream then
    streamFetches=streamFetches+1
    if lastFetch and streamFetches > 2 then
      local delta=math.abs((c-lastFetch)-period*8)
      maxDeltaError=math.max(maxDeltaError,delta)
      if delta > 4 then fail('DMC fetch discontinuity/rate timing') end
    end
    if active.bank == 0 and active.address == 0xC000 then
      local level=s['apu.dmc.outputLevel']
      if level ~= 64 and level ~= 66 then fail('steady-level DAC corrupted') end
    end
    lastFetch=c
    if not triggered then
      local command=nil
      if case == 'loop' and runs == 12 and active.got == 32 then command=4
      elseif (case == 'irq-stress' or case == 'deadline-negative') and runs == 1000 and active.got == 32 then command=4
      elseif (case == 'stop-mid' or case == 'restart') and fetches == 32 then command=3
      elseif case == 'preempt-dmc' and fetches == 32 then command=5
      elseif case == 'preempt-sfx' and fetches == 32 then command=6 end
      if command then triggered=true; triggerFrame=frame; issue(command) end
    end
  end
end,emu.callbackType.read,0xC000,0xDFFF)

-- Mesen's APU is lazily synchronized: getState can jump several output steps
-- at an instruction even though actual DMA callbacks have exact CPU times.
-- Do NOT mistake debugger snapshot cadence for a hardware underrun. Derive the
-- independently expected shifter/DAC prefix from fetched bytes, buffer occupancy
-- and bit position, and compare the actual APU at every instruction checkpoint.
-- All fixture bytes are balanced (four 1/four 0), so completed bytes return to 64.
if case == 'bitstream' then
  emu.addMemoryCallback(function()
    if not ready then return end
    local s=state()
    local loaded=#bitBytes-(s['apu.dmc.bufferEmpty'] and 0 or 1)
    if loaded <= 0 then return end
    local pos,level,shift
    if s['apu.dmc.silenceFlag'] then
      if loaded ~= 356 or #bitBytes ~= 356 then fail('actual output underrun') end
      pos=loaded*8; level=64; shift=0
    else
      local bits=8-s['apu.dmc.bitsRemaining']
      local byte=bitBytes[loaded]
      if byte == nil then fail('output consumed unfetched byte'); return end
      pos=(loaded-1)*8+bits; level=64; shift=byte >> bits
      for b=0,bits-1 do level=level+(((byte >> b) & 1)==1 and 2 or -2) end
    end
    if s['apu.dmc.shiftRegister'] ~= shift then fail('actual output shifter mismatch') end
    if s['apu.dmc.outputLevel'] ~= level then fail('actual DAC output mismatch') end
    if s['apu.dmc.timer.period'] ~= period-1 then fail('actual DMC timer period mismatch') end
    if pos < bitCount then fail('actual output position regressed') end
    if pos ~= bitCount then
      trace:write('O ',cycle(),' ',pos,' ',level,' ',s['apu.dmc.timer.timer'],'\n')
      bitCount=pos
    end
  end,emu.callbackType.exec,0x8000,0xFFFF)
end

local function finish()
  if not ready then fail('ROM never ready') end
  if rd(0x306) ~= 0 then fail('R7/selector corrupted under NMI/IRQ') end
  if rd(0x303) < 5 then fail('NMI did not execute') end
  if rd(0x307) == 0 or rd(0x308) == 0 then fail('real MMC3 source modes not serviced') end
  for a=0x100,0x17F do if rd(a) ~= 0xA5 then fail('stack sentinel') end end
  for a=0x480,0x6FF do if rd(a) ~= 0xA5 then fail('BSS contract') end end
  for a=0x6000,0x7FFF do if rd(a) ~= 0xA5 then fail('WBSS contract') end end
  for a=0x719,0x727 do if rd(a) ~= 0xA5 then fail('Zapper contract') end end
  for _,a in ipairs({0x778,0x779,0xED,0xEE,0xEF}) do if rd(a) ~= 0xA5 then fail('audio/Zapper ZP contract') end end
  if rd(0xF0) ~= 0x47 or select ~= 0x47 or r7 ~= rd(0x305) then fail('mapper shadow/selector leaked') end
  if case == 'stop-mid' or case:match('preempt') then
    if rd(0xE9) ~= 0 or rd(0xE7) ~= 0 or rd(0xE8) ~= 0 or rd(0xEB) ~= 0 then fail('stop left queued state/ownership') end
    if (rd(0x4015) & 0x80) ~= 0 then fail('stop left pending DMC IRQ') end
    if aborts < 1 then fail('stop/preemption not exercised') end
    if case == 'preempt-dmc' and singleRuns ~= 1 then fail('ordinary DMC API not executed') end
  else
    local wanted=case == 'loop' and 12 or (case == 'irq-stress' or case == 'deadline-negative') and 1000 or case == 'max-run' and 1 or case == 'restart' and 5 or 4
    if runs ~= wanted then fail('descriptor/repeat/restart count') end
    if not terminal or rd(0xE9) ~= 2 then fail('terminal fetch/drain state missing') end
    if active and active.got ~= active.length then fail('final run incomplete') end
    if (rd(0x4015) & 0x90) ~= 0 then fail('terminal fetch/IRQ not completed') end
    if case == 'loop' and not triggered then fail('boundary stop not exercised') end
  end
  if case == 'bitstream' and bitCount ~= 356*8 then fail('buffered output tail truncated: bits='..bitCount) end
  if irqEntries ~= bufferedIrqs then fail('DMC IRQ did not retain final output buffer') end
  if case == 'irq-stress' and nmiCollisions == 0 then fail('no final fetch overlapped real NMI') end
  trace:write('SUMMARY irq_entries=',irqEntries,' buffered_irqs=',bufferedIrqs,' nmi_collisions=',nmiCollisions,' output_bits=',bitCount,'\n')
  trace:close()
  local f=assert(io.open(out .. '/' .. case .. '.json','w'))
  local quoted={}
  for _,s in ipairs(failures) do quoted[#quoted+1]='"'..s..'"' end
  f:write(string.format('{"case":"%s","pass":%s,"fetches":%d,"runs":%d,"boundaries":%d,"max_rearm_cycles":%d,"max_fetch_delta_error":%d,"mmc3_mode0":%d,"mmc3_mode1":%d,"nmi_collisions":%d,"buffered_irqs":%d,"output_bits":%d,"failures":[%s]}\n',case,#failures==0 and 'true' or 'false',fetches,runs,boundaries,maxLatency,maxDeltaError,rd(0x307),rd(0x308),nmiCollisions,bufferedIrqs,bitCount,table.concat(quoted,',')))
  f:close(); emu.stop(#failures==0 and 0 or 1)
end
local finishPending=false
-- Mapper pairs are intentionally interruptible. Check the persistent contract at
-- an instruction boundary AFTER the main-loop transaction, not halfway through
-- STA cur_bank / STA $8001 (or an IRQ's temporary CHR selector).
emu.addMemoryCallback(function()
  if finishPending then finish() end
end,emu.callbackType.exec,labels.main_loop)
emu.addEventCallback(function()
  frame=frame+1
  if ready and case == 'restart' and triggered and stage == 0 and frame > triggerFrame+2 and rd(0x300) == 0 then
    stage=1; issue(1)
  end
  if frame >= ((case == 'irq-stress' or case == 'deadline-negative') and 1400 or case == 'bitstream' and 20 or 130) then finishPending=true end
end,emu.eventType.endFrame)
