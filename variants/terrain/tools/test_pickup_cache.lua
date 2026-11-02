local sym,events={},{}
for k,v in os.getenv('CACHE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('CACHE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,split=os.getenv('CACHE_OUT'),tonumber(os.getenv('CACHE_START')),os.getenv('CACHE_SPLIT')=='1'
local fixtures={{'control',3},{'offscreen',3},{'offscreen',15},{'offscreen',27},
                {'offscreen',39},{'occluded',15},{'vanished',27},{'far',39},
                {'crowded-offscreen',39}}
local frames,draws,failures=0,0,0
local collectStart=0
local phase,step=0,0
local rows,initialized,emitting,currentTarget={},{},nil,nil
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 if failures<50 then local f=assert(io.open(out..'/failures.log','ab'));f:write(why..'\n');f:close() end
end
local function row()
 local player=rd(sym.ov_cam);local key=phase*2+player
 if not rows[key] then rows[key]={name=fixtures[phase+1][1],slot=fixtures[phase+1][2],player=player,checks=0,collected=0,emitted=0,visible=0,cycles=0,maxCycles=0} end
 return rows[key]
end
local function active() return frames>=start and phase<#fixtures end
emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start then return end -- view_one is resident, before it maps BANK00
 local player=emu.getState()['cpu.x']
 if player==0 then draws=draws+1 end
 phase=math.min(#fixtures-1,(draws-1)//24);step=(draws-1)%24
 for y=12,40 do for x=12,40 do wr(0x6800+y*64+x,0) end end
 if fixtures[phase+1][1]=='occluded' then for x=21,27 do wr(0x6800+21*64+x,1) end end
 for p=0,(split and 1 or 0) do
  wr(sym.a_flags+p,0xC8);wr(sym.a_hp+p,255);wr(sym.a_sh+p,255)
  wr(sym.a_xl+p,128);wr(sym.a_xh+p,20);wr(sym.a_yl+p,128);wr(sym.a_yh+p,20)
  wr(sym.a_ang+p,0);wr(sym.a_angf+p,0);wr(sym.a_w0+p,0);wr(sym.a_wpose+p,0)
  wr(sym.a_flash+p,0);wr(sym.a_reload+p,0);wr(sym.a_cool+p,0);wr(sym.a_charge+p,0)
  wr(sym.a_carry+p,0);wr(sym.a_walk+p,0);wr(sym.a_zoom+p,0);wr(sym.rad_on+p,0)
 end
end,emu.callbackType.exec,sym.view_one)
emu.addMemoryCallback(function()
 if not active() or rd(0xF6)~=2 then return end
 collectStart=emu.getState()['cpu.cycleCount']
 local player=rd(sym.ov_cam);local kind,slot=table.unpack(fixtures[phase+1])
 for i=(split and 2 or 1),7 do wr(sym.a_flags+i,0) end
 for i=0,11 do wr(sym.p_type+i,255) end
 for i=0,47 do wr(sym.it_id+i,255);wr(sym.it_tmr+i,0) end
 if kind=='crowded-offscreen' then
  for i=0,47 do wr(sym.it_id+i,i%10);wr(sym.it_x+i,21+i%2);wr(sym.it_y+i,24+i%2) end
 end
 for i=0,2 do
  wr(sym.it_id+i,kind=='vanished' and 255 or i)
  local x,y=21+i%2,24+i%2
  if kind=='occluded' then x,y=(i==2 and 25 or 24),(i==1 and 22 or 21)
  elseif kind=='far' then x,y=40+i,40 end
  wr(sym.it_x+i,x);wr(sym.it_y+i,y)
 end
 if kind=='control' then for i=0,2 do wr(sym.it_id+i,255) end end
 wr(sym.it_id+slot,2);wr(sym.it_tmr+slot,0);wr(sym.it_x+slot,split and 24 or 22);wr(sym.it_y+slot,20)
 local key=phase*2+player
 if not initialized[key] then
  for i=0,2 do wr(sym.it_near+player*3+i,kind=='control' and 255 or i) end
  initialized[key]=true
 end
 row()
end,emu.callbackType.exec,sym.collect)
emu.addMemoryCallback(function()
 if not active() or rd(0xF6)~=2 or step<8 then return end
 local r=row();r.checks=r.checks+1
 local cycles=emu.getState()['cpu.cycleCount']-collectStart
 r.cycles=r.cycles+cycles;r.maxCycles=math.max(r.maxCycles,cycles)
 for i=0,rd(sym.ent_n)-1 do if rd(sym.ent_k+i)==2 and rd(sym.ent_i+i)==r.slot then r.collected=r.collected+1;break end end
 check(r.collected==r.checks,string.format('%s slot%d P%d step%d: visible target was not collected',r.name,r.slot,r.player,step))
end,emu.callbackType.exec,sym.sort_ents)
emu.addMemoryCallback(function()
 if not active() or rd(0xF6)~=2 or step<8 then return end
 local r=row();local index=emu.getState()['cpu.x']
 currentTarget=(rd(sym.ent_k+index)==2 and rd(sym.ent_i+index)==r.slot) and r or nil
end,emu.callbackType.exec,sym.draw_ent)
emu.addMemoryCallback(function()
 if not active() or rd(0xF6)~=2 or step<8 then return end
 local r=currentTarget
 if r then emitting={row=r,first=rd(sym.oam_i)};r.emitted=r.emitted+1 end
end,emu.callbackType.exec,sym.pput)
emu.addMemoryCallback(function()
 if rd(0xF6)~=2 or not emitting then return end
 local r=emitting.row;local base=rd(sym.oam_ptr)+256*rd(sym.oam_ptr+1);local visible=false
 for i=emitting.first,rd(sym.oam_i)-4,4 do if rd(base+i)~=255 then visible=true end end
 if visible then r.visible=r.visible+1 end
 emitting=nil
end,emu.callbackType.exec,sym.od)
emu.addMemoryCallback(function()
 if rd(0xF6)~=2 or draws<24*#fixtures then return end
 local cases={}
 for p=0,#fixtures-1 do for player=0,(split and 1 or 0) do
  local r=rows[p*2+player];check(r~=nil,'missing case')
  if r then
   check(r.checks==16 and r.collected==16 and r.emitted==16 and r.visible==16,'case failed collection/emission persistence')
   cases[#cases+1]=string.format('{"name":"%s","slot":%d,"player":%d,"checks":%d,"collected":%d,"emitted":%d,"visible":%d,"collection_cycles_mean":%.2f,"collection_cycles_max":%d}',
    r.name,r.slot,r.player,r.checks,r.collected,r.emitted,r.visible,r.cycles/math.max(1,r.checks),r.maxCycles)
  end
 end end
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"humans":%d,"mode":%d,"failures":%d,"frames":%d,"cases":[%s]}',
  rd(sym.cfg_humans),rd(sym.mode),failures,frames,table.concat(cases,',')));f:close();emu.stop(0)
end,emu.callbackType.exec,sym.oam_end)
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1;for c in e[3]:gmatch('.') do if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function() frames=frames+1 end,emu.eventType.endFrame)
