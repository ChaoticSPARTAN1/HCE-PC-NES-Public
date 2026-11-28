local out = os.getenv('BASE_OUT')
local syms = {}
for k,v in string.gmatch(os.getenv('BASE_SYMS'), '([%w_]+)=(%d+)') do syms[k]=tonumber(v) end
local function binary(path)
  local f=assert(io.open(path,'rb'));local value=f:read('*a');f:close();return value
end
local geometry=binary(out .. '/base_geometry.bin')
local rom=binary(os.getenv('BASE_ROM'))
local points=binary(out .. '/source-projections.bin')
local world=binary(out .. '/world-projections.bin')
local edges=binary(out .. '/clip-edges.bin')
local arithmetic=binary(out .. '/arithmetic.bin')
local triangles=binary(out .. '/triangles.bin')
local triangleExpected=binary(out .. '/triangles-expected.bin')
local triangleMasks=binary(out .. '/triangles-masks.bin')
local sourceTriangles=binary(out .. '/source-triangles.bin')
local sourceExpected=binary(out .. '/source-triangles-expected.bin')
local walkCases=binary(out .. '/walk-cases.bin')
local walkExpected=binary(out .. '/walk-expected.bin')
local copyCases=binary(out .. '/copy-cases.bin')
local wideCases=binary(out .. '/wide-projections.bin')
local preparedFaces=binary(out .. '/prepared-faces.bin')
local integratedWalks=binary(out .. '/integrated-walks.bin')
local integratedExpected=binary(out .. '/integrated-expected.bin')
local expected={}
for line in io.lines(out .. '/expected.txt') do
  local q,r,c=line:match('(%d+) ([%-%d]+) ([%-%d]+)')
  table.insert(expected,{tonumber(q),tonumber(r),tonumber(c)})
end
local trace=assert(io.open(out .. '/runtime-failures.txt','w'))
local count,maths,invalid,failures,nmis,dmcFrames=0,0,0,0,0,0
local active=false
local projected,pointCycles,pointTotal,pointMax=0,0,0,0
local worldCount,worldCycles,worldTotal,worldMax=0,0,0,0
local edgeCount=0
local triangleCount,triangleCycles,triangleTotal,triangleMax=0,0,0,0
local triangleWork,triangleStage=0,0
local triangleActive=false
local sourceCount,sourceFrames,sourceCycles,sourceTotal,sourceMax=0,0,0,0,0
local sourceFlags=0
local walkCount,walkFaces,walkCaseFaces,walkCycles,walkTotal,walkMax=0,0,0,0,0,0
local copyCount=0
local wideCount,prepareCount,prepareMisses,prepareCycles,prepareTotal,prepareMax=0,0,0,0,0,0
local prepareHeader=nil
local prepareActive=false
local integratedActive=false
local integratedCount,integratedFaces,integratedCaseFaces,integratedMisses,integratedCycles,integratedTotal,integratedMax=0,0,0,0,0,0,0
local cycles=0
local selected,r6=0,48
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function check(ok,why)
  if not ok then failures=failures+1;trace:write(why .. '\n');trace:flush() end
end
-- Below6000 is expansion/open bus, not writable RAM. Observe actual CPU writes
-- to both guards as well as checking readable guard bytes after each triangle.
emu.addMemoryCallback(function(address)
  if triangleActive and ((address>=triangleStage-16 and address<triangleStage)
      or (address>=triangleStage+1024 and address<triangleStage+1040)) then
    check(false,'triangle wrote outside destination stage at '..address)
  end
  if prepareActive and ((address>=0x5FF0 and address<0x6000) or (address>=0x6400 and address<0x6410)) then
    check(false,'face preparation wrote outside scratch buffer')
  end
end,emu.callbackType.write,0x5FF0,0x680F)
local function audioWindow()
  for _,offset in ipairs({0,1023,2047,3071,4095,5119,6143,7167,8191}) do
    check(rd(0xC000+offset)==rom:byte(17+r6*8192+offset),'audio window changed during geometry read')
  end
end
emu.addMemoryCallback(function(_,value) selected=value end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,value)
  if selected%8==6 then
    r6=value
    check(not active or (r6>=48 and r6<=61),'geometry borrowed an audio bank')
  end
end,emu.callbackType.write,0x8001)
emu.addMemoryCallback(function()
  active=true;cycles=emu.getState()['cpu.cycleCount']
end,emu.callbackType.exec,syms.base_test)
emu.addMemoryCallback(function()
  count=count+1
  check(emu.getState()['cpu.a']==geometry:byte(count),'geometry byte mismatch at ' .. (count-1))
  if count%256==0 then audioWindow() end
end,emu.callbackType.exec,syms.base_stream_value)
for _,name in ipairs({'base_invalid_value','base_invalid_window'}) do
  emu.addMemoryCallback(function()
    invalid=invalid+1
    check(rd(0x6F03)==255 and rd(0x6F02)%2==1,'invalid pointer was not rejected')
    check(rd(0xF6)==46,'invalid pointer changed the kernel bank')
  end,emu.callbackType.exec,syms[name])
end
emu.addMemoryCallback(function()
  check(rd(0xF6)==46,'fixed reader did not restore the kernel bank')
  for _,offset in ipairs({0,511,1023,4095,8191}) do
    check(rd(0xA000+offset)==rom:byte(17+46*8192+offset),'fixed reader restored incorrect kernel bytes')
  end
end,emu.callbackType.exec,syms.base_fixed_restored)
emu.addMemoryCallback(function()
  local offset=maths*9
  emu.write(0x6F01,arithmetic:byte(offset+1),emu.memType.nesDebug)
  for i=1,8 do emu.write(0xC2+i,arithmetic:byte(offset+1+i),emu.memType.nesDebug) end
end,emu.callbackType.exec,syms.base_math_case)
emu.addMemoryCallback(function()
  maths=maths+1
  local e=expected[maths]
  local value=rd(0xC7)+rd(0xC8)*256+rd(0xC9)*65536+rd(0xCA)*16777216
  check(e and value==e[1],'wrong math result case ' .. maths .. ': ' .. value)
  if e and e[2]>=0 then check(rd(0xC3)+rd(0xC4)*256==e[2],'wrong remainder case ' .. maths) end
  if e and e[3]>=0 then check(rd(0x6F02)%2==e[3],'wrong carry case ' .. maths) end
end,emu.callbackType.exec,syms.base_math_value)
emu.addEventCallback(function() if active then nmis=nmis+1 end end,emu.eventType.nmi)
emu.addEventCallback(function() if active and (rd(0x4015)&16)~=0 then dmcFrames=dmcFrames+1 end end,emu.eventType.endFrame)
emu.addMemoryCallback(function()
  projected=projected+1
  local offset=(projected-1)*13
  for i=1,8 do emu.write(0xD7+i,points:byte(offset+i),emu.memType.nesDebug) end
  for i=0,3 do emu.write(0xD0+i,0,emu.memType.nesDebug) end
  pointCycles=emu.getState()['cpu.cycleCount']
end,emu.callbackType.exec,syms.base_project_case)
emu.addMemoryCallback(function()
  local elapsed=emu.getState()['cpu.cycleCount']-pointCycles
  pointTotal=pointTotal+elapsed;pointMax=math.max(pointMax,elapsed)
  local offset=(projected-1)*13
  for i=1,4 do check(rd(0xCF+i)==points:byte(offset+8+i),'source projection mismatch at point ' .. projected) end
  check(rd(0x6F02)%2==points:byte(offset+13),'wrong source near-clip flag')
end,emu.callbackType.exec,syms.base_project_value)
emu.addMemoryCallback(function()
  worldCount=worldCount+1
  local offset=(worldCount-1)*28
  for i=1,16 do emu.write(0x60FF+i,world:byte(offset+i),emu.memType.nesDebug) end
  for i=0,3 do emu.write(0xD0+i,0,emu.memType.nesDebug) end
  emu.write(0xDE,128,emu.memType.nesDebug);emu.write(0xDF,2,emu.memType.nesDebug)
  worldCycles=emu.getState()['cpu.cycleCount']
end,emu.callbackType.exec,syms.base_world_case)
emu.addMemoryCallback(function()
  local elapsed=emu.getState()['cpu.cycleCount']-worldCycles
  worldTotal=worldTotal+elapsed;worldMax=math.max(worldMax,elapsed)
  local offset=(worldCount-1)*28
  local invalid=world:byte(offset+23)
  check(rd(0x6F02)%2==invalid,'wrong world overflow flag at point '..worldCount)
  if invalid==0 then
    for i=1,6 do check(rd(0xD7+i)==world:byte(offset+16+i),'world transform mismatch at point '..worldCount..' byte '..i) end
    for i=1,4 do check(rd(0xCF+i)==world:byte(offset+23+i),'world projection mismatch at point '..worldCount) end
    check(rd(0x6F06)%2==world:byte(offset+28),'wrong world near-clip flag at point '..worldCount)
  else
    check(rd(0x6F06)==255,'overflow point was projected')
  end
end,emu.callbackType.exec,syms.base_world_value)
emu.addMemoryCallback(function()
  edgeCount=edgeCount+1
  local offset=(edgeCount-1)*19
  for i=1,12 do emu.write(0x60FF+i,edges:byte(offset+i),emu.memType.nesDebug) end
end,emu.callbackType.exec,syms.base_clip_case)
emu.addMemoryCallback(function()
  local offset=(edgeCount-1)*19
  check(rd(0x6F02)%2==edges:byte(offset+19),'wrong edge clip flag at case '..edgeCount)
  for i=1,6 do check(rd(0x60FF+i)==edges:byte(offset+12+i),'edge intersection mismatch at case '..edgeCount..' byte '..i) end
  for i=7,12 do check(rd(0x60FF+i)==edges:byte(offset+i),'edge B changed at case '..edgeCount) end
end,emu.callbackType.exec,syms.base_clip_value)
emu.addMemoryCallback(function()
  triangleCount=triangleCount+1
  local offset=(triangleCount-1)*17
  triangleStage=triangles:byte(offset+13)*256
  triangleWork=triangleStage==0x6400 and 0x6100 or 0x6500
  for i=0,1023 do emu.write(triangleStage+i,(i*37+triangleCount*17)%256,emu.memType.nesDebug) end
  for i=0,159 do emu.write(triangleWork+i,165,emu.memType.nesDebug) end
  for i=1,16 do emu.write(triangleWork+i-1,triangles:byte(offset+i),emu.memType.nesDebug) end
  emu.write(triangleWork+44,0,emu.memType.nesDebug)
  emu.write(triangleWork+45,0x69,emu.memType.nesDebug)
  emu.write(triangleWork+46,triangles:byte(offset+17),emu.memType.nesDebug)
  for i=0,279 do emu.write(0x6900+i,(i*29+triangleCount*7)%256,emu.memType.nesDebug) end
  for i=1,16 do
    emu.write(0x6900-i,165,emu.memType.nesDebug)
    emu.write(0x6A17+i,165,emu.memType.nesDebug)
  end
  for i=1,16 do
    emu.write(triangleStage-i,165,emu.memType.nesDebug)
    emu.write(triangleStage+1023+i,165,emu.memType.nesDebug)
  end
  emu.write(0xD4,triangleWork%256,emu.memType.nesDebug)
  emu.write(0xD5,triangleWork//256,emu.memType.nesDebug)
  triangleCycles=emu.getState()['cpu.cycleCount']
  triangleActive=true
end,emu.callbackType.exec,syms.base_triangle_case)
emu.addMemoryCallback(function()
  triangleActive=false
  local elapsed=emu.getState()['cpu.cycleCount']-triangleCycles
  triangleTotal=triangleTotal+elapsed;triangleMax=math.max(triangleMax,elapsed)
  local offset=(triangleCount-1)*1024
  for i=0,1023 do check(rd(triangleStage+i)==triangleExpected:byte(offset+i+1),'triangle coverage mismatch at case '..triangleCount..' byte '..i) end
  for i=51,63 do check(rd(triangleWork+i)==165,'triangle workspace gap changed') end
  for i=0,279 do check(rd(0x6900+i)==triangleMasks:byte((triangleCount-1)*280+i+1),'triangle coverage mask mismatch at case '..triangleCount..' byte '..i) end
  for i=1,16 do
    check(rd(0x6900-i)==165,'coverage lower guard changed')
    check(rd(0x6A17+i)==165,'coverage upper guard changed')
  end
  for i=144,159 do check(rd(triangleWork+i)==165,'triangle workspace guard changed') end
  for i=1,16 do
    if triangleStage-i>=0x6000 then check(rd(triangleStage-i)==165,'triangle lower stage guard changed') end
    check(rd(triangleStage+1023+i)==165,'triangle upper stage guard changed')
  end
end,emu.callbackType.exec,syms.base_triangle_value)
emu.addMemoryCallback(function()
  sourceCount=sourceCount+1
  local offset=(sourceCount-1)*17
  sourceFlags=sourceTriangles:byte(offset+1)
  if sourceFlags&1~=0 then
    for i=0,1023 do emu.write(0x6400+i,85,emu.memType.nesDebug) end
    for i=0,279 do emu.write(0x6900+i,0,emu.memType.nesDebug) end
    sourceCycles=emu.getState()['cpu.cycleCount']
  end
  for i=1,16 do emu.write(0x6100+i-1,sourceTriangles:byte(offset+1+i),emu.memType.nesDebug) end
  emu.write(0x612C,0,emu.memType.nesDebug)
  emu.write(0x612D,0x69,emu.memType.nesDebug)
  emu.write(0x612E,1,emu.memType.nesDebug)
  emu.write(0xD4,0,emu.memType.nesDebug);emu.write(0xD5,0x61,emu.memType.nesDebug)
  triangleStage=0x6400;triangleActive=true
end,emu.callbackType.exec,syms.base_source_case)
emu.addMemoryCallback(function()
  triangleActive=false
  if sourceFlags&2~=0 then
    sourceFrames=sourceFrames+1
    local elapsed=emu.getState()['cpu.cycleCount']-sourceCycles
    sourceTotal=sourceTotal+elapsed;sourceMax=math.max(sourceMax,elapsed)
    local offset=(sourceFrames-1)*1024
    local data={}
    for i=0,1023 do
      local value=rd(0x6400+i)
      check(value==sourceExpected:byte(offset+i+1),'source view mismatch at frame '..sourceFrames..' byte '..i)
      data[#data+1]=string.char(value)
    end
    local f=assert(io.open(out..'/source-view-'..sourceFrames..'.bin','wb'))
    f:write(table.concat(data));f:close()
  end
end,emu.callbackType.exec,syms.base_source_value)
emu.addMemoryCallback(function()
  walkCount=walkCount+1;walkCaseFaces=0
  local offset=(walkCount-1)*59
  for i=0,143 do emu.write(0x6100+i,165,emu.memType.nesDebug) end
  for i=1,56 do emu.write(0x60FF+i,walkCases:byte(offset+i),emu.memType.nesDebug) end
  emu.write(0xD4,0,emu.memType.nesDebug);emu.write(0xD5,0x61,emu.memType.nesDebug)
  walkCycles=emu.getState()['cpu.cycleCount']
end,emu.callbackType.exec,syms.base_walk_case)
emu.addMemoryCallback(function()
  if integratedActive then return end
  walkFaces=walkFaces+1;walkCaseFaces=walkCaseFaces+1
  local offset=(walkFaces-1)*2
  local expected=walkExpected:byte(offset+1)+walkExpected:byte(offset+2)*256
  check(rd(0x612E)+rd(0x612F)*256==expected,'walk order mismatch at face '..walkFaces..' case '..walkCount)
end,emu.callbackType.exec,syms.base_walk_emit)
emu.addMemoryCallback(function()
  local elapsed=emu.getState()['cpu.cycleCount']-walkCycles
  walkTotal=walkTotal+elapsed;walkMax=math.max(walkMax,elapsed)
  local offset=(walkCount-1)*59
  local expected=walkCases:byte(offset+57)+walkCases:byte(offset+58)*256
  check(walkCaseFaces==expected,'walk emitted wrong face count at case '..walkCount)
  check(rd(0x6F02)%2==walkCases:byte(offset+59),'wrong walk carry at case '..walkCount)
  for i=127,143 do check(rd(0x6100+i)==165,'walk stack guard changed') end
end,emu.callbackType.exec,syms.base_walk_value)
emu.addMemoryCallback(function()
  copyCount=copyCount+1
  local offset=(copyCount-1)*21
  for i=1,3 do emu.write(0xBF+i,copyCases:byte(offset+i),emu.memType.nesDebug) end
  emu.write(0x6F01,copyCases:byte(offset+4),emu.memType.nesDebug)
  emu.write(0xD0,0,emu.memType.nesDebug);emu.write(0xD1,0x61,emu.memType.nesDebug)
  for i=-8,23 do emu.write(0x6100+i,165,emu.memType.nesDebug) end
end,emu.callbackType.exec,syms.base_copy_case)
emu.addMemoryCallback(function()
  local offset=(copyCount-1)*21
  check(rd(0x6F02)%2==copyCases:byte(offset+5),'wrong copy carry at case '..copyCount)
  for i=0,15 do check(rd(0x6100+i)==copyCases:byte(offset+6+i),'copy record mismatch at case '..copyCount) end
  for i=1,8 do
    check(rd(0x6100-i)==165,'copy lower guard changed')
    check(rd(0x610F+i)==165,'copy upper guard changed')
  end
  for i=1,3 do check(rd(0xBF+i)==copyCases:byte(offset+i),'copy changed source pointer') end
  check(rd(0xD0)==0 and rd(0xD1)==0x61,'copy changed destination pointer')
end,emu.callbackType.exec,syms.base_copy_value)
emu.addMemoryCallback(function()
  wideCount=wideCount+1
  local offset=(wideCount-1)*15
  for i=1,8 do emu.write(0xD7+i,wideCases:byte(offset+i),emu.memType.nesDebug) end
  emu.write(0xD4,0,emu.memType.nesDebug);emu.write(0xD5,0x61,emu.memType.nesDebug)
  for i=24,29 do emu.write(0x6100+i,165,emu.memType.nesDebug) end
end,emu.callbackType.exec,syms.base_wide_case)
emu.addMemoryCallback(function()
  local offset=(wideCount-1)*15
  check(rd(0x6F02)%2==wideCases:byte(offset+15),'wrong wide projection carry at case '..wideCount)
  for i=1,6 do check(rd(0x6117+i)==wideCases:byte(offset+8+i),'wide projection mismatch at case '..wideCount) end
end,emu.callbackType.exec,syms.base_wide_value)
emu.addMemoryCallback(function()
  prepareCount=prepareCount+1
  local offset=(prepareCount-1)*109
  for i=1,64 do emu.write(0x608F+i,preparedFaces:byte(offset+i),emu.memType.nesDebug) end
  for i=64,127 do emu.write(0x6090+i,165,emu.memType.nesDebug) end
  emu.write(0x6090+46,preparedFaces:byte(offset+65),emu.memType.nesDebug)
  emu.write(0x6090+47,preparedFaces:byte(offset+66),emu.memType.nesDebug)
  emu.write(0x6F01,preparedFaces:byte(offset+67),emu.memType.nesDebug)
  for i=0,15 do emu.write(0x6400+i,165,emu.memType.nesDebug) end
  prepareHeader={}
  for i=0,127 do prepareHeader[i]=rd(0x6090+i) end
  emu.write(0xD4,0x90,emu.memType.nesDebug);emu.write(0xD5,0x60,emu.memType.nesDebug)
  prepareCycles=emu.getState()['cpu.cycleCount'];prepareActive=true
end,emu.callbackType.exec,syms.base_prepare_case)
emu.addMemoryCallback(function()
  if integratedActive then integratedMisses=integratedMisses+1 else prepareMisses=prepareMisses+1 end
end,emu.callbackType.exec,syms.base_prepare_miss)
emu.addMemoryCallback(function()
  prepareActive=false
  local elapsed=emu.getState()['cpu.cycleCount']-prepareCycles
  prepareTotal=prepareTotal+elapsed;prepareMax=math.max(prepareMax,elapsed)
  local offset=(prepareCount-1)*109
  local invalid=preparedFaces:byte(offset+68)
  check(rd(0x6F02)%2==invalid,'wrong prepared face carry at case '..prepareCount)
  if invalid==0 then
    for i=1,18 do check(rd(0x6090+135+i)==preparedFaces:byte(offset+68+i),'prepared camera mismatch at case '..prepareCount..' byte '..i) end
    for i=1,18 do check(rd(0x6090+175+i)==preparedFaces:byte(offset+86+i),'prepared screen mismatch at case '..prepareCount..' byte '..i) end
    for i=1,3 do check(rd(0x6090+193+i)==preparedFaces:byte(offset+104+i),'prepared near flag mismatch at case '..prepareCount) end
    for i=1,2 do check(rd(0x6090+133+i)==preparedFaces:byte(offset+107+i),'prepared source ID mismatch at case '..prepareCount) end
  end
  for i=0,127 do check(rd(0x6090+i)==prepareHeader[i],'face preparation changed walk block at byte '..i) end
  for i=0,15 do check(rd(0x6400+i)==165,'face preparation scratch guard changed') end
  check(rd(0xD4)==0x90 and rd(0xD5)==0x60,'face preparation changed b_work')
end,emu.callbackType.exec,syms.base_prepare_value)
emu.addMemoryCallback(function()
  integratedCount=integratedCount+1;integratedCaseFaces=0
  local offset=(integratedCount-1)*130
  for i=1,128 do emu.write(0x608F+i,integratedWalks:byte(offset+i),emu.memType.nesDebug) end
  for i=0,15 do emu.write(0x6400+i,165,emu.memType.nesDebug) end
  emu.write(0xD4,0x90,emu.memType.nesDebug);emu.write(0xD5,0x60,emu.memType.nesDebug)
  integratedCycles=emu.getState()['cpu.cycleCount']
  integratedActive=true;prepareActive=true
end,emu.callbackType.exec,syms.base_integrated_case)
emu.addMemoryCallback(function()
  if not integratedActive then return end
  integratedFaces=integratedFaces+1;integratedCaseFaces=integratedCaseFaces+1
  local offset=(integratedFaces-1)*43
  check(rd(0x6090+46)==integratedExpected:byte(offset+1) and rd(0x6090+47)==integratedExpected:byte(offset+2),'integrated face order mismatch')
  for i=1,18 do check(rd(0x6090+135+i)==integratedExpected:byte(offset+2+i),'integrated camera mismatch at face '..integratedFaces..' byte '..i) end
  for i=1,18 do check(rd(0x6090+175+i)==integratedExpected:byte(offset+20+i),'integrated screen mismatch at face '..integratedFaces..' byte '..i) end
  for i=1,3 do check(rd(0x6090+193+i)==integratedExpected:byte(offset+38+i),'integrated near flag mismatch') end
  for i=1,2 do check(rd(0x6090+133+i)==integratedExpected:byte(offset+41+i),'integrated source ID mismatch') end
end,emu.callbackType.exec,syms.base_walk_prepared)
emu.addMemoryCallback(function()
  integratedActive=false;prepareActive=false
  local elapsed=emu.getState()['cpu.cycleCount']-integratedCycles
  integratedTotal=integratedTotal+elapsed;integratedMax=math.max(integratedMax,elapsed)
  local offset=(integratedCount-1)*130
  local expected=integratedWalks:byte(offset+129)+integratedWalks:byte(offset+130)*256
  check(integratedCaseFaces==expected,'integrated walk emitted wrong face count at case '..integratedCount)
  check(rd(0x6F02)%2==0,'integrated walk failed at case '..integratedCount)
  for i=0,15 do check(rd(0x6400+i)==165,'integrated scratch guard changed') end
  check(rd(0x6090+127)==1,'integrated stack changed mode byte')
  check(rd(0xD4)==0x90 and rd(0xD5)==0x60,'integrated walk changed b_work')
end,emu.callbackType.exec,syms.base_integrated_value)
emu.addMemoryCallback(function()
  cycles=emu.getState()['cpu.cycleCount']-cycles
  active=false
  audioWindow()
  local f=assert(io.open(out .. '/runtime-check.json','w'))
  f:write(string.format('{"geometry_bytes":%d,"math_cases":%d,"invalid_cases":%d,"source_points":%d,"point_cycles_mean":%.2f,"point_cycles_max":%d,"world_points":%d,"world_cycles_mean":%.2f,"world_cycles_max":%d,"clip_edges":%d,"triangles":%d,"triangle_cycles_mean":%.2f,"triangle_cycles_max":%d,"source_triangles":%d,"source_frames":%d,"source_frame_cycles_mean":%.2f,"source_frame_cycles_max":%d,"walk_cases":%d,"walk_faces":%d,"walk_cycles_mean":%.2f,"walk_cycles_max":%d,"copy_cases":%d,"wide_cases":%d,"prepared_faces":%d,"prepare_misses":%d,"prepare_cycles_mean":%.2f,"prepare_cycles_max":%d,"integrated_cases":%d,"integrated_faces":%d,"integrated_misses":%d,"integrated_cycles_mean":%.2f,"integrated_cycles_max":%d,"failures":%d,"nmis":%d,"dmc_frames":%d,"cycles":%d}',
    count,maths,invalid,projected,pointTotal/math.max(1,projected),pointMax,worldCount,worldTotal/math.max(1,worldCount),worldMax,edgeCount,triangleCount,triangleTotal/math.max(1,triangleCount),triangleMax,sourceCount,sourceFrames,sourceTotal/math.max(1,sourceFrames),sourceMax,walkCount,walkFaces,walkTotal/math.max(1,walkCount),walkMax,copyCount,wideCount,prepareCount,prepareMisses,prepareTotal/math.max(1,prepareCount),prepareMax,integratedCount,integratedFaces,integratedMisses,integratedTotal/math.max(1,integratedCount),integratedMax,failures,nmis,dmcFrames,cycles));f:close();trace:close()
  emu.stop(0)
end,emu.callbackType.exec,syms.base_test_done)
