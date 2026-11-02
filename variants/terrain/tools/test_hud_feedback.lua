local sym,events={},{}
for key,value in os.getenv('HUD_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[key]=tonumber(value) end
for a,b,s in os.getenv('HUD_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,split=os.getenv('HUD_OUT'),tonumber(os.getenv('HUD_START')),os.getenv('HUD_SPLIT')=='1'
local frames,index,entered,stable,cases,tileChecks,failures,labels=0,0,0,0,0,0,0,0
local fixtures={}
for weapon=0,9 do fixtures[#fixtures+1]={weapon=weapon,mag=7+13*weapon,reserve=31+17*weapon} end
for _,mag in ipairs({0,1,9,10,37,99,100,255}) do fixtures[#fixtures+1]={weapon=0,mag=mag,reserve=255-mag} end
local messages={'ZAP RDY ','ZAP WAIT','RELOAD  ','NO AMMO ','CARRYING','RESPAWN '}
if not split then for status=0,5 do fixtures[#fixtures+1]={weapon=0,mag=status==3 and 0 or 37,reserve=61,status=status} end end
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function pp(a) return emu.read(a,emu.memType.nesPpuDebug) end
local function fail(why)
 failures=failures+1
 local file=assert(io.open(out..'/failures.log','ab'));file:write(why..'\n');file:close()
end
local function capture(name)
 local file=assert(io.open(out..'/'..name..'.png','wb'));file:write(emu.takeScreenshot());file:close()
end
emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start or rd(sym.nmi_ready)~=0 then return end
 if index==0 then index=1;entered=frames end
 local fixture=fixtures[index];if not fixture then return end
 for player=0,(split and 1 or 0) do
  wr(sym.a_flags+player,fixture.status==5 and 0x58 or 0xD8)
  wr(sym.a_w0+player,fixture.weapon);wr(sym.a_mag0+player,(fixture.mag+player*19)&255)
  wr(sym.a_res0+player,(fixture.reserve+player*23)&255)
  wr(sym.a_frag+player,(index+player)%5);wr(sym.a_plas+player,(index*3+player)%5)
  wr(sym.a_hp+player,fixture.status==5 and 0 or 75);wr(sym.a_sh+player,index%4*16)
  wr(sym.a_cool+player,fixture.status==1 and 1 or 0)
  wr(sym.a_reload+player,fixture.status==2 and 255 or 0)
  wr(sym.a_carry+player,fixture.status==4 and 1 or 0)
  wr(sym.a_charge+player,0);wr(sym.a_tmr+player,90);wr(sym.rad_on+player,0)
 end
 wr(sym.zap_active,fixture.status and 1 or 0);wr(sym.zap_ready,1)
end,emu.callbackType.exec,sym.hud_update)
local function expected()
 local fixture=fixtures[index];local cells={}
 local function put(row,column,value) cells[#cells+1]={row*32+column,value} end
 if fixture.status~=5 then
  for player=0,(split and 1 or 0) do
   local mag=(fixture.mag+player*19)&255;local reserve=(fixture.reserve+player*23)&255
   if split then
    local row=player==0 and 1 or 15
    put(row,2,sym.TILE_WICON_SM_BASE+fixture.weapon*2);put(row,3,sym.TILE_WICON_SM_BASE+fixture.weapon*2+1)
    for n=1,3 do
     put(row,4+n,string.format('%03d',mag):byte(n));put(row,8+n,string.format('%03d',reserve):byte(n))
    end
    put(row,8,string.byte('/'))
    put(row,13,sym.TILE_FRAG);put(row,14,48+(index+player)%5)
    put(row,15,sym.TILE_PLASMA_GREN);put(row,16,48+(index*3+player)%5)
    put(row,28,string.byte('7'));put(row,29,string.byte('5'))
   else
    for row=2,3 do
     for n=0,2 do put(row,2+n,sym.TILE_WICON_BASE+fixture.weapon*6+(row-2)*3+n) end
     for n=1,3 do put(row,4+n,sym.TILE_DIGIT_BIG_0+(string.format('%03d',mag):byte(n)-48)*2+row-2) end
    end
    put(2,16,sym.TILE_FRAG);put(2,17,48+index%5)
    put(3,16,sym.TILE_PLASMA_GREN);put(3,17,48+index*3%5)
   end
  end
 end
 if fixture.status then
  local message=messages[fixture.status+1]
  for n=1,8 do put(27,9+n,message:byte(n)) end
 end
 return cells
end
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1;for c in e[3]:gmatch('.') do if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if index==0 then return end
 local cells=expected();local good=frames>entered+2
 for _,cell in ipairs(cells) do
  for _,base in ipairs({0x2000,0x2400}) do
   tileChecks=tileChecks+1
   if pp(base+cell[1])~=cell[2] then good=false end
  end
 end
 stable=good and stable+1 or 0
 if stable>=2 or frames-entered>240 then
  if stable<2 then
   for _,cell in ipairs(cells) do
    for _,base in ipairs({0x2000,0x2400}) do
     if pp(base+cell[1])~=cell[2] then fail(string.format('case%d NT%04X: actual%d expected%d',index,base+cell[1],pp(base+cell[1]),cell[2])) end
    end
   end
  end
  capture(string.format('case-%02d',index));cases=cases+1
  if fixtures[index].status then labels=labels+1 end
  index=index+1;entered=frames;stable=0
  if index>#fixtures then
   local file=assert(io.open(out..'/result.json','w'))
   file:write(string.format('{"humans":%d,"mode":%d,"cases":%d,"failures":%d,"tile_checks":%d,"readiness_labels":%d,"frames":%d}',
    rd(sym.cfg_humans),rd(sym.mode),cases,failures,tileChecks,labels,frames))
   file:close();emu.stop(0)
  end
 end
end,emu.eventType.endFrame)
