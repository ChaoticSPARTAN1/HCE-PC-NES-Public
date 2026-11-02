local sym,events={},{ }
local bodyTiles={}
for tile in os.getenv('BODY_TILES'):gmatch('%d+') do bodyTiles[tonumber(tile)]=true end
local bodyCells=tonumber(os.getenv('BODY_CELLS'))
for k,v in os.getenv('BODY_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('BODY_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,split=os.getenv('BODY_OUT'),tonumber(os.getenv('BODY_START')),os.getenv('BODY_SPLIT')=='1'
local frames,ticks,phase,case,slot,failures=0,0,0,-1,0,0
local created,consumed,expiryStep=false,false,-1
local respawns,pickups,displayChecks,afterRespawn,afterPickup,expiryChecks=0,0,0,0,0,0
local phaseDisplays,phaseExpiry,phaseViews=0,0,0
local pageCases,lastPage,lastFlip,stableFrames={},-1,-1,0
local snapshots={}
local logged=-1
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 local f=assert(io.open(out..'/failures.log','a'));f:write(string.format('case%d phase%d tick%d: %s\n',case,phase,ticks,why));f:close()
end
local function position(i,x,y)
 wr(sym.a_xl+i,x&255);wr(sym.a_xh+i,x>>8);wr(sym.a_yl+i,y&255);wr(sym.a_yh+i,y>>8)
end
local function setup()
 case=case+1;slot=42+case%6;phase=0;created=false;consumed=false;expiryStep=-1
 phaseDisplays=0;phaseExpiry=0;phaseViews=0
 for y=12,40 do for x=12,40 do wr(0x6800+y*64+x,0) end end
 for i=0,47 do wr(sym.it_id+i,255);wr(sym.it_tmr+i,0) end
 for i=0,5 do
  wr(sym.corpse_age+i,i==case%6 and 1 or 20+i)
  wr(sym.corpse_owner+i,3);wr(sym.it_x+42+i,45+i);wr(sym.it_y+42+i,45)
 end
 for i=0,7 do wr(sym.a_flags+i,0);wr(sym.body_gun+i,255);wr(sym.a_inp+i,0);wr(sym.a_turn+i,0);wr(sym.a_strafe+i,0) end
 for i=0,(split and 1 or 0) do
  wr(sym.a_flags+i,0xC8);wr(sym.a_hp+i,255);wr(sym.a_sh+i,255);wr(sym.a_w0+i,case)
  wr(sym.a_w1+i,255);wr(sym.a_mag0+i,0);wr(sym.a_res0+i,0);wr(sym.a_team+i,0)
 end
 wr(sym.a_flags+2,8);wr(sym.a_hp+2,0);wr(sym.a_sh+2,0);wr(sym.a_w0+2,case)
 wr(sym.a_mag0+2,30);wr(sym.a_res0+2,0);wr(sym.a_resp+2,2);wr(sym.a_team+2,1)
 position(2,22*256+(case*25)%256,20*256+(case*37)%256)
 wr(sym.body_gun+3,slot) -- eviction must detach the previous actor's stale link
 wr(sym.gm_sec,0);wr(sym.gm_teams,0);wr(sym.aw_on,0)
end
emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 ticks=ticks+1
 if case<0 or (phase==4 and phaseExpiry>=8) then
  if case==9 then return end
  setup()
 end
 if not created and rd(sym.corpse_age+case%6)==30 then
  created=true
  check(rd(sym.it_id+slot)==case,'death did not retain the weapon id')
  check(rd(sym.body_gun+2)==slot and rd(sym.body_gun+3)==255,'drop reuse did not update actor links')
  local x,y=(case*25)%256,(case*37)%256
  local owner=2|((x&192)>>3)|((y&192)>>1)
  check(rd(sym.corpse_owner+case%6)==owner,'death position/owner quantisation differs')
  for i=0,5 do if i~=case%6 then
   check(rd(sym.corpse_age+i)==20+i,'allocator changed another corpse record')
   wr(sym.corpse_age+i,0)
  end end
 end
 if phase==0 and created and rd(sym.a_flags+2)&128~=0 then
  phase=1;phaseDisplays=0;phaseViews=0
  check(rd(sym.body_gun+2)==255,'respawn did not detach the live actor')
 end
 if phase==1 and phaseDisplays>=8 and phaseViews>=8 then phase=2 end
 if phase==2 and consumed and rd(sym.it_id+slot)==255 then
  phase=3;phaseDisplays=0;phaseViews=0
  check(rd(sym.corpse_age+case%6)>0,'gun consumption removed the corpse')
 end
 if phase==3 and phaseDisplays>=8 and phaseViews>=8 then phase=4;expiryStep=0 end
 if phase==4 and expiryStep>=0 and expiryStep<2 then
  wr(sym.gm_sec,29)
  if expiryStep==0 then
   wr(sym.corpse_age+case%6,2)
   -- An eliminated/dead participant must not resurrect an expired corpse
   -- through the actor renderer when its independent record reaches zero.
   wr(sym.a_flags+2,8);wr(sym.a_w0+2,255);wr(sym.a_resp+2,255);wr(sym.body_gun+2,slot)
   position(2,rd(sym.it_x+slot)*256+128,rd(sym.it_y+slot)*256+128)
  end
  expiryStep=expiryStep+1
 elseif phase==4 then check(rd(sym.corpse_age+case%6)==0,'corpse did not expire on its second second-tick') end
 for i=0,(split and 1 or 0) do
  local x,y=20*256+128,20*256+128
  if phase==2 and i==0 then x=rd(sym.it_x+slot)*256+128;y=rd(sym.it_y+slot)*256+128 end
  position(i,x,y);wr(sym.a_ang+i,0);wr(sym.a_angf+i,0);wr(sym.a_zoom+i,0)
  wr(sym.a_carry+i,0);wr(sym.a_wpose+i,0);wr(sym.a_flash+i,0);wr(sym.a_reload+i,0)
  wr(sym.a_cool+i,0);wr(sym.a_walk+i,0);wr(sym.rad_on+i,0)
  if phase==2 and i==0 then
   -- Take the ground gun into the free second slot. Battery weapons cannot
   -- donate reserve ammunition to an identical held weapon.
   wr(sym.a_w0,case==0 and 1 or 0);wr(sym.a_w1,255);wr(sym.a_mag0,0);wr(sym.a_res0,0)
  end
 end
 if rd(sym.a_flags+2)&128~=0 then position(2,42*256+128,40*256+128) end
 for i=0,11 do wr(sym.p_type+i,255) end
 local state=case*10+phase
 if state~=logged then
  local file=assert(io.open(out..'/phases.log','a'))
  file:write(string.format('frame%d tick%d case%d phase%d age%d item%d\n',frames,ticks,case,phase,rd(sym.corpse_age+case%6),rd(sym.it_id+slot)))
  file:close();logged=state
 end
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 if frames>=start and rd(0xF6)==1 then wr(sym.a_inp+emu.getState()['cpu.x'],0) end
end,emu.callbackType.exec,sym.do_weapons)
emu.addMemoryCallback(function()
 if frames>=start and rd(0xF6)==1 and rd(sym.cur)==2 then respawns=respawns+1 end
end,emu.callbackType.exec,sym.respawn)
emu.addMemoryCallback(function()
 if frames>=start and rd(0xF6)==1 and phase==2 and rd(sym.tmp5)==slot then
  consumed=true;pickups=pickups+1
 end
end,emu.callbackType.exec,sym.consume)
emu.addMemoryCallback(function()
 if frames<start or case<0 or rd(0xF6)~=2 then return end
 local found,actorBody=false,false
 for i=0,rd(sym.ent_n)-1 do
  if rd(sym.ent_k+i)==4 and rd(sym.ent_i+i)==case%6 then found=true end
  if rd(sym.ent_k+i)==0 and rd(sym.ent_i+i)==2 then actorBody=true end
 end
 if phase==1 then check(found,'corpse missing after actor respawn');afterRespawn=afterRespawn+1
 elseif phase==3 then check(found,'corpse missing after gun consumption');afterPickup=afterPickup+1
 elseif phase==4 and rd(sym.corpse_age+case%6)==0 then
  check(not found and not actorBody,'expired corpse remains in entity list');expiryChecks=expiryChecks+1;phaseExpiry=phaseExpiry+1
 end
 if (phase==1 or phase==3) and rd(sym.ov_cam)==0 then phaseViews=phaseViews+1 end
end,emu.callbackType.exec,sym.sort_ents)
emu.addMemoryCallback(function()
 if frames>=start and case>=0 and rd(0xF6)==2 then pageCases[rd(sym.oam_ptr+1)]={case=case,phase=phase} end
end,emu.callbackType.exec,sym.oam_end)
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1;for c in e[3]:gmatch('.') do if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 local page,flip=rd(sym.oam_page),rd(sym.flip_count)
 if page==lastPage and flip==lastFlip then stableFrames=stableFrames+1
 else stableFrames=0;lastPage=page;lastFlip=flip end
 local e=pageCases[page]
 if stableFrames>=2 and e and e.case==case and e.phase==phase and (phase==1 or phase==3) then
  local count=0
  for i=0,63 do
   local tile=emu.read(i*4+1,emu.memType.nesSpriteRam)
   if bodyTiles[tile] and emu.read(i*4,emu.memType.nesSpriteRam)<240 then count=count+1 end
  end
  check(count==bodyCells*(split and 2 or 1),'displayed OAM lost or duplicated corpse cells')
  displayChecks=displayChecks+1;phaseDisplays=phaseDisplays+1
  local key=case*10+phase
  if case<2 and not snapshots[key] then
   local file=assert(io.open(out..string.format('/weapon%d-phase%d.png',case,phase),'wb'))
   file:write(emu.takeScreenshot());file:close();snapshots[key]=true
  end
 end
 if case==9 and phase==4 and phaseExpiry>=8 then
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"failures":%d,"cases":10,"respawns":%d,"pickups":%d,"frames":%d,"ticks":%d,"display_checks":%d,"collected_after_respawn":%d,"collected_after_pickup":%d,"expiry_checks":%d}',
   failures,respawns,pickups,frames,ticks,displayChecks,afterRespawn,afterPickup,expiryChecks))
  f:close();emu.stop(0)
 end
 if frames>start+20000 then error('corpse lifecycle timed out at phase '..phase..' case '..case) end
end,emu.eventType.endFrame)
