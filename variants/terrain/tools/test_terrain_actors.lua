local out=os.getenv('ACTORS_OUT');local sym={}
for k,v in os.getenv('ACTORS_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
local function readfile(name)local f=assert(io.open(out..'/'..name,'rb'));local data=f:read('*a');f:close();return data end
local anchors,scenes=readfile('anchors.bin'),readfile('scenes.bin')
local corpseAnchors,ca=readfile('corpse-anchors.bin'),0
local zooms=readfile('zooms.bin');local zi,expectedRow=0,0
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function word(a,v)wr(a,v);wr(a+1,v>>8)end
local function signed(a)local n=rd(a)+rd(a+1)*256;return n>=32768 and n-65536 or n end
local function write(name,data)local f=assert(io.open(out..'/'..name,'wb'));f:write(data);f:close()end
local started,pending=false,false
local ai,si,kind,expectedY,expectedVisible,anchorEvents,failures=0,0,0,0,0,0,0
local function fail(reason)failures=failures+1;write('failure.txt',reason);emu.stop(1)end
emu.addMemoryCallback(function()
 if not pending or rd(0xF6)~=2 then return end
 anchorEvents=anchorEvents+1
 if signed(sym.ay)~=expectedY then fail(string.format('anchor=%d scene=%d expected=%d actual=%d eye=%d foot=%d hor=%d zoom=%d depth=%d scratch=%d,%d,%d ptr=%d,%d tmp2=%d',ai,si,expectedY,signed(sym.ay),rd(sym.ang_hi),rd(sym.a_floor+1),rd(sym.ov_hor),rd(sym.ov_zoom),rd(sym.ent_h),rd(0xC0),rd(0xC1),rd(0xC2),rd(0),rd(1),rd(8))) end
end,emu.callbackType.exec,sym.terrain_actor_anchor_done)
emu.addMemoryCallback(function()
 if started or rd(0xF6)~=0 then return end
 started=true;wr(0x2000,0);wr(0xE000,0);wr(0x4015,0);wr(0xF7,0);wr(0xF8,0);wr(0xF9,0)
 local code={0xEA,0x78,0xA9,0,0x8D,0,0x20,0x8D,0,0xE0,0xA9,2,0x20,sym.uf_farcall&255,sym.uf_farcall>>8,0x4C,0x0A,0x60}
 for i,value in ipairs(code) do wr(0x6000+i-1,value) end
 -- uf_farcall uses X for its stack access; establish the callee's entity
 -- index after the bank switch, exactly as its real BANK02 caller does.
 wr(0x6020,0xA2);wr(0x6021,0);wr(0x6022,0x4C)
 local state=emu.getState();state['cpu.pc']=0x6000;emu.setState(state)
end,emu.callbackType.exec,sym.ts_may_hit)
emu.addMemoryCallback(function()
 if not started or pending then return end
 if ai*7>=#anchors and ca*7>=#corpseAnchors and si*15>=#scenes and zi*3>=#zooms then
  write('result.json',string.format('{"anchor_cases":%d,"corpse_anchor_cases":%d,"scene_cases":%d,"zoom_row_cases":%d,"failures":%d}',ai,ca,si,zi,failures));emu.stop(0);return
 end
 pending=true;anchorEvents=0
 wr(0x600B,2);wr(0x6020,0xA2);wr(0x6021,0)
 wr(sym.map_id,10);wr(sym.ov_cam,0);wr(sym.a_floor,201)
 if zi*3<#zooms then
  local row,zoom;row,zoom,expectedRow=string.unpack('<BBB',zooms,zi*3+1);zi=zi+1;kind=2
  wr(sym.cam_zoom,zoom);wr(0x600B,35);wr(0x6020,0xA9);wr(0x6021,row);word(0x6023,sym.tr_zoom_height)
 elseif ai*7<#anchors then
  local eye,foot,depth,horizon,zoom
  eye,foot,depth,horizon,zoom,expectedY=string.unpack('<BBBBBh',anchors,ai*7+1);ai=ai+1;kind=0
  wr(sym.ang_hi,eye);wr(sym.a_floor+1,foot);wr(sym.ent_h,depth);wr(sym.ent_i,1);wr(sym.ov_hor,horizon);wr(sym.ov_zoom,zoom)
  word(0x6023,sym.terrain_actor_anchor)
 elseif ca*7<#corpseAnchors then
  local eye,foot,depth,horizon,zoom
  eye,foot,depth,horizon,zoom,expectedY=string.unpack('<BBBBBh',corpseAnchors,ca*7+1);ca=ca+1;kind=0
  wr(sym.ang_hi,eye);wr(sym.a_floor+1,201);wr(sym.corpse_floor,foot);wr(sym.ent_h,depth);wr(sym.ent_i,0);wr(sym.ov_hor,horizon);wr(sym.ov_zoom,zoom)
  word(0x6023,sym.terrain_corpse_anchor)
 else
  local x,y,z,tx,ty,tz,alive,angle
  x,y,z,tx,ty,tz,alive,angle,expectedVisible,expectedY=string.unpack('<HHBHHBBBBh',scenes,si*15+1);si=si+1;kind=1
  for actor=0,7 do wr(sym.a_flags+actor,0) end
  -- The gameplay camera actor is deliberately somewhere else. Collection
  -- must use the actual rendered camera snapshot, including its eye height.
  wr(sym.a_flags,0xC8);wr(sym.a_w0,0);wr(sym.a_xh,1);wr(sym.a_yh,1)
  wr(sym.a_xl+1,tx);wr(sym.a_xh+1,tx>>8);wr(sym.a_yl+1,ty);wr(sym.a_yh+1,ty>>8);wr(sym.a_floor+1,tz)
  wr(sym.a_flags+1,alive==1 and 0x88 or 8);wr(sym.a_team+1,0);wr(sym.a_w0+1,0)
  for i=0,sym.MAX_PROJ-1 do wr(sym.p_type+i,255) end
  for i=0,sym.MAX_ITEMS-1 do wr(sym.it_id+i,255) end
  for i=0,sym.ITEM_DROPS-1 do wr(sym.corpse_age+i,0) end
  if alive==0 then
   wr(sym.corpse_owner,1|((tx>>6)&3)<<3|((ty>>6)&3)<<5);wr(sym.corpse_age,120);wr(sym.corpse_floor,tz)
   wr(sym.it_x+sym.ITEM_DROP0,tx>>8);wr(sym.it_y+sym.ITEM_DROP0,ty>>8)
   wr(sym.a_floor+1,201) -- the owner's newer standing floor must not move its old corpse
  end
  word(sym.cam_x,x);word(sym.cam_y,y);wr(sym.cam_ang,angle);wr(sym.ang_hi,z+tonumber(os.getenv('ACTORS_EYE')))
  wr(sym.ov_zoom,0);wr(sym.ov_hor,112);wr(sym.ov_top,32);wr(sym.ov_bot,192);wr(sym.rad_on,0);wr(sym.rad_on+1,0);wr(sym.cfg_tracker,0)
  word(sym.oam_ptr,0x0200);wr(sym.oam_i,0);wr(sym.oam_lim,0xFC);wr(0x071E,0)
  word(0x6023,sym.oam_view)
 end
 word(0xC6,0x6020)
end,emu.callbackType.exec,0x600A)
emu.addMemoryCallback(function()
 if not started or not pending then return end
 pending=false
 if kind==2 then
  local actual=emu.getState()['cpu.a'];if actual~=expectedRow then fail(string.format('zoom row case=%d expected=%d actual=%d',zi,expectedRow,actual)) end
 elseif kind==0 then
  if anchorEvents~=1 then fail('anchor entry not reached') end
 else
  if anchorEvents~=expectedVisible then fail(string.format('scene=%d expected visible=%d anchors=%d',si,expectedVisible,anchorEvents));return end
  local body=0
  for address=0x0200,0x0200+rd(sym.oam_i)-1,4 do if rd(address+2)&3==2 then body=body+1 end end
  if (body>0)~=(expectedVisible==1) then fail(string.format('scene=%d OAM body=%d expected=%d',si,body,expectedVisible)) end
 end
end,emu.callbackType.exec,0x600F)
local frame,events=0,{}
for a,b,s in os.getenv('ACTORS_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
emu.addEventCallback(function()frame=frame+1;if frame>12000 then fail(string.format('actor harness timeout started=%s anchors=%d scenes=%d',tostring(started),ai,si)) end end,emu.eventType.endFrame)
emu.addEventCallback(function()
 if started then return end
 local pad={};for _,e in ipairs(events) do if frame>=e[1] and frame<=e[2] then for c in e[3]:gmatch('.') do local key=({A='a',B='b',T='start',E='select',U='up',D='down',L='left',R='right'})[c];if key then pad[key]=true end end end end
 emu.setInput(pad,0,0)
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function()wr(sym.map_id,10);wr(sym.init_humans,1);wr(sym.init_bots,0)end,emu.callbackType.exec,sym.start_match)
