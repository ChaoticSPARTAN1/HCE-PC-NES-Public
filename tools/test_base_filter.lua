local sym,events={},{}
for k,v in os.getenv('FILTER_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('FILTER_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start=os.getenv('FILTER_OUT'),tonumber(os.getenv('FILTER_START'))
local fixtures={
 {{13,9,10,10},{38,45,10,10}},{{0,0,64,64},{16,16,17,23}},
 {{0,0,1,1},{63,63,1,1}},{{0,0,64,1},{0,63,64,1}},
 {{0,0,1,64},{63,0,1,64}},{{0,0,32,64},{16,0,48,64}},
 {{7,11,39,31},{13,5,43,47}},{{20,20,24,24},{20,20,24,24}},
 {{0,0,64,64},{0,0,64,64}},{{0,0,64,64},{0,0,64,64}},
 {{0,0,64,64},{0,0,64,64}},{{0,0,64,64},{0,0,64,64}},{{0,0,0,64},{0,0,64,0}},
 {{63,0,2,64},{0,63,64,2}},{{64,0,1,1},{0,64,1,1}} }
local enabled={{1,1},{1,1},{1,1},{1,1},{1,1},{1,1},{1,1},{1,1},{0,1},{1,0},{0,0},{1,1},{1,1},{1,1},{1,1}}
local frames,cases,failures,checked,specialChecks,maxRegion,skipped,calls=0,0,0,0,0,0,0,0
local original,expected={},{}
local hidden,invalid=0,0
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function work() return rd(0xD4)+256*rd(0xD5) end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 if failures<30 then local f=assert(io.open(out..'/failures.log','ab'));f:write('case '..cases..': '..why..'\n');f:close() end
end
emu.addMemoryCallback(function() wr(sym.map_id,10);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=0 then return end
 for actor=0,1 do
  wr(sym.a_xl+actor,0);wr(sym.a_xh+actor,30);wr(sym.a_yl+actor,0);wr(sym.a_yh+actor,30)
  wr(sym.a_ang+actor,0);wr(sym.a_angf+actor,0);wr(sym.a_flags+actor,0xC8);wr(sym.a_hp+actor,255);wr(sym.a_sh+actor,255)
 end
 wr(sym.cam_x,0);wr(sym.cam_x+1,30);wr(sym.cam_y,0);wr(sym.cam_y+1,30);wr(sym.cam_ang,0);wr(sym.cam_frac,0)
end,emu.callbackType.exec,sym.render_occlusion)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=46 then return end
 cases=cases+1;check(cases<=#fixtures,'too many cases')
 original={};expected={}
 for i=0,4095 do
  local value=i%4
  if i%13==0 then value=({0x80,0x8F,0xA0,0xBF,0xC0,0xDF})[(i//13)%6+1] end
  original[i]=value;expected[i]=value;wr(0x6800+i,value)
 end
end,emu.callbackType.exec,sym.base_lod_hide_grid)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=46 or cases<1 then return end
 local w=work();local base=rd(w+10)
 wr(w+51,enabled[cases][base+1])
 if enabled[cases][base+1]==0 then skipped=skipped+1 end
end,emu.callbackType.exec,sym.base_lod_save_pose)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=46 or cases<1 then return end
 local w=work();local base=rd(w+10);local rect=fixtures[cases][base+1];local hide=rd(0xC2)~=0
 for i=1,4 do wr(w+17+i,rect[i]) end
 maxRegion=math.max(maxRegion,rect[3]*rect[4]);calls=calls+1
 check(enabled[cases][base+1]~=0,'inactive source region entered the filter')
 if rect[3]==0 or rect[4]==0 or rect[1]+rect[3]>64 or rect[2]+rect[4]>64 then invalid=invalid+1;return end
 for y=rect[2],rect[2]+rect[4]-1 do for x=rect[1],rect[1]+rect[3]-1 do
  local i=y*64+x;local v=expected[i]
  if hide then
   if v>0 and v<16 and rd(sym.map_styles+v)&1~=0 then expected[i]=v|0xE0 end
  elseif v>=0xE1 and v<0xF0 then expected[i]=v&15 end
 end end
end,emu.callbackType.exec,sym.base_lod_filter_rect)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=46 or cases<1 then return end
 for i=0,4095 do
  check(rd(0x6800+i)==expected[i],'region output differs at '..i);checked=checked+1
  if expected[i]>=0xE1 and expected[i]<0xF0 then hidden=hidden+1 end
  if original[i]>=128 then check(rd(0x6800+i)==original[i],'special cell changed');specialChecks=specialChecks+1 end
 end
end,emu.callbackType.exec,sym.base_lod_filter_rect_done)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=46 or cases<1 then return end
 for i=0,4095 do check(rd(0x6800+i)==original[i],'final grid differs at '..i);checked=checked+1 end
 if cases==#fixtures then
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"cases":%d,"failures":%d,"frames":%d,"checked_cells":%d,"special_checks":%d,"max_region_cells":%d,"skipped_regions":%d,"region_calls":%d,"hidden_cell_checks":%d,"invalid_regions":%d}',cases,failures,frames,checked,specialChecks,maxRegion,skipped,calls,hidden,invalid));f:close();emu.stop(0)
 end
end,emu.callbackType.exec,sym.base_lod_grid_restored)
emu.addEventCallback(function()
 local a={};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then for c in e[3]:gmatch('.') do a[keys[c]]=true end end end
 emu.setInput(a,0,0);emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function() frames=frames+1 end,emu.eventType.endFrame)
