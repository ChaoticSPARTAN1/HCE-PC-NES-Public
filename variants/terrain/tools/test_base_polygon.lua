local out=os.getenv('POLY_OUT')
local symbols={}
for k,v in os.getenv('POLY_SYMS'):gmatch('([%w_]+)=(%d+)') do symbols[k]=tonumber(v) end
local file=assert(io.open(out..'/polygon-cases.bin','rb'));local cases=file:read('*a');file:close()
local trace=assert(io.open(out..'/polygon-failures.txt','w'))
local count,failures,nmis,beginCycles,totalCycles,maxCycles=0,0,0,0,0,0
local work=0x6300
local active=false
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
local function check(condition,reason)
  if not condition then failures=failures+1;if failures<50 then trace:write('case'..count..' '..reason..'\n');trace:flush() end end
end
emu.addEventCallback(function() nmis=nmis+1 end,emu.eventType.nmi)
emu.addMemoryCallback(function()
  count=count+1
  local offset=(count-1)*72
  local mode=cases:byte(offset+1)
  for i=-16,175 do wr(work+i,165) end
  for i=0,17 do wr(work+48+i,cases:byte(offset+6+i)) end
  wr(work+144,cases:byte(offset+3));wr(work+145,cases:byte(offset+4))
  wr(work+146,cases:byte(offset+5))
  wr(0xD4,work%256);wr(0xD5,work//256)
  wr(0x6F01,mode)
  beginCycles=emu.getState()['cpu.cycleCount'];active=true
end,emu.callbackType.exec,symbols.base_polygon_case)
emu.addMemoryCallback(function()
  active=false
  local elapsed=emu.getState()['cpu.cycleCount']-beginCycles
  totalCycles=totalCycles+elapsed;maxCycles=math.max(maxCycles,elapsed)
  local offset=(count-1)*72
  local reject=cases:byte(offset+2)==1
  check((rd(0x6F02)%2==1)==reject,'carry/rejection mismatch')
  if not reject then
    local size=cases:byte(offset+24)
    check(rd(work+147)==size,'polygon count '..rd(work+147)..' expected '..size)
    for i=0,size*6-1 do check(rd(work+48+i)==cases:byte(offset+25+i),'vertex byte '..i..' got'..rd(work+48+i)..' expected'..cases:byte(offset+25+i)) end
  end
  for i=-16,-1 do check(rd(work+i)==165,'lower guard changed') end
  for i=160,175 do check(rd(work+i)==165,'upper guard changed') end
  check(rd(work+144)==cases:byte(offset+3) and rd(work+145)==cases:byte(offset+4),'focal changed')
  check(rd(work+146)==cases:byte(offset+5),'half-height changed')
  check(rd(0xD4)==work%256 and rd(0xD5)==work//256,'workspace pointer changed')
end,emu.callbackType.exec,symbols.base_polygon_value)
emu.addMemoryCallback(function(address)
  if active and address>=work-16 and address<work+176 and (address<work or address>=work+160) then check(false,'actual guard write') end
end,emu.callbackType.write,work-16,work+175)
emu.addMemoryCallback(function()
  trace:close()
  local f=assert(io.open(out..'/polygon-test.json','w'))
  f:write(string.format('{"cases":%d,"failures":%d,"nmis":%d,"cycles_mean":%.2f,"cycles_max":%d}',count,failures,nmis,totalCycles/math.max(1,count),maxCycles));f:close()
  emu.stop(failures==0 and 0 or 1)
end,emu.callbackType.exec,symbols.base_test_done)
