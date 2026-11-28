-- Actual linked game, whole source DMC fetch and output validation.
local out=assert(os.getenv('MENU_PLAYBACK_OUT'))
local e=dofile(out..'/expected.lua')
local labels=e.labels
local failures,seen={},{}
local function fail(s) if not seen[s] then seen[s]=true;failures[#failures+1]=s end end
local function rd(a) return emu.read(a,emu.memType.nesMemory) end
local function state() return emu.getState() end
local function cycle() return state()['cpu.cycleCount'] end
local select,r6,r7=0,-1,-1
local reg10,reg12,reg13=0,0,0
local active,index,position,lastFetch=nil,0,1,nil
local fetches,boundaries,loops,starts,stops,sfx,frames=0,0,0,0,0,0,0
local maxRearm,maxError,outputChecks=0,0,0
local dacErrors,dacDeltaMin,dacDeltaMax=0,1000,-1000
local fetchedPositions={}
local begun=false
local currentPc,lastIoPc,lastIoAddress=0,0,0
local streamState=0
local instructionCycle=0
local pendingFetch=nil
local lastFetchBounds=nil
local timingChecks,bufferChecks,maxBracket=0,0,0
emu.addMemoryCallback(function(a,v) streamState=v end,emu.callbackType.write,0xE9)
emu.addMemoryCallback(function(a,v)
  if streamState==1 then lastIoPc=currentPc;lastIoAddress=a end
end,emu.callbackType.read,0x4000,0x401F)
local function finish()
  -- This gate covers the whole source loop only; transitions have a separate
  -- real-controller game-flow gate. Neither result alone approves a release.
  if timingChecks<#e.payload-3 or maxRearm<=0 then fail('insufficient measured DMA timing coverage') end
  if maxError>4 or maxRearm>=3424 then fail('source transport timing bounds') end
  if outputChecks<1000 or bufferChecks<1000 then fail('insufficient APU output coverage') end
  if starts<1 or fetches<#e.payload+100 then fail('whole intro/loop boundary not executed') end
  if loops<1 then fail('whole selected loop not completed') end
  if sfx<3 then fail('navigation feedback not exercised') end
  local f=assert(io.open(out..'/result.json','w'))
  f:write('{"scope":"whole_source_loop_only","pass":',#failures==0 and 'true' or 'false',',"fetches":',fetches,',"boundaries":',boundaries,',"loop_boundaries":',loops,',"starts":',starts,',"stops":',stops,',"sfx":',sfx,',"output_checks":',outputChecks,',"max_rearm_cycles":',maxRearm,',"max_fetch_error_cycles":',maxError,',"failures":[')
  for i,s in ipairs(failures) do if i>1 then f:write(',') end;f:write(string.format('%q',s)) end
  f:write('],"dac_errors":',dacErrors,',"dac_delta_min":',dacDeltaMin,',"dac_delta_max":',dacDeltaMax,',"timing_checks":',timingChecks,',"buffer_checks":',bufferChecks,',"max_timestamp_bracket_cycles":',maxBracket,'}');f:close()
  emu.stop(#failures==0 and 0 or 1)
end
emu.addMemoryCallback(function(a,v)
  if a==0x8000 then select=v
  elseif (select&7)==6 then
    if rd(0xE9)==1 and active and active.got<active.length then fail('R6 switched before stream final fetch') end
    r6=v
  elseif (select&7)==7 then r7=v end
end,emu.callbackType.write,0x8000,0x8001)
emu.addMemoryCallback(function(a,v)
  if a==0x4010 then
    if rd(0xE9)==1 and v~=0x80 then fail('stream rate/IRQ/loop corruption') end
    reg10=v
  elseif a==0x4011 then
    if rd(0xE9)==1 then fail('DAC reset during active stream') end
  elseif a==0x4012 then reg12=v
  elseif a==0x4013 then reg13=v
  elseif a==0x4015 then
    if (v&16)==0 then
      if begun and active then stops=stops+1 end
      active=nil;lastFetch=nil
    elseif rd(0xE9)==1 then
      if active then
        if active.got~=active.length then fail('stream rearm truncation') end
        boundaries=boundaries+1
        if not lastFetchBounds then fail('unmeasured final fetch/rearm')
        else
          local latency=cycle()-lastFetchBounds.lo
          maxRearm=math.max(maxRearm,latency)
          if latency>=3424 then fail('rearm missed byte-buffer deadline') end
        end
      else
        starts=starts+1;index=0;position=1;fetchedPositions={};begun=true
      end
      index=index+1
      if index>#e.runs then index=e.loopRun;position=e.loopByte;loops=loops+1 end
      local run=e.runs[index]
      if r6~=run.bank or reg12~=(run.address-0xC000)//64 or reg13~=(run.length-1)//16 or reg10~=0x80 then fail('real game descriptor/bank/rate mismatch') end
      active={address=run.address,length=run.length,got=0,bank=run.bank}
    end
  end
end,emu.callbackType.write,0x4010,0x4015)
emu.addMemoryCallback(function(a,v)
  -- DMA callback must not synchronize the APU, read emulated memory, or
  -- override the bus value. Timestamp brackets are closed at instruction exec.
  if streamState~=1 then return end
  if not active then fail('stream fetch without programmed run');return end
  if a~=active.address+active.got or r6~=active.bank or v~=e.payload[position] then fail('actual source byte/address/physical-bank mismatch') end
  active.got=active.got+1;fetches=fetches+1
  fetchedPositions[#fetchedPositions+1]=position
  position=position+1
  pendingFetch={lo=instructionCycle,number=#fetchedPositions}
end,emu.callbackType.read,0xC000,0xDFFF)
local function checkOutput(s)
  if not active or streamState~=1 or #fetchedPositions<3 then return end
  s=s or state()
  if not s['apu.dmc.bufferEmpty'] then
    bufferChecks=bufferChecks+1
    if s['apu.dmc.readBuffer']~=e.payload[fetchedPositions[#fetchedPositions]] then
      if not seen['actual source read buffer mismatch'] then
        local f=assert(io.open(out..'/buffer-diagnostic.json','w'))
        f:write('{"fetches":',#fetchedPositions,',"pc":',s['cpu.pc'],',"io_pc":',lastIoPc,',"io_address":',lastIoAddress,',"xor":',s['apu.dmc.readBuffer']~e.payload[fetchedPositions[#fetchedPositions]],'}');f:close()
      end
      fail('actual source read buffer mismatch')
    end
  end
  local loaded=#fetchedPositions-(s['apu.dmc.bufferEmpty'] and 0 or 1)
  if loaded<1 then return end
  if s['apu.dmc.silenceFlag'] then fail('actual source output underrun');return end
  local pos=fetchedPositions[loaded]
  local bits=8-s['apu.dmc.bitsRemaining']
  local byte=e.payload[pos]
  local level=e.prefix[pos]
  for bit=0,bits-1 do level=(byte&(1<<bit))~=0 and math.min(126,level+2) or math.max(0,level-2) end
  if s['apu.dmc.shiftRegister']~=(byte>>bits) then
    if not seen['actual source shifter mismatch'] then
      local f=assert(io.open(out..'/shift-diagnostic.json','w'))
      f:write('{"source_position":',pos,',"fetched":',#fetchedPositions,',"bits":',bits,',"matching_source_offsets":[')
      local comma=false
      for offset=-4,4 do
        local b=e.payload[pos+offset]
        if b and (b>>bits)==s['apu.dmc.shiftRegister'] then if comma then f:write(',') end;f:write(offset);comma=true end
      end
      f:write('],"matching_dmc_fields":{')
      local comma2=false
      for k,v in pairs(s) do
        if k:match('^apu%.dmc') and (k:lower():match('buffer') or k:lower():match('shift')) then
          if comma2 then f:write(',') end
          f:write(string.format('%q',k),':',type(v)=='number' and (v==byte and 'true' or 'false') or 'null');comma2=true
        end
      end
      local reversed=0
      for bit=0,7 do reversed=reversed|(((byte>>bit)&1)<<(7-bit)) end
      f:write('},"bit_reversed":',s['apu.dmc.shiftRegister']==reversed and 'true' or 'false',',"register_xor_expected":',s['apu.dmc.shiftRegister']~(byte>>bits),',"register_zero":',s['apu.dmc.shiftRegister']==0 and 'true' or 'false','}');f:close()
    end
    fail('actual source shifter mismatch')
  end
  if s['apu.dmc.outputLevel']~=level then
    dacErrors=dacErrors+1
    dacDeltaMin=math.min(dacDeltaMin,s['apu.dmc.outputLevel']-level)
    dacDeltaMax=math.max(dacDeltaMax,s['apu.dmc.outputLevel']-level)
    if not seen['actual source DAC mismatch'] then
      local f=assert(io.open(out..'/dac-diagnostic.json','w'))
      f:write('{"fetched":',#fetchedPositions,',"loaded":',loaded,',"source_position":',pos,',"bits":',bits,',"actual":',s['apu.dmc.outputLevel'],',"expected":',level,'}');f:close()
    end
    fail('actual source DAC mismatch')
  end
  if s['apu.dmc.timer.period']~=427 then fail('actual source timer period mismatch') end
  outputChecks=outputChecks+1
end
local instructions=0
local oamUntil=0
emu.addMemoryCallback(function() oamUntil=cycle()+540 end,emu.callbackType.write,0x4014)
emu.addMemoryCallback(function(a)
  currentPc=a
  if streamState~=1 then return end
  instructions=instructions+1
  if not pendingFetch and instructions%64~=0 then return end
  local s=state()
  local now=s['cpu.cycleCount']
  if pendingFetch then
    -- Timestamp at the first post-DMA instruction, never from inside DMA.
    -- Bound the preceding instruction/interrupt + DMA; OAM can delay resume.
    local width=now<=oamUntil and 532 or 20
    maxBracket=math.max(maxBracket,width)
    local b={lo=now-width,hi=now}
    if lastFetchBounds and pendingFetch.number>2 then
      local low=b.lo-lastFetchBounds.hi
      local high=b.hi-lastFetchBounds.lo
      local error=math.max(0,low-3424,3424-high)
      maxError=math.max(maxError,error)
      timingChecks=timingChecks+1
      if error>4 then fail('DMC fetch discontinuity/rate timing') end
    end
    lastFetchBounds=b;pendingFetch=nil
  end
  instructionCycle=now
  checkOutput(s)
end,emu.callbackType.exec,0x8000,0xFFFF)
emu.addMemoryCallback(function() sfx=sfx+1 end,emu.callbackType.exec,assert(labels.sfx_play))
emu.addEventCallback(function()
  local input={}
  -- Real controller edges, not injected API requests. Keep the song running
  -- across title/menu confirm, navigation and back for the whole branch.
  if frames==300 then input.start=true
  elseif frames==420 or frames==540 then input.down=true
  elseif frames==480 or frames==600 then input.up=true
  elseif frames==660 then input.a=true
  elseif frames==780 then input.b=true end
  emu.setInput(input,0,0)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
  frames=frames+1
  if loops>=1 and fetches>=#e.payload+200 then finish() end
  if frames>10000 then fail('actual game playback timeout');finish() end
end,emu.eventType.endFrame)
