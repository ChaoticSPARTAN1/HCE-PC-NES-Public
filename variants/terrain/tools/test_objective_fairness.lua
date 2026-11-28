local out,renderer=os.getenv('OBJ_OUT'),os.getenv('OBJ_RENDERER')
local sym,events={},{}
for k,v in os.getenv('OBJ_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('OBJ_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local frames,index,checks,failures=0,0,0,0
local cases,pending={},nil
local outcomes={}
local contact_calls,contact_bad_input=0,0
local contact_los,contact_points,contact_cycles=0,0,0
local active_contact,return_hooks=nil,{}
local max_contact_cycles,contract_failures=0,0
local perf=os.getenv('OBJ_PERF')=='1'
local probe_started,probe_cycles,probe_actors=0,0,0
local probe_los,probe_points=0,0
local probe_result,distinct_result='null','null'
local stress_poses={}
for name,offset in (os.getenv('OBJ_QUERIES') or ''):gmatch('([%w_]+)=(%d+)') do
 local query=name
 local address=tonumber(offset)
 local ok,err=pcall(function()
  emu.addMemoryCallback(function()
   if active_contact and pending then
    if query=='terrain_los_points' then
     contact_los=contact_los+1
     if pending.probe then probe_los=probe_los+1 end
    elseif query=='tc_point' then
     contact_points=contact_points+1
     if pending.probe then probe_points=probe_points+1 end
    end
   end
  end,emu.callbackType.exec,address,address,emu.cpuType.nes,emu.memType.nesPrgRom)
 end)
 if not ok then
  local f=assert(io.open(out..'/perf-error.txt','w'));f:write(tostring(err));f:close();error(err)
 end
end
if sym.objective_contact then
 emu.addMemoryCallback(function()
  if pending and rd(0xF6)==1 then
   contact_calls=contact_calls+1
   local s=emu.getState()
   local sp=s['cpu.sp']
   local pc=(rd(0x100+((sp+1)&255))+256*rd(0x100+((sp+2)&255))+1)&65535
   active_contact={cycles=s['cpu.cycleCount'],sp=sp,x=s['cpu.x'],pc=pc}
   if not return_hooks[pc] then
    return_hooks[pc]=true
    emu.addMemoryCallback(function()
     if active_contact and rd(0xF6)==1 and active_contact.pc==pc then
      local st=emu.getState()
      local elapsed=st['cpu.cycleCount']-active_contact.cycles
      max_contact_cycles=math.max(max_contact_cycles,elapsed)
      contact_cycles=contact_cycles+elapsed
      if pending and pending.probe then probe_cycles=probe_cycles+elapsed end
      if st['cpu.sp']~=((active_contact.sp+2)&255) or st['cpu.x']~=active_contact.x then contract_failures=contract_failures+1 end
      active_contact=nil
     end
    end,emu.callbackType.exec,pc)
   end
   local actor=s['cpu.x']
   if pending.probe and actor>=0 and actor<8 then probe_actors=probe_actors | (1<<actor) end
   if s['cpu.a']~=pending.tx or s['cpu.y']~=pending.ty or (not pending.probe and actor~=0) or actor>=8 then contact_bad_input=contact_bad_input+1 end
  end
 end,emu.callbackType.exec,sym.objective_contact)
end
if os.getenv('OBJ_LEGACY')=='1' then
 assert(sym.ctf_contact and sym.near_cell,'legacy control symbols missing')
 emu.addMemoryCallback(function()
  if rd(0xF6)~=1 then return end
  local state=emu.getState();state['cpu.pc']=sym.near_cell;emu.setState(state)
 end,emu.callbackType.exec,sym.ctf_contact)
end
local function open(x,y) local v=rd(0x6800+y*64+x);return v==0 or v>=128 end
local function classic()
 -- Loaded source-derived grid is never changed or emitted. Pick an actual
 -- corner wall crossing with radius-safe .4/.6 offsets, and an open axis door.
 for y=1,61 do for x=1,61 do
  if open(x,y) and open(x+1,y+1) and not open(x,y+1) and open(x+1,y) then
   cases[1]={x*256+102,y*256+154,0,x+1,y+1};break
  end
 end;if cases[1] then break end end
 for y=1,61 do for x=1,61 do
  if open(x,y) and open(x+1,y) then cases[2]={x*256+128,y*256+128,0,x+1,y};break end
 end;if cases[2] then break end end
 assert(cases[1] and cases[2],'source wall/open coverage missing')
end
if renderer=='native' then
 local f=assert(io.open(out..'/cases.bin','rb'));local data=f:read('*a');f:close()
 for i=0,1 do local ax,ay,z,x,y=string.unpack('<I2I2BBB',data,i*7+1);cases[i+1]={ax,ay,z,x,y} end
 if perf then
  local sf=assert(io.open(out..'/stress.bin','rb'));local sd=sf:read('*a');sf:close()
  for i=0,7 do local ax,ay,z,x,y=string.unpack('<I2I2BBB',sd,i*7+1);stress_poses[i+1]={ax,ay,z,x,y} end
 end
end
local function finish()
 local f=assert(io.open(out..'/result.json','w'))
 failures=failures+contract_failures
 f:write(string.format('{"checks":%d,"failures":%d,"contract_failures":%d,"max_contact_cycles":%d,"eight_actor_probe":%s,"distinct_actor_probe":%s,"outcomes":[%s]}',checks,failures,contract_failures,max_contact_cycles,probe_result,distinct_result,table.concat(outcomes,',')));f:close()
 emu.stop(failures==0 and 0 or 1)
end
emu.addMemoryCallback(function()
 wr(sym.map_id,renderer=='native' and 10 or 0);wr(sym.init_humans,2);wr(sym.init_bots,0)
end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if rd(0xF6)~=1 then return end
 if pending and pending.probe then
  local intact=rd(sym.flag_st+1)==0
  for a=0,7 do if rd(sym.a_carry+a)~=0 then intact=false end end
  local ok=intact and contact_calls==8 and probe_actors==255 and contact_bad_input==0 and not active_contact
  if not ok then failures=failures+1 end
  local label=pending.distinct and 'eight_distinct_subcell_blocked_grabs' or 'eight_same_team_blocked_grabs'
  local row=string.format('{"scenario":"%s","calls":%d,"actor_mask":%d,"sum_objective_cycles":%d,"los_calls":%d,"point_calls":%d,"passed":%s}',label,contact_calls,probe_actors,probe_cycles,probe_los,probe_points,tostring(ok))
  if pending.distinct then distinct_result=row else probe_result=row end
  pending=nil
  contact_calls=0;contact_bad_input=0
 end
 if pending then
  local actual=rd(pending.addr)
  checks=checks+1
  local ok=actual==pending.expected and contact_bad_input==0
  local extra={}
  for _,v in ipairs(pending.fields or {}) do
   local value=rd(v.addr)
   if value~=v.expected then ok=false end
   extra[#extra+1]=string.format('"%s":{"expected":%d,"actual":%d}',v.name,v.expected,value)
  end
  if not ok then failures=failures+1 end
  outcomes[#outcomes+1]=string.format('{"team":%d,"case":"%s","expected":%d,"actual":%d,"contact_calls":%d,"objective_cycles":%d,"los_calls":%d,"point_calls":%d,"bad_input":%d,"passed":%s,"fields":{%s}}',pending.team,pending.name,pending.expected,actual,contact_calls,contact_cycles,contact_los,contact_points,contact_bad_input,tostring(ok),table.concat(extra,','))
  contact_calls=0;contact_bad_input=0
  contact_los=0;contact_points=0;contact_cycles=0
  pending=nil
 end
 assert(rd(sym.map_id)==(renderer=='native' and 10 or 0),'wrong active match map')
 if index>=18 then
  if os.getenv('OBJ_LEGACY')=='1' or probe_started>=(perf and 2 or 1) then finish();return end
  -- Separate bounded diagnostics, NOT additional lifecycle case coverage.
  probe_started=probe_started+1
  probe_cycles=0;probe_actors=0;probe_los=0;probe_points=0
  contact_los=0;contact_points=0;contact_cycles=0
  local distinct=probe_started==2
  local ax,ay,z,tx,ty=table.unpack(cases[1])
  wr(sym.gm_type,1);wr(sym.gm_teams,1);wr(sym.gm_sec,1);wr(sym.gm_over,0);wr(sym.gm_limit,255);wr(sym.gm_time,0)
  for a=0,7 do
   local px,py,pz=ax,ay,z
   if distinct then px,py,pz=table.unpack(stress_poses[a+1]) end
   wr(sym.a_flags+a,0xC8);wr(sym.a_hp+a,75);wr(sym.a_sh+a,75);wr(sym.a_team+a,0);wr(sym.a_carry+a,0)
   wr(sym.a_xl+a,px);wr(sym.a_xh+a,px>>8);wr(sym.a_yl+a,py);wr(sym.a_yh+a,py>>8)
   if sym.a_floor then wr(sym.a_floor+a,pz) end
  end
  for t=0,1 do
   wr(sym.flag_st+t,0);wr(sym.flag_x+t,tx);wr(sym.flag_y+t,ty);wr(sym.flag_tmr+t,0)
   wr(sym.flag_pos+t*2,60);wr(sym.flag_pos+t*2+1,60)
  end
  pending={probe=true,distinct=distinct,tx=tx,ty=ty}
  return
 end
 if renderer=='main' and not cases[1] then classic() end
 local team=index<16 and index//8 or index-16
 local which=index<16 and index%8 or 8
 local enemy=1-team
 index=index+1
 local blocked=which==0 or which==2 or which==4
 local p=cases[blocked and 1 or 2]
 local ax,ay,z,tx,ty=table.unpack(p)
 wr(sym.gm_type,1);wr(sym.gm_teams,1);wr(sym.gm_sec,1);wr(sym.gm_over,0);wr(sym.gm_limit,255);wr(sym.gm_time,0)
 for a=0,7 do wr(sym.a_flags+a,0);wr(sym.a_carry+a,0);wr(sym.a_score+a,0) end
 wr(sym.a_flags,0xC8);wr(sym.a_hp,75);wr(sym.a_sh,75);wr(sym.a_team,team)
 wr(sym.a_xl,ax);wr(sym.a_xh,ax>>8);wr(sym.a_yl,ay);wr(sym.a_yh,ay>>8)
 if sym.a_floor then wr(sym.a_floor,z) end
 for t=0,1 do
  wr(sym.flag_st+t,0);wr(sym.flag_x+t,tx);wr(sym.flag_y+t,ty);wr(sym.flag_car+t,0);wr(sym.flag_tmr+t,0)
  wr(sym.flag_pos+t*2,tx);wr(sym.flag_pos+t*2+1,ty);wr(sym.team_score+t,0)
 end
 local name,addr,expected,fields
 if which<=1 then name=blocked and 'wall_grab' or 'open_grab';addr=sym.a_carry;expected=blocked and 0 or enemy+1
  -- Keep own stand distant so a legitimate grab cannot instantly capture.
  wr(sym.flag_pos+team*2,60);wr(sym.flag_pos+team*2+1,60)
 elseif which<=3 then
  name=blocked and 'wall_capture' or 'open_capture';addr=sym.team_score+team;expected=blocked and 0 or 1
  wr(sym.a_carry,enemy+1);wr(sym.flag_st+enemy,1);wr(sym.flag_car+enemy,0)
 elseif which<=5 then
  name=blocked and 'wall_return' or 'open_return';addr=sym.flag_st+team;expected=blocked and 2 or 0
  wr(sym.flag_st+team,2);wr(sym.flag_tmr+team,15)
  wr(sym.flag_st+enemy,1);wr(sym.flag_car+enemy,1)
 elseif which==6 then
  name='death_drop';addr=sym.flag_st+enemy;expected=2
  wr(sym.a_flags,0);wr(sym.a_carry,0x80| (enemy+1));wr(sym.flag_st+enemy,1);wr(sym.flag_car+enemy,0)
 elseif which==7 then
  name='timed_return_15';addr=sym.flag_st+enemy;expected=0
  -- Last second of the actual 15-second countdown. Full duration separately
  -- remains a coverage hold; never label this as 15 elapsed seconds.
  wr(sym.a_flags,0);wr(sym.flag_st+enemy,2);wr(sym.flag_tmr+enemy,1);wr(sym.gm_sec,0)
 else
  -- Logic-only row-2 fixture: deliberately no native floor-validity claim.
  -- An old drop timer must not act on a carried flag or duplicate home/carry.
  name='carried_row2_timer';addr=sym.flag_st+enemy;expected=1
  wr(sym.a_xl,128);wr(sym.a_xh,10);wr(sym.a_yl,128);wr(sym.a_yh,2)
  wr(sym.a_carry,enemy+1);wr(sym.flag_st+enemy,1);wr(sym.flag_car+enemy,0)
  wr(sym.flag_tmr+enemy,1);wr(sym.gm_sec,0)
  for t=0,1 do wr(sym.flag_pos+t*2,60);wr(sym.flag_pos+t*2+1,60) end
  fields={
   {name='timer',addr=sym.flag_tmr+enemy,expected=1},
   {name='carry',addr=sym.a_carry,expected=enemy+1},
   {name='carrier',addr=sym.flag_car+enemy,expected=0},
   {name='flag_x',addr=sym.flag_x+enemy,expected=10},
   {name='flag_y',addr=sym.flag_y+enemy,expected=2},
   {name='score',addr=sym.team_score+team,expected=0}}
 end
 pending={name=name,team=team,addr=addr,expected=expected,tx=tx,ty=ty,fields=fields}
end,emu.callbackType.exec,sym.mode_tick)
emu.addEventCallback(function()
 local p,q={},{};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames>=e[1] and frames<=e[2] then
  for c in e[3]:gmatch('.') do if keys[c] then p[keys[c]]=true end end
 end end
 emu.setInput(p,0,0);emu.setInput(q,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if frames>6000 then error('objective match timeout') end
end,emu.eventType.endFrame)
