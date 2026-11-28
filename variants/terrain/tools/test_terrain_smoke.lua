local out=os.getenv('PROBE_OUT')
local symbols={}
for k,v in os.getenv('PROBE_SYMS'):gmatch('([%w_]+)=(%d+)') do symbols[k]=tonumber(v) end
local function binary(name)
  local f=assert(io.open(out..'/'..name,'rb'));local data=f:read('*a');f:close();return data
end
local palette=binary('probe-palette.bin')
local nts,chrs={},{}
for view=0,3 do nts[view]=binary('probe-'..view..'.nt');chrs[view]=binary('probe-'..view..'.chr') end
local frames,loads,failures=0,0,0
local function check(condition,reason)
  if not condition then failures=failures+1;emu.log(reason) end
end
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
emu.addMemoryCallback(function()
  loads=loads+1
  local view=rd(symbols.view)
  check(view==(loads-1)%4,'wrong loaded view/order')
  for i=0,1023 do check(emu.read(0x2000+i,emu.memType.nesPpuMemory)==nts[view]:byte(i+1),'nametable mismatch '..i) end
  for i=0,8191 do check(emu.read(i,emu.memType.nesPpuMemory)==chrs[view]:byte(i+1),'CHR bank mismatch '..i) end
  for i=0,31 do
    local address=i
    if i%4==0 and i>=16 then address=i-16 end
    check(emu.read(0x3F00+i,emu.memType.nesPpuMemory)==palette:byte(address+1),'palette mismatch '..i)
  end
end,emu.callbackType.exec,symbols.load_done)
emu.addEventCallback(function()
  local input={}
  if frames>=20 and frames<35 then input.a=true end
  if frames>=50 and frames<65 then input.up=true end
  if frames>=80 and frames<95 then input.b=true end
  if frames>=110 and frames<125 then input.right=true end
  if frames>=140 and frames<145 then input.select=true end
  if frames>=150 and frames<155 then input.start=true end
  emu.setInput(input,0,0)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
  frames=frames+1
  if frames==15 or frames==45 or frames==75 or frames==105 or frames==135 then
    local expected=({[15]=0,[45]=1,[75]=2,[105]=3,[135]=0})[frames]
    check(rd(symbols.view)==expected,'held trigger changed view repeatedly')
    local f=assert(io.open(out..'/emulator-view-'..expected..'.png','wb'));f:write(emu.takeScreenshot());f:close()
  end
  if frames==170 then
    check(loads==5,'wrong load count / held or ignored controls')
    local f=assert(io.open(out..'/probe-test.json','w'))
    f:write(string.format('{"frames":%d,"view_loads":%d,"failures":%d}',frames,loads,failures));f:close()
    emu.stop(failures==0 and 0 or 1)
  end
end,emu.eventType.endFrame)
