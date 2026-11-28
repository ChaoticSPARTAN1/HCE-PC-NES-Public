-- Explicit bounded fixtures: real game flow, actual projector/OAM, actual ticks.
local s,events={},{}
for k,v in os.getenv('WEAPON_SYMS'):gmatch('([%w_]+)=(%d+)') do s[k]=tonumber(v) end
for a,b,c in os.getenv('WEAPON_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),c} end
local out,start=os.getenv('WEAPON_OUT'),tonumber(os.getenv('WEAPON_START'))
local frame,ticks,failures,frag,fuel,hold=0,0,0,0,0,0
local expired=false
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function check(ok,msg)
 if ok then return end;failures=failures+1
 local f=assert(io.open(out..'/failures.log','ab'));f:write(msg..'\n');f:close()
end
local function xy(i,x,y)
 wr(s.p_xl+i,x);wr(s.p_xh+i,x>>8);wr(s.p_yl+i,y);wr(s.p_yh+i,y>>8)
end
emu.addMemoryCallback(function()wr(s.map_id,0)end,emu.callbackType.exec,s.start_match)
emu.addMemoryCallback(function()
 if frame<start or rd(0xF6)~=1 then return end
 ticks=ticks+1
 for i=1,7 do wr(s.a_flags+i,0)end
 if ticks==1 then
  for i=0,11 do wr(s.p_type+i,255)end
  -- A completely off-screen blast must remain readable, then time out.
  wr(s.p_type+11,7);wr(s.p_tgt+11,3);wr(s.p_life+11,12)
  wr(s.p_vx+11,0);wr(s.p_vy+11,60);xy(11,0,0)
 end
 if ticks>15 and ticks<60 then
  check(rd(s.p_type+11)==7 and rd(s.p_life+11)==6,'unseen blast expired or lost its readable middle cloud')
  hold=hold+1
 end
 if ticks==62 then expired=rd(s.p_type+11)==255;check(expired,'unseen blast retained a projectile slot beyond its bound')end
end,emu.callbackType.exec,s.game_tick)
emu.addMemoryCallback(function()
 if frame<start or rd(0xF6)~=2 or rd(s.ov_cam)~=0 then return end
 -- Isolate projector presentation from collision/map fixtures. These are
 -- pre-existing explosions, so this fixture must never apply splash damage.
 wr(s.cam_x,128);wr(s.cam_x+1,20);wr(s.cam_y,128);wr(s.cam_y+1,20);wr(s.cam_ang,0)
 for i=0,55 do wr(s.ray_hh+i,0)end
 for i=0,1 do
  wr(s.p_type+i,7);wr(s.p_tgt+i,i==0 and 3 or 5)
  wr(s.p_life+i,6);wr(s.p_vx+i,0);wr(s.p_vy+i,60)
  xy(i,22*256+128,20*256+(i==0 and 80 or 176))
 end
end,emu.callbackType.exec,s.oam_view)
emu.addMemoryCallback(function()
 if frame<start or rd(0xF6)~=2 then return end
 if rd(s.p_vx)==1 then frag=frag+1 end
 if rd(s.p_vx+1)==1 then fuel=fuel+1 end
 if ticks>=64 then
  check(frag>0,'frag explosion never reached OAM')
  check(fuel>0,'fuel explosion never reached OAM')
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"failures":%d,"frag_presentations":%d,"fuel_presentations":%d,"unseen_hold_checks":%d,"unseen_expired":%s,"ticks":%d}',failures,frag,fuel,hold,tostring(expired),ticks));f:close();emu.stop(failures==0 and 0 or 1)
 end
end,emu.callbackType.exec,s.oam_end)
emu.addMemoryCallback(function()
 if frame>=start and rd(0xF6)==1 then check(false,'presentation fixture repeated splash damage')end
end,emu.callbackType.exec,s.splash_at)
emu.addEventCallback(function()
 local p={};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events)do if frame+1>=e[1]and frame+1<=e[2]then for c in e[3]:gmatch('.')do p[keys[c]]=true end end end
 emu.setInput(p,0,0);emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()frame=frame+1;if frame>start+2500 then error('explosion fixture stalled')end end,emu.eventType.endFrame)
