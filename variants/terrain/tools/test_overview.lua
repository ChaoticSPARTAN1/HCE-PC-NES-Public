local out=os.getenv('OVERVIEW_OUT')
local sym={}
for k,v in os.getenv('OVERVIEW_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
local split=os.getenv('OVERVIEW_SPLIT')=='1'
local terrain=os.getenv('OVERVIEW_TERRAIN')=='1'
local events={}
for a,b,s in (os.getenv('OVERVIEW_SCRIPT') or ''):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local viewer=split and 1 or 0
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function write(name,text) local f=assert(io.open(out..'/'..name,'wb'));f:write(text);f:close() end
local frames,gameStart,opened,closed,checks,failures,ticks=0,0,0,0,0,0,0
local deadChecks,yellowChecks,arrowMask=0,0,0
local bg,palette,save,initialX,initialY,entryTicks=nil,nil,nil,0,0,0
local moved=false
local deadFixture,fireFixture=false,false
local comboFrame,fontFrame=-1,-1
local function check(ok,why) checks=checks+1;if not ok then failures=failures+1;emu.log(why);local f=assert(io.open(out..'/failures.log','ab'));f:write(why..'\n');f:close() end end
local function shot(name) write(name..'.png',emu.takeScreenshot()) end
emu.addMemoryCallback(function()
 if opened==0 or closed>0 then return end
 comboFrame=frames
 local line=emu.getState()['ppu.scanline']
 check(line>=39 and line<=42,'map CHR switch missed top margin')
end,emu.callbackType.exec,sym.irq_map_combo)
emu.addMemoryCallback(function()
 if opened==0 or closed>0 then return end
 fontFrame=frames
 local line=emu.getState()['ppu.scanline']
 check(line>=175 and line<=179,'font CHR switch missed lower margin')
end,emu.callbackType.exec,sym.irq_map_font)
emu.addMemoryCallback(function()
 wr(sym.map_id,tonumber(os.getenv('OVERVIEW_MAP')) or 10);wr(sym.init_bots,6);wr(sym.init_humans,split and 2 or 1)
end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if rd(0xF6)~=1 then return end
 if gameStart==0 then gameStart=frames end
 ticks=ticks+1
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 palette={};save={}
 for i=0,15 do palette[i]=rd(sym.pal_buffer+i) end
 for i=0,181 do save[i]=rd(0x7F00+i) end
end,emu.callbackType.exec,sym.overview_match)
emu.addMemoryCallback(function()
 if rd(0xF6)~=47 then return end
 opened=frames;entryTicks=ticks
 check(rd(0x6300)==viewer,'wrong overview owner')
 if terrain then check(rd(sym.terrain_quality)==0,'terrain did not boot in PLAY quality') end
 initialX=rd(sym.a_xh+viewer)*256+rd(sym.a_xl+viewer)
 initialY=rd(sym.a_yh+viewer)*256+rd(sym.a_yl+viewer)
 bg={};for i=0,1023 do bg[i]=emu.read(0x2000+i,emu.memType.nesPpuMemory) end
end,emu.callbackType.exec,sym.overview_ready)
emu.addMemoryCallback(function()
 if opened==0 or closed>0 or rd(0xF6)~=47 then return end
 local t=frames-opened
 if t>=90 and not deadFixture then
  deadFixture=true;wr(sym.a_flags+2,rd(sym.a_flags+2)&0x7F);wr(sym.a_hp+2,0);wr(sym.a_resp+2,60);wr(sym.a_w0+2,255)
 end
 if t>=120 and not fireFixture then fireFixture=true;wr(sym.a_flash+3,2) end
 if t>=180 and t<340 then wr(sym.a_ang+viewer,((t-180)//20)*32) end
end,emu.callbackType.exec,sym.om_markers)
emu.addMemoryCallback(function()
 if opened==0 or closed>0 or rd(0xF6)~=47 then return end
 local index=0
 for actor=0,7 do
  local flags=rd(sym.a_flags+actor)
  if flags&8~=0 then
   local alive=(flags&128)~=0
   local tile=not alive and 0xC8 or (actor==viewer and (0xC0+(((rd(sym.a_ang+actor)+16)&255)//32)) or 0xC9)
   local palette=2
   if alive then
    if actor==viewer then palette=0
    elseif rd(sym.gm_teams)~=0 and rd(sym.a_team+actor)==rd(sym.a_team+viewer) then palette=1 end
    if rd(0x6310+actor)>0 and rd(0x6306)&4~=0 then palette=3;yellowChecks=yellowChecks+1 end
   else deadChecks=deadChecks+1 end
   local at=0x6100+index*4
   check(rd(at+1)==tile,string.format('wrong marker frame=%d actor=%d actual=%02x expected=%02x angle=%d',frames,actor,rd(at+1),tile,rd(sym.a_ang+actor)))
   check(rd(at+2)==palette,'wrong team / shooting colour')
   local cx=rd(sym.a_xh+actor)-rd(sym.ld_bx)
   local cy=rd(sym.a_yh+actor)-rd(sym.ld_by)
   local px=((2*cx+1)*7+2)//4
   if rd(sym.ld_k)==2 then px=px//2 end
   px=px+rd(sym.ld_col0)*8-4
   local py=cy*(rd(sym.ld_k)==2 and 2 or 4)+(rd(sym.ld_k)==2 and 1 or 2)+rd(sym.ld_row0)*8-5
   check(rd(at)==(py&255) and rd(at+3)==(px&255),'marker is not at actor source-grid position')
   if actor==viewer and alive then arrowMask=arrowMask|(1<<(tile-0xC0)) end
   index=index+1
  end
 end
 check(rd(sym.ld_n)==index,'incorrect participant marker count')
 for i=0,1023 do check(emu.read(0x2000+i,emu.memType.nesPpuMemory)==bg[i],'simulation changed the map nametable') end
 local x=rd(sym.a_xh+viewer)*256+rd(sym.a_xl+viewer)
 local y=rd(sym.a_yh+viewer)*256+rd(sym.a_yl+viewer)
 if x~=initialX or y~=initialY then moved=true end
end,emu.callbackType.exec,sym.overview_markers_done)
emu.addMemoryCallback(function()
 if rd(0xF6)~=47 or opened==0 then return end
 closed=frames
 if terrain then check(rd(sym.terrain_quality)==1,string.format('A+Select did not switch terrain quality to DETAIL opened=%d closed=%d owner=%d new=%02x held=%02x over=%d quality=%d',opened,closed,rd(0x6300),rd(sym.pad_new+viewer),rd(sym.pad_held+viewer),rd(sym.gm_over),rd(sym.terrain_quality))) end
 for i=0,15 do check(rd(sym.pal_buffer+i)==palette[i],'map palette was not restored') end
 for i=0,181 do check(rd(0x7F00+i)==save[i],'overview changed profile/save bytes') end
end,emu.callbackType.exec,sym.overview_closed)
emu.addEventCallback(function()
 local input={}
 local first,second={},{}
 if gameStart==0 then
  local buttons=''
  for _,event in ipairs(events) do if frames>=event[1] and frames<=event[2] then buttons=event[3] end end
  local pad=first
  for c in buttons:gmatch('.') do
   if c=='P' then pad=second else
    local key=({A='a',B='b',T='start',E='select',U='up',D='down',L='left',R='right'})[c]
    if key then pad[key]=true end;pad=first
   end
  end
 end
 if gameStart>0 and opened==0 then
  local t=frames-gameStart
  if t>=30 then input.select=true end
  if t>=50 and t<54 then input.start=true end
 end
 if opened>0 and closed==0 then
  local t=frames-opened
  if t>3 then check(comboFrame==frames-1 and fontFrame==frames-1,'map IRQ split skipped a frame while simulation ran') end
  if t>=20 and t<80 then input.up=true;input.right=true end
  if t>=100 and t<115 then input.a=true end
  if t>=360 and t<368 then input.select=true;if terrain then input.a=true end end
 end
 if gameStart>0 then first=viewer==0 and input or {};second=viewer==1 and input or {} end
 emu.setInput(first,0,0)
 emu.setInput(second,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if opened>0 and closed==0 then
  local t=frames-opened
  if t==80 or t==110 or t==145 or t==210 or t==310 then shot('map-'..t) end
 end
 if closed>0 and frames-closed==100 then
  check(ticks-entryTicks>50,'world simulation stopped while map was open')
  check(moved,'local controller did not move player with map open')
  check(deadChecks>0,'death X not exercised');check(yellowChecks>0,'shooting yellow not exercised')
  check(arrowMask==255,'not all eight facing arrows were exercised')
  check(rd(0xF7)==(split and 2 or 1),'gameplay display mode not restored')
  shot('returned-game')
  write('result.json',string.format('{"frames":%d,"checks":%d,"failures":%d,"live_ticks":%d,"death_checks":%d,"yellow_checks":%d,"facing_mask":%d,"moved":%s,"viewer":%d}',frames,checks,failures,ticks-entryTicks,deadChecks,yellowChecks,arrowMask,tostring(moved),viewer))
  emu.stop(failures==0 and 0 or 1)
 end
 if frames>3000 then shot('timeout');write('timeout.json',string.format('{"gameStart":%d,"opened":%d,"closed":%d}',gameStart,opened,closed));error('overview enter/exit timed out') end
end,emu.eventType.endFrame)
