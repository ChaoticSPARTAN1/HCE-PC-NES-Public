local out=os.getenv('LOD_OUT')
local symbols={}
for k,v in os.getenv('LOD_SYMS'):gmatch('([%w_]+)=(%d+)') do symbols[k]=tonumber(v) end
local f=assert(io.open(out..'/lod-cases.bin','rb'));local cases=f:read('*a');f:close()
local f=assert(io.open(os.getenv('LOD_ROM'),'rb'));local rom=f:read('*a');f:close()
local trace=assert(io.open(out..'/lod-failures.txt','w'))
local count,failures,nmis,totalCycles,maxCycles,beginCycles=0,0,0,0,0,0
local cache,stage,work=0,0,0
local active=false
local mode=0
local restored,selected,r6=0,0,48
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
local function check(condition,reason)
  if not condition then failures=failures+1;if failures<60 then trace:write('case'..count..' '..reason..'\n');trace:flush() end end
end
emu.addEventCallback(function() nmis=nmis+1 end,emu.eventType.nmi)
emu.addMemoryCallback(function()
  count=count+1
  local offset=(count-1)*2922
  mode=cases:byte(offset+6)
  cache=cases:byte(offset+1)+cases:byte(offset+2)*256
  stage=cases:byte(offset+3)+cases:byte(offset+4)*256
  work=cache+512
  for i=0,1023 do wr(cache+i,165);wr(stage+i,cases:byte(offset+599+i)) end
  for i=0,335 do wr(cache+i,mode%4>=2 and 165 or cases:byte(offset+7+i)) end
  for i=0,255 do wr(work+i,cases:byte(offset+343+i)) end
  if rd(work+63)==1 then for i=0,167 do wr(cache+336+i,0) end end
  wr(0x6F01,cases:byte(offset+6))
  wr(symbols.v_stage_hi,stage//256);wr(symbols.mode,rd(work+1)==20 and 1 or 2)
  wr(0xD4,work%256);wr(0xD5,work//256)
  beginCycles=emu.getState()['cpu.cycleCount'];active=true
end,emu.callbackType.exec,symbols.base_lod_case)
emu.addMemoryCallback(function(_,value) selected=value end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,value)
  if selected%8==6 then r6=value;check(not active or (r6>=48 and r6<=61),'frame load borrowed audio bank') end
end,emu.callbackType.write,0x8001)
emu.addMemoryCallback(function()
  if not active then return end
  restored=restored+1
  check(rd(0xF6)==46,'kernel not restored after frame record')
  for _,offset in ipairs({0,1023,4095,8191}) do check(rd(0xA000+offset)==rom:byte(17+46*8192+offset),'kernel byte mismatch') end
  for _,offset in ipairs({0,1023,8191}) do check(rd(0xC000+offset)==rom:byte(17+r6*8192+offset),'audio window mismatch') end
end,emu.callbackType.exec,symbols.base_fixed_restored)
emu.addMemoryCallback(function(address)
  local loadingAllowed=mode%4>=2 and rd(work+58)<128 and rd(work)==stage//256
      and rd(work+16)==0 and rd(work+17)==cache//256
  local maskAllowed=rd(work+63)==1 and address>=cache+336 and address<cache+504
  if active and not ((address>=stage and address<stage+1024) or (address>=work and address<work+256)
      or maskAllowed or (loadingAllowed and address>=cache and address<cache+336)) then check(false,'write outside stage/work/cache at '..address) end
end,emu.callbackType.write,0x5FF0,0x680F)
emu.addMemoryCallback(function()
  active=false
  local elapsed=emu.getState()['cpu.cycleCount']-beginCycles
  totalCycles=totalCycles+elapsed;maxCycles=math.max(maxCycles,elapsed)
  local offset=(count-1)*2922
  check(rd(0x6F02)%2==cases:byte(offset+5),'rejection mismatch')
  for i=0,1023 do check(rd(stage+i)==cases:byte(offset+1623+i),'stage byte '..i) end
  for i=0,335 do check(rd(cache+i)==cases:byte(offset+7+i),'cached input changed '..i) end
  for i=0,167 do check(rd(cache+336+i)==cases:byte(offset+2755+i),'quadrant mask byte '..i) end
  for i=504,511 do check(rd(cache+i)==165,'lower workspace guard changed') end
  for i=768,1023 do check(rd(cache+i)==165,'upper workspace guard changed') end
  for i=0,255 do
    local scratch_start=(mode%2==1 or mode>=8) and 18 or 40
    local world_output=mode%8>=4 and ((i>=4 and i<=7) or (i>=52 and i<=58) or (i>=224 and i<=247))
    if not world_output and not (i>=scratch_start and i<=51) and not (i==59 and mode%4>=2) and not (i>=64 and i<=159) and not (i>=176 and i<=223) then check(rd(work+i)==cases:byte(offset+343+i),'protected input changed '..i) end
  end
  for i=0,95 do check(rd(work+64+i)==cases:byte(offset+2647+i),'perspective lookup byte '..i..' got'..rd(work+64+i)..' expected'..cases:byte(offset+2647+i)) end
  if mode%8>=4 and cases:byte(offset+2754)==0 then
    for i=0,3 do check(rd(work+4+i)==cases:byte(offset+2743+i),'world depth/lateral byte '..i) end
    for i=0,6 do check(rd(work+52+i)==cases:byte(offset+2747+i),'world base/view/tier byte '..i) end
  end
  check(rd(0xD4)==work%256 and rd(0xD5)==work//256,'workspace pointer changed')
end,emu.callbackType.exec,symbols.base_lod_value)
emu.addMemoryCallback(function()
  trace:close()
  local f=assert(io.open(out..'/lod-test.json','w'))
  f:write(string.format('{"cases":%d,"failures":%d,"nmis":%d,"restored_records":%d,"cycles_mean":%.2f,"cycles_max":%d}',count,failures,nmis,restored,totalCycles/math.max(1,count),maxCycles));f:close()
  emu.stop(failures==0 and 0 or 1)
end,emu.callbackType.exec,symbols.base_test_done)
