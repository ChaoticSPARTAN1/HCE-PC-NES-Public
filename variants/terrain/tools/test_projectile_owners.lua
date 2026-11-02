local sym,events={},{}
for k,v in os.getenv('OWNER_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('OWNER_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,limit=os.getenv('OWNER_OUT'),tonumber(os.getenv('OWNER_START')),tonumber(os.getenv('OWNER_LIMIT'))
-- weapon, input, projectile type, grenade selection, charged release
local actions={{5,0,8,0,true},{0,0x20,3,0,false},{0,0x20,4,1,false},
               {3,0x80,0,0,false},{9,0x80,5,0,false}}
local frames,cases,failures,spawns,origins=0,0,0,0,0
local active,owner,mapEntry,action,caseSpawns,caseOrigins=false,0,0,nil,0,0
local expected={}
local speeds,actors,usedActions={},{},{}
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 if failures<80 then
  local f=assert(io.open(out..'/failures.log','ab'))
  f:write(string.format('case%d map-entry%d speed%d actor%d action%d: %s\n',
   cases,mapEntry,rd(sym.map_speed),owner,(cases-1)%5,why));f:close()
 end
end
local function count(values) local n=0;for _ in pairs(values) do n=n+1 end;return n end
local function finish()
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"cases":%d,"failures":%d,"spawns":%d,"origins":%d,"map_speed_entries":%d,"actors":%d,"actions":%d,"frames":%d}',
  cases,failures,spawns,origins,count(speeds),count(actors),count(usedActions),frames))
 f:close();emu.stop(0)
end
emu.addMemoryCallback(function() wr(sym.map_id,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 check(not active,'previous game tick did not reach projectile update')
 cases=cases+1;active=true;caseSpawns=0;caseOrigins=0
 local index=cases-1
 mapEntry=index//40;owner=(index//5)%8;local actionId=index%5
 action=actions[actionId+1];speeds[mapEntry]=true;actors[owner]=true;usedActions[actionId]=true
 wr(sym.map_speed,rd(sym.map_speed_tab+mapEntry))
 wr(sym.gm_over,0);wr(sym.gm_limit,0);wr(sym.gm_time,0);wr(sym.gm_time+1,0);wr(sym.aw_on,0)
 for i=0,7 do
  wr(sym.a_flags+i,0);wr(sym.a_inp+i,0);wr(sym.a_turn+i,0);wr(sym.a_strafe+i,0)
 end
 for i=0,11 do wr(sym.p_type+i,255) end
 for y=15,31 do for x=15,31 do wr(0x6800+y*64+x,0) end end
 wr(sym.a_flags+owner,owner<2 and 0xC8 or 0x88)
 wr(sym.a_hp+owner,255);wr(sym.a_sh+owner,255)
 wr(sym.a_w0+owner,action[1]);wr(sym.a_w1+owner,255)
 wr(sym.a_mag0+owner,rd(sym.wp_mag+action[1]));wr(sym.a_res0+owner,0)
 wr(sym.a_cool+owner,0);wr(sym.a_reload+owner,0);wr(sym.a_carry+owner,0)
 wr(sym.a_charge+owner,action[5] and 18 or 0);wr(sym.a_wpose+owner,action[5] and 1 or 0)
 wr(sym.a_frag+owner,4);wr(sym.a_plas+owner,4);wr(sym.a_gsel+owner,action[4])
 wr(sym.a_xl+owner,37+owner*11);wr(sym.a_xh+owner,20+owner)
 wr(sym.a_yl+owner,73+owner*13);wr(sym.a_yh+owner,21+owner)
 wr(sym.a_ang+owner,(owner*29+mapEntry*7)%256);wr(sym.a_angf+owner,0);wr(sym.a_zoom+owner,0)
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 if not active or rd(0xF6)~=1 then return end
 local actor=emu.getState()['cpu.x'];check(actor==owner,'unexpected actor executed weapon action')
 wr(sym.a_inp+actor,action[2])
 expected={rd(sym.a_xl+actor),rd(sym.a_xh+actor),rd(sym.a_yl+actor),rd(sym.a_yh+actor),rd(sym.a_ang+actor)}
end,emu.callbackType.exec,sym.do_weapons)
emu.addMemoryCallback(function()
 if not active or rd(0xF6)~=1 then return end
 local state=emu.getState();caseSpawns=caseSpawns+1;spawns=spawns+1
 check(state['cpu.x']==owner,'spawn owner '..state['cpu.x']..' differs from shooter')
 check(state['cpu.a']==action[3],'wrong projectile type')
 check(rd(sym.cur)==owner,'current actor was lost')
 -- Ordinary bot rockets/fuel rods intentionally scatter their aim. The weapon
 -- supplies that offset before spawning; other actions must keep their ray.
 local spread=rd(sym.tmp6);if spread>=128 then spread=spread-256 end
 if owner<2 or (cases-1)%5<3 then check(spread==0,'unexpected aim spread')
 else check(math.abs(spread)<=8,'bot aim scatter exceeds its cone') end
 expected[5]=(expected[5]+spread)%256
end,emu.callbackType.exec,sym.spawn_proj)
emu.addMemoryCallback(function()
 if not active or rd(0xF6)~=1 then return end
 local slot=emu.getState()['cpu.y'];caseOrigins=caseOrigins+1;origins=origins+1
 check(slot<12,'invalid projectile slot')
 check(rd(sym.p_type+slot)==action[3],'stored projectile type differs')
 check(rd(sym.p_owner+slot)==owner,'stored projectile owner differs')
 for i,name in ipairs({'p_xl','p_xh','p_yl','p_yh','p_ang'}) do
  check(rd(sym[name]+slot)==expected[i],name..' differs from shooter pose')
 end
end,emu.callbackType.exec,sym.proj_set_vel)
emu.addMemoryCallback(function()
 if not active or rd(0xF6)~=13 then return end
 check(caseSpawns==1,'expected one spawn, got '..caseSpawns)
 check(caseOrigins==1,'expected one initialized origin, got '..caseOrigins)
 active=false
 if cases==limit then finish() end
end,emu.callbackType.exec,sym.proj_update)
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1
  for c in e[3]:gmatch('.') do
   if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end
  end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function() frames=frames+1 end,emu.eventType.endFrame)
