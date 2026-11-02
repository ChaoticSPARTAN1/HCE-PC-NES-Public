local out=os.getenv('SCENE_OUT')
local symbols={}
for k,v in os.getenv('SCENE_SYMS'):gmatch('([%w_]+)=(%d+)') do symbols[k]=tonumber(v) end
local function binary(name)
  local f=assert(io.open(name,'rb'));local data=f:read('*a');f:close();return data
end
local inputs=binary(out..'/scene-inputs.bin')
local expected=binary(out..'/scene-expected.bin')
local masks=binary(out..'/scene-masks.bin')
local rom=binary(os.getenv('SCENE_ROM'))
local count,failures,nmis,faces,beginCycles,totalCycles,maxCycles=0,0,0,0,0,0,0
local active=false
local trace=assert(io.open(out..'/scene-failures.txt','w'))
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
local function check(condition,reason)
  if not condition then failures=failures+1;if failures<70 then trace:write('case'..count..' '..reason..'\n');trace:flush() end end
end
emu.addEventCallback(function() nmis=nmis+1 end,emu.eventType.nmi)
emu.addMemoryCallback(function()
  count=count+1
  for i=0,1023 do wr(0x6000+i,165);wr(0x6400+i,85) end
  for i=0,279 do wr(0x6800+i,0) end
  for i=0,15 do wr(0x6918+i,165) end
  for i=0,127 do wr(0x6090+i,inputs:byte((count-1)*128+i+1)) end
  wr(0xD4,0x90);wr(0xD5,0x60)
  beginCycles=emu.getState()['cpu.cycleCount'];active=true
end,emu.callbackType.exec,symbols.base_scene_case)
emu.addMemoryCallback(function()
  if active then faces=faces+1;check(rd(0xD4)==0x90 and rd(0xD5)==0x60,'draw did not restore live walk pointer') end
end,emu.callbackType.exec,symbols.base_face_drawn)
emu.addMemoryCallback(function()
  if not active then return end
  check(rd(0xF6)==46,'kernel bank not restored')
  for _,offset in ipairs({0,1023,4095,6143,8191}) do check(rd(0xA000+offset)==rom:byte(17+46*8192+offset),'kernel bytes changed') end
end,emu.callbackType.exec,symbols.base_fixed_restored)
emu.addMemoryCallback(function(address)
  if active and ((address>=0x5FF0 and address<0x6000) or (address>=0x6918 and address<0x6928)) then check(false,'actual workspace/coverage guard write') end
end,emu.callbackType.write,0x5FF0,0x6927)
emu.addMemoryCallback(function()
  active=false
  local elapsed=emu.getState()['cpu.cycleCount']-beginCycles
  totalCycles=totalCycles+elapsed;maxCycles=math.max(maxCycles,elapsed)
  check(rd(0x6F02)%2==0,'walk failed')
  check(rd(0xD4)==0x90 and rd(0xD5)==0x60,'walk pointer changed')
  for i=0,1023 do check(rd(0x6400+i)==expected:byte((count-1)*1024+i+1),'stage byte '..i..' got'..rd(0x6400+i)..' expected'..expected:byte((count-1)*1024+i+1)) end
  for i=0,279 do check(rd(0x6800+i)==masks:byte((count-1)*280+i+1),'coverage byte '..i) end
  -- Below6000 is not readable WRAM: the write callback is the lower guard.
  for i=0,15 do check(rd(0x6918+i)==165,'coverage guard modified') end
  local persistent={0,1,2,3,4,5,6,7,8,9,10,11,12,13,15,38,39,42,43,50,51,52,53,56,57,58,59,60,61,62,63,127}
  for _,i in ipairs(persistent) do check(rd(0x6090+i)==inputs:byte((count-1)*128+i+1),'persistent walk byte '..i..' changed') end
  local f=assert(io.open(out..'/native-view-'..count..'.bin','wb'))
  for i=0,1023 do f:write(string.char(rd(0x6400+i))) end
  f:close()
end,emu.callbackType.exec,symbols.base_scene_value)
emu.addMemoryCallback(function()
  trace:close()
  local f=assert(io.open(out..'/scene-test.json','w'))
  f:write(string.format('{"cases":%d,"faces":%d,"failures":%d,"nmis":%d,"cycles_mean":%.2f,"cycles_max":%d}',count,faces,failures,nmis,totalCycles/math.max(1,count),maxCycles));f:close()
  emu.stop(failures==0 and 0 or 1)
end,emu.callbackType.exec,symbols.base_test_done)
