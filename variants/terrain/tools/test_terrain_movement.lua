local out=os.getenv('MOVEMENT_OUT');local sym={}
local map=tonumber(os.getenv('MOVEMENT_MAP'))
for k,v in os.getenv('MOVEMENT_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
local function file(name)local f=assert(io.open(out..'/'..name,'rb'));local s=f:read('*a');f:close();return s end
local cases,ground=file('cases.bin'),file('ground.bin')
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function word(a,v)wr(a,v);wr(a+1,v>>8)end
local function write(name,s)local f=assert(io.open(out..'/'..name,'wb'));f:write(s);f:close()end
local started,pending=false,false
local index,phase,queries,reuse,queried,blocked=0,0,0,0,0,0
local begin,baselineCycles,nativeCycles,baselineTotal,nativeTotal=0,0,0,0,0
local x,y,z,dx,dy,bx,by,bc
local function fail(s)write('failure.txt',s);emu.stop(1)end
emu.addMemoryCallback(function()if started and pending and phase==1 and rd(0xF6)==0 then queries=queries+1 end end,emu.callbackType.exec,sym.tc_point)
emu.addMemoryCallback(function()
 if started or rd(0xF6)<35 or rd(0xF6)>46 then return end
 started=true;wr(0x2000,0);wr(0xE000,0);wr(0x4015,0);wr(0xF7,0);wr(0xF8,0);wr(0xF9,0)
 local code={0xEA,0x78,0xA9,0,0x8D,0,0x20,0x8D,0,0xE0,0xA2,0,0x20,0,0,0x08,0x68,0x8D,0x80,0x60,0x4C,0x0A,0x60}
 for i,v in ipairs(code) do wr(0x6000+i-1,v) end
 -- Historical outdoor movement: Classic collision, then an unconditional
 -- source-floor query. Its caller-bank/near-base dispatch overhead is omitted
 -- here, making the cycle comparison conservative for the optimized path.
 local old={}
 local function byte(v)old[#old+1]=v end
 local function abs(op,a)byte(op);byte(a&255);byte(a>>8)end
 abs(0x20,sym.move_actor_classic);byte(0x08)
 abs(0xAD,sym.a_flags);byte(0x29);byte(0xFE);abs(0x8D,sym.a_flags)
 abs(0xAD,sym.a_floor);abs(0x8D,sym.tc_oldfloor)
 for _,pair in ipairs({{sym.a_xl,sym.t_x},{sym.a_xh,sym.t_x+1},{sym.a_yl,sym.t_y},{sym.a_yh,sym.t_y+1}}) do abs(0xAD,pair[1]);abs(0x8D,pair[2]) end
 byte(0xA9);byte(sym.tc_point&255);byte(0x85);byte(0xC6)
 byte(0xA9);byte(sym.tc_point>>8);byte(0x85);byte(0xC7)
 byte(0xA9);byte(0);abs(0x20,sym.uf_farcall)
 abs(0xAD,sym.t_sx);byte(0xC9);byte(255);byte(0xF0);local branch=#old+1;byte(0)
 abs(0x8D,sym.a_floor);old[branch]=#old+1-(branch+1)
 byte(0x28);byte(0x60)
 assert(0x6020+#old<=0x6080,'baseline harness overlaps flag output')
 for i,v in ipairs(old) do wr(0x6020+i-1,v) end
 local state=emu.getState();state['cpu.pc']=0x6000;emu.setState(state)
end,emu.callbackType.exec,sym.terrain_game_view)
emu.addMemoryCallback(function()
 if not started or pending then return end
 if phase==0 then
  if index*9>=#cases then
   write('result.json',string.format('{"cases":%d,"failures":0,"reuse_cases":%d,"queried_cases":%d,"blocked_cases":%d,"baseline_cycles":%d,"native_cycles":%d,"cycle_reduction_percent":%.5f}',index,reuse,queried,blocked,baselineTotal,nativeTotal,100*(baselineTotal-nativeTotal)/baselineTotal));emu.stop(0);return
  end
  x,y,z,dx,dy=string.unpack('<HHBhh',cases,index*9+1);index=index+1
 end
 pending=true;queries=0
 wr(sym.map_id,map);wr(sym.a_xl,x);wr(sym.a_xh,x>>8);wr(sym.a_yl,y);wr(sym.a_yh,y>>8);wr(sym.a_floor,z);wr(sym.a_flags,0xC9)
 word(sym.mv_dx,dx);word(sym.mv_dy,dy);word(0x600D,phase==0 and 0x6020 or sym.terrain_actor_move)
 begin=emu.getState()['cpu.cycleCount']
end,emu.callbackType.exec,0x600A)
emu.addMemoryCallback(function()
 if not started or not pending then return end
 pending=false
 local ax,ay,carry=rd(sym.a_xl)+rd(sym.a_xh)*256,rd(sym.a_yl)+rd(sym.a_yh)*256,rd(0x6080)&1
 local elapsed=emu.getState()['cpu.cycleCount']-begin
 if phase==0 then bx,by,bc=ax,ay,carry;baselineCycles=elapsed;phase=1;return end
 nativeCycles=elapsed;baselineTotal=baselineTotal+baselineCycles;nativeTotal=nativeTotal+nativeCycles
 local expected=ground:byte((by//128)*128+bx//128+1);if expected==255 then expected=z end
 if ax~=bx or ay~=by or carry~=bc or rd(sym.a_floor)~=expected or rd(sym.a_flags)&1~=0 then fail(string.format('case=%d old=%d,%d,%d delta=%d,%d actual=%d,%d,%d,%d expected=%d,%d,%d,%d flags=%02x',index,x,y,z,dx,dy,ax,ay,rd(sym.a_floor),carry,bx,by,expected,bc,rd(sym.a_flags)));return end
 if queries==0 then reuse=reuse+1 else queried=queried+1 end
 if carry~=0 then blocked=blocked+1 end
 phase=0
end,emu.callbackType.exec,0x6014)
local frame,events=0,{}
for a,b,s in os.getenv('MOVEMENT_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
emu.addEventCallback(function()frame=frame+1;if frame>12000 then fail('movement harness timeout') end end,emu.eventType.endFrame)
emu.addEventCallback(function()
 if started then return end
 local pad={};for _,e in ipairs(events) do if frame>=e[1] and frame<=e[2] then for c in e[3]:gmatch('.') do local key=({A='a',B='b',T='start',E='select',U='up',D='down',L='left',R='right'})[c];if key then pad[key]=true end end end end
 emu.setInput(pad,0,0)
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function()wr(sym.map_id,map);wr(sym.init_humans,1);wr(sym.init_bots,0)end,emu.callbackType.exec,sym.start_match)
