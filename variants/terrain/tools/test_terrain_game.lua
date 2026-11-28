local out=os.getenv('TERRAIN_GAME_OUT')
local sym,events={},{}
for k,v in os.getenv('TERRAIN_GAME_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('TERRAIN_GAME_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local split=os.getenv('TERRAIN_GAME_SPLIT')=='1'
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function write(name,data)local f=assert(io.open(out..'/'..name,'wb'));f:write(data);f:close()end
local function dump(address,count)local s={};for i=0,count-1 do s[#s+1]=string.char(rd(address+i)) end;return table.concat(s)end
local frame,started,ticks,views,groups,failures=0,0,0,0,0,0
local active=false
local fired,damaged=false,false
local previousAmmo=nil
local mapperSelect=0
local nmiPending=false
local latestEnable=0
local expectedOam=nil
local oamAddress,oamChecks=0,0
local pose,entryTicks,initialX,initialY=nil,0,0,0
local seen={}
local zooms={}
local waterFixture={}
for number in (os.getenv('TERRAIN_GAME_WATER_FIXTURE') or ''):gmatch('%d+') do waterFixture[#waterFixture+1]=tonumber(number) end
local waterPending,waterCaptured=false,false
local structureFixtures={}
for entry in (os.getenv('TERRAIN_GAME_STRUCTURES') or ''):gmatch('[^;]+') do
 local values={};for value in entry:gmatch('%d+') do values[#values+1]=tonumber(value) end
 structureFixtures[#structureFixtures+1]=values
end
local collisionFixtures={}
for entry in (os.getenv('TERRAIN_GAME_COLLISIONS') or ''):gmatch('[^;]+') do
 local values={};for value in entry:gmatch('%d+') do values[#values+1]=tonumber(value) end
 collisionFixtures[#collisionFixtures+1]=values
end
local collisionCase,collisionFinished=0,false
local done=false
local function check(ok,reason)
 if not ok then failures=failures+1;local f=assert(io.open(out..'/failures.log','ab'));f:write(reason..'\n');f:close() end
end
local profile=os.getenv('TERRAIN_GAME_PROFILE')=='1'
local function writeProfile()
 -- The installed API takes memory type first (LuaApi::GetAccessCounters).
 local ok,counters=pcall(function()return emu.getAccessCounters(emu.memType.nesPrgRom,emu.counterType.execCount)end)
 if not ok then write('profile-error.txt',tostring(counters));emu.stop(1);return end
 local entries={}
 for address,count in pairs(counters) do
  if count>0 then entries[#entries+1]=string.format("\"%d\":%d",address,count) end
 end
 table.sort(entries);write("profile-instructions.json","{"..table.concat(entries,",").."}")
end
emu.addMemoryCallback(function(_,value)mapperSelect=value end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,value)
 if started>0 and mapperSelect&7==6 then check(value>=48 and value<=61,'terrain mapped data over live audio / DMC bank') end
end,emu.callbackType.write,0x8001)
emu.addMemoryCallback(function()nmiPending=true end,emu.callbackType.exec,sym.nmi)
emu.addMemoryCallback(function(_,value)
 if started>0 and nmiPending and value~=0 then
  nmiPending=false
  local state=emu.getState();local line=state['ppu.scanline']
  if line<200 then line=line+262 end
  latestEnable=math.max(latestEnable,line+state['ppu.cycle']/341)
  check(line+state['ppu.cycle']/341<=260,string.format('NMI display enable missed scanline margin: frame=%d line=%.3f',frame,line+state['ppu.cycle']/341))
 end
end,emu.callbackType.write,0x2001)
emu.addMemoryCallback(function(_,value)oamAddress=value end,emu.callbackType.write,0x2003)
emu.addMemoryCallback(function(_,page)
 expectedOam={};for i=0,255 do expectedOam[(i+oamAddress)&255]=rd(page*256+i) end
end,emu.callbackType.write,0x4014)
emu.addMemoryCallback(function()
 if started==0 or not expectedOam then return end
 for i=0,255 do
  local actual=emu.read(i,emu.memType.nesSpriteRam);local expected=expectedOam[i]
  if i&3==2 then actual=actual&0xE3;expected=expected&0xE3 end
  check(actual==expected,'OAM differs from DMA source')
  oamChecks=oamChecks+1
 end
end,emu.callbackType.exec,sym.irq_blank)
emu.addMemoryCallback(function()wr(sym.map_id,tonumber(os.getenv('TERRAIN_GAME_MAP')) or 10);wr(sym.init_humans,split and 2 or 1);wr(sym.init_bots,6)end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if rd(0xF6)~=1 then return end
 ticks=ticks+1
 if started==0 then started=frame;initialX=rd(sym.a_xh)*256+rd(sym.a_xl);initialY=rd(sym.a_yh)*256+rd(sym.a_yl) end
 if profile and ticks==1 then
  local ok,reason=pcall(function()emu.resetAccessCounters()end)
  if not ok then write('profile-error.txt',tostring(reason));emu.stop(1);return end
 end
 if #collisionFixtures>0 and ticks>=3 then
  local index=(ticks-3)//160+1
  if index<=#collisionFixtures then
   local fixture=collisionFixtures[index]
   if index~=collisionCase then
    collisionCase=index
    wr(sym.a_xl,fixture[1]);wr(sym.a_xh,fixture[1]//256)
    wr(sym.a_yl,fixture[2]);wr(sym.a_yh,fixture[2]//256);wr(sym.a_floor,fixture[4]);wr(sym.a_tarm,1);wr(sym.a_flags,0xC8)
   end
   local priorAngle=rd(sym.a_ang)
   wr(sym.a_ang,fixture[3]);wr(sym.a_zoom,0)
   wr(sym.a_tmr,0) -- scripted heading replaces the controller yaw snapshot
   wr(sym.a_flags,0xC8|(rd(sym.a_flags)&1));wr(sym.a_hp,255);wr(sym.a_sh,255)
   local f=assert(io.open(out..'/collision.csv','ab'))
   f:write(string.format('%d,%d,%d,%d,%d,%d\n',index,(ticks-3)%160,rd(sym.a_xl)+rd(sym.a_xh)*256,rd(sym.a_yl)+rd(sym.a_yh)*256,rd(sym.a_floor),priorAngle));f:close()
  else collisionFinished=true end
 end
 local ammo=rd(sym.a_mag0)
 if previousAmmo and ammo<previousAmmo then fired=true end
 previousAmmo=ammo
 for i=0,7 do if rd(sym.a_flags+i)&8~=0 and (rd(sym.a_hp+i)<75 or rd(sym.a_sh+i)<75) then damaged=true end end
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 if rd(0xF6)~=35 then return end
 active=true;entryTicks=ticks;views=views+1
 -- The uploader can still be displaying an earlier view at native entry.
 -- Exact camera samples are in group binaries; these are pipeline snapshots.
 if #structureFixtures>0 and views>1 and views<=#structureFixtures+1 then write(string.format('pipeline-before-view-%02d.png',views),emu.takeScreenshot()) end
 -- Keep projection fixtures independent of a human dying / respawning during combat.
 -- These camera transforms qualify the native fan, not the weapon input controls.
 local t=frame-started
 if #collisionFixtures>0 then wr(sym.cam_zoom,0);wr(sym.terrain_quality,2)
 elseif #structureFixtures==0 then
  -- Advance the geometry matrix by completed views, so a slow picture cannot
  -- skip a quality/scope fixture when a wall-clock window ends mid-render.
  local phase=views<=3 and 0 or views<=6 and 1 or views<=9 and 2 or 0
  wr(sym.terrain_quality,phase);wr(sym.cam_zoom,({[0]=0,[1]=1,[2]=3})[phase])
 end
 waterPending=t>=1100 and #waterFixture==3
 if waterPending then
  wr(sym.cam_x,waterFixture[1]);wr(sym.cam_x+1,waterFixture[1]//256)
  wr(sym.cam_y,waterFixture[2]);wr(sym.cam_y+1,waterFixture[2]//256)
  wr(sym.cam_ang,waterFixture[3]);wr(sym.cam_frac,0);wr(sym.cam_zoom,0)
 end
 if #structureFixtures>0 then
  local fixture=structureFixtures[math.min(views,#structureFixtures)]
  wr(sym.cam_x,fixture[1]);wr(sym.cam_x+1,fixture[1]//256)
  wr(sym.cam_y,fixture[2]);wr(sym.cam_y+1,fixture[2]//256)
  wr(sym.cam_ang,fixture[3]);wr(sym.cam_frac,0);wr(sym.cam_zoom,fixture[5] or 0);wr(sym.terrain_quality,fixture[4])
  wr(sym.terrain_camera_floor,255) -- choose the actual lower room floor
 end
 pose=string.char(rd(sym.cam_x),rd(sym.cam_x+1),rd(sym.cam_y),rd(sym.cam_y+1),rd(sym.cam_ang),rd(sym.v_half),rd(sym.v_row0),rd(sym.v_view),rd(sym.terrain_quality),rd(sym.cam_frac),rd(sym.cam_zoom),rd(sym.terrain_camera_floor))
end,emu.callbackType.exec,sym.terrain_game_view)
emu.addMemoryCallback(function()
 if not active or rd(0xF6)<35 or rd(0xF6)>46 then return end
 groups=groups+1
 local group=rd(sym.cl)
 if #collisionFixtures>0 or #structureFixtures>0 or views<=3 or not seen[pose:byte(9)] or not zooms[pose:byte(11)] or (waterPending and not waterCaptured) then
  write(string.format('group-%03d-%02d.bin',views,group),pose..dump(sym.ray_f,160)..dump(sym.terrain_depth,160)..dump(rd(sym.v_stage_hi)*256,1024))
 end
 if group==13 then
  seen[pose:byte(9)]=true
  zooms[pose:byte(11)]=true
  if waterPending then waterCaptured=true end
  local f=assert(io.open(out..'/views.log','ab'));f:write(string.format('view=%d frame=%d quality=%d ticks=%d\n',views,frame,rd(sym.terrain_quality),ticks));f:close()
 end
end,emu.callbackType.exec,sym.terrain_game_group_done)
emu.addMemoryCallback(function()
 if not active or rd(0xF6)<35 or rd(0xF6)>46 then return end
 check(ticks>entryTicks,'simulation did not advance inside native render')
 active=false
end,emu.callbackType.exec,sym.terrain_game_done)
emu.addEventCallback(function()
 local p1,p2={},{}
 if started==0 then
  local buttons=''
  for _,event in ipairs(events) do if frame>=event[1] and frame<=event[2] then buttons=event[3] end end
  local pad=p1
  for c in buttons:gmatch('.') do
   if c=='P' then pad=p2 else
    local key=({A='a',B='b',T='start',E='select',U='up',D='down',L='left',R='right'})[c]
    if key then pad[key]=true end;pad=p1
   end
  end
 else
  local t=frame-started
  if t>=30 and t<200 then p1.up=true;p1.right=true end
  if #collisionFixtures>0 then p1.right=false;p1.up=not collisionFinished end
  if t>=80 and t<300 then p1.a=true end
  if split and t>=20 and t<160 then p2.up=true;p2.left=true;p2.a=true end
 end
 emu.setInput(p1,0,0);emu.setInput(p2,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frame=frame+1
 if started>0 then
  local t=frame-started
  -- Cycle renderer modes for reference qualification; controller UI is tested separately.
  if t==480 then wr(sym.a_w0,2);wr(sym.a_mag0,4);wr(sym.a_zoom,1) end
  if t==800 then wr(sym.a_zoom,2) end
  if t==1100 then wr(sym.a_zoom,0) end
  if t==300 or t==650 or t==1000 or t==1300 then write('screen-'..t..'.png',emu.takeScreenshot()) end
  if ((#structureFixtures==0 and #collisionFixtures==0 and t>=1400 and views>=13) or (#structureFixtures>0 and views>#structureFixtures) or (#collisionFixtures>0 and collisionFinished)) and not active and not done then
   done=true
   check((#collisionFixtures>0 or #structureFixtures>0 or views>12) and groups>=views*14,'native views did not finish')
   if #collisionFixtures==0 then
    check(seen[0] and seen[1] and seen[2],string.format('not all quality modes finished: %s %s %s',tostring(seen[0]),tostring(seen[1]),tostring(seen[2])))
    if #structureFixtures==0 then check(zooms[0] and zooms[1] and zooms[3],'native normal / 2x / 8x ray fans not all exercised')
    else check(views>#structureFixtures,'not all source base fixtures completed') end
   end
   check(ticks>t*0.43,'live simulation fell substantially below 30 Hz')
   check(fired,'held fire did not consume weapon ammo')
   check(damaged,'combat never damaged an actor')
   check(rd(sym.a_xh)*256+rd(sym.a_xl)~=initialX or rd(sym.a_yh)*256+rd(sym.a_yl)~=initialY,'controller did not move actor')
   if profile then writeProfile() end
   write('result.json',string.format('{"frames":%d,"game_frames":%d,"ticks":%d,"views":%d,"groups":%d,"fired":%s,"combat_damage":%s,"scope_camera_fixtures":true,"oam_checks":%d,"latest_nmi_enable":%.4f,"failures":%d}',frame,t,ticks,views,groups,tostring(fired),tostring(damaged),oamChecks,latestEnable,failures));emu.stop(failures==0 and 0 or 1)
  end
 end
 if frame>5000 then write('timeout.png',emu.takeScreenshot());error('native game timed out') end
end,emu.eventType.endFrame)
