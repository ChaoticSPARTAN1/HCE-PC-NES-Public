local out=os.getenv('COMBAT_OUT');local sym={}
for k,v in os.getenv('COMBAT_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
local f=assert(io.open(out..'/cases.bin','rb'));local cases=f:read('*a');f:close()
local af=assert(io.open(out..'/ai-cases.bin','rb'));local aiCases=af:read('*a');af:close()
local sf=assert(io.open(out..'/shot-cases.bin','rb'));local shotCases=sf:read('*a');sf:close()
local function write(name,data)local h=assert(io.open(out..'/'..name,'wb'));h:write(data);h:close()end
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function word(a,v)wr(a,v);wr(a+1,v>>8)end
local started,pending=false,false
local index,checked,failures,points,sights=0,0,0,0,0
local aiIndex,aiChecks=0,0
local shotIndex,shotChecks,shotPhase=0,0,0
local kind,x,y,z,tx,ty,tz,expected
local columns={}
emu.addMemoryCallback(function()
 if pending and kind==1 and rd(0xF6)==0 then
  columns[#columns+1]=string.format('%d,%d,%d,%d',rd(sym.t_x)+rd(sym.t_x+1)*256,rd(sym.t_y)+rd(sym.t_y+1)*256,rd(sym.tc_oldfloor),rd(sym.tc_range_hi))
 end
end,emu.callbackType.exec,sym.tc_point)
emu.addMemoryCallback(function()
 if started or rd(0xF6)~=0 then return end
 started=true;wr(0x2000,0);wr(0xE000,0);wr(0x4015,0);wr(0xF7,0);wr(0xF8,0);wr(0xF9,0)
 local code={0xEA,0x78,0xA9,0,0x8D,0,0x20,0x8D,0,0xE0,0xA9,0,0x20,0,0,0x08,0x68,0x8D,0x80,0x60,0xAD,sym.t_sx&255,sym.t_sx>>8,0x8D,0x81,0x60,0x4C,0x0A,0x60}
 for i,value in ipairs(code) do wr(0x6000+i-1,value) end
 local state=emu.getState();state['cpu.pc']=0x6000;emu.setState(state)
end,emu.callbackType.exec,sym.ts_may_hit)
emu.addMemoryCallback(function()
 if not started or pending then return end
 if index*12>=#cases and aiIndex*17>=#aiCases and shotIndex*11>=#shotCases then
  write('result.json',string.format('{"cases":%d,"point_checks":%d,"sight_checks":%d,"ai_checks":%d,"hitscan_checks":%d,"failures":%d}',checked,points,sights,aiChecks,shotChecks,failures));emu.stop(failures==0 and 0 or 1);return
 end
 if index*12>=#cases and aiIndex*17>=#aiCases then
  x,y,z,tx,ty,tz,expected=string.unpack('<HHBHHBB',shotCases,shotIndex*11+1)
  shotIndex=shotIndex+1;kind=3;shotPhase=0;pending=true;wr(0x600B,0)
  for actor=0,7 do wr(sym.a_flags+actor,0) end
  for actor,p in pairs({[0]={x,y,z},[1]={tx,ty,tz}}) do
   wr(sym.a_xl+actor,p[1]);wr(sym.a_xh+actor,p[1]>>8)
   wr(sym.a_yl+actor,p[2]);wr(sym.a_yh+actor,p[2]>>8);wr(sym.a_floor+actor,p[3]);wr(sym.a_flags+actor,actor==0 and 0xC8 or 0x88)
   wr(sym.a_hp+actor,75);wr(sym.a_sh+actor,75);wr(sym.a_w0+actor,0)
  end
  wr(sym.gm_teams,0);wr(sym.cur,0);wr(0x071E,0);wr(0x0779,0)
  word(0x600D,sym.los_actors)
  local state=emu.getState();state['cpu.x']=0;state['cpu.y']=1;emu.setState(state)
  return
 end
 if index*12>=#cases then
  local ax,ay,az,bx,by,bz,angle
  x,y,z,ax,ay,az,bx,by,bz,angle,expected=string.unpack('<HHBHHBHHBBB',aiCases,aiIndex*17+1)
  aiIndex=aiIndex+1;kind=2;pending=true
  for actor=0,7 do wr(sym.a_flags+actor,0) end
  for actor,p in pairs({[0]={ax,ay,az},[1]={bx,by,bz},[2]={x,y,z}}) do
   wr(sym.a_xl+actor,p[1]);wr(sym.a_xh+actor,p[1]>>8)
   wr(sym.a_yl+actor,p[2]);wr(sym.a_yh+actor,p[2]>>8);wr(sym.a_floor+actor,p[3]);wr(sym.a_flags+actor,0x88)
  end
  wr(sym.gm_teams,0);wr(sym.bi,2);wr(sym.a_tgt+2,255);wr(sym.a_ang+2,angle);wr(0x600B,3)
  word(0xC6,sym.native_look_candidates);word(0x600D,sym.uf_farcall)
  return
 end
 wr(0x600B,0)
 kind,x,y,z,tx,ty,tz,expected=string.unpack('<BHHBHHBB',cases,index*12+1);index=index+1;pending=true
 columns={}
 if kind==0 then
  word(sym.t_x,x);word(sym.t_y,y);wr(sym.tc_oldfloor,z);wr(sym.tc_range_hi,z);wr(sym.tc_query_mode,1)
  word(0xC6,sym.tc_point);word(0x600D,sym.uf_farcall)
 else
  wr(sym.tc_query_mode,0)
  word(0x600D,sym.los_actors)
  wr(sym.a_xl,x);wr(sym.a_xh,x>>8);wr(sym.a_yl,y);wr(sym.a_yh,y>>8);wr(sym.a_floor,z)
  wr(sym.a_xl+1,tx);wr(sym.a_xh+1,tx>>8);wr(sym.a_yl+1,ty);wr(sym.a_yh+1,ty>>8);wr(sym.a_floor+1,tz)
  local state=emu.getState();state['cpu.x']=0;state['cpu.y']=1;emu.setState(state)
 end
end,emu.callbackType.exec,0x600A)
emu.addMemoryCallback(function()
 if not started or not pending then return end
 if kind==3 and shotPhase==0 then
  shotPhase=1;wr(sym.a_ang,rd(sym.r_ang));wr(0x600B,1)
  word(0xC6,sym.fire_hitscan);word(0x600D,sym.uf_farcall)
  local state=emu.getState();state['cpu.x']=0;state['cpu.y']=0;emu.setState(state)
  return
 end
 pending=false;checked=checked+1
 local actual=kind==3 and ((rd(sym.a_sh+1)<75 or rd(sym.a_hp+1)<75) and 1 or 0) or kind==2 and rd(sym.a_tgt+2) or kind==0 and (rd(0x6081)~=0 and 1 or 0) or rd(0x6080)&1
 if kind==0 then points=points+1 elseif kind==1 then sights=sights+1 elseif kind==2 then aiChecks=aiChecks+1 else shotChecks=shotChecks+1 end
 if actual~=expected then
  failures=failures+1
  write('failure-columns.csv',table.concat(columns,'\n'))
  write('failure.txt',string.format('case=%d kind=%d at=%d,%d,%d to=%d,%d,%d expected=%d actual=%d mode=%d floor=%d',index,kind,x,y,z,tx,ty,tz,expected,actual,rd(sym.tc_query_mode),rd(sym.t_sx)));emu.stop(1)
 end
end,emu.callbackType.exec,0x601A)
local frame=0
emu.addEventCallback(function()frame=frame+1;if frame>12000 then write('timeout.txt','native combat test timed out');emu.stop(1)end end,emu.eventType.endFrame)
local events={}
for a,b,s in os.getenv('COMBAT_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
emu.addEventCallback(function()
 if started then return end
 local pad={};for _,event in ipairs(events) do if frame>=event[1] and frame<=event[2] then for c in event[3]:gmatch('.') do local k=({A='a',T='start',D='down'})[c];if k then pad[k]=true end end end end
 emu.setInput(pad,0,0)
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function()wr(sym.map_id,10);wr(sym.init_humans,1);wr(sym.init_bots,0)end,emu.callbackType.exec,sym.start_match)
