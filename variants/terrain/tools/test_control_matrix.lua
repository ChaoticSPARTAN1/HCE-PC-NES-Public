local out,start=os.getenv('CTRL_OUT'),tonumber(os.getenv('CTRL_START'))
local humans=os.getenv('CTRL_SPLIT')=='1' and 2 or 1
local sym,events={},{}
for k,v in os.getenv('CTRL_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('CTRL_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frames,failures,pollChecks,moveChecks,cameraChecks,maxStep=0,0,0,0,0,0
local patternFrames=tonumber(os.getenv('CTRL_PATTERN_FRAMES'))
local patterns={ {},{right=true},{left=true},{up=true,right=true},{fire=true,left=true},
 {strafe=true,right=true},{strafe=true,left=true},{select=true,right=true},{},
 {select=true,up=true,left=true},{},{select=true,up=true},{} }
local cases={}
local schemes=os.getenv('CTRL_SCHEME')=='all' and {'nes','southpaw','snes','mixed'} or {os.getenv('CTRL_SCHEME')}
local onlySens,onlyZoom=tonumber(os.getenv('CTRL_SENS')),tonumber(os.getenv('CTRL_ZOOM'))
for _,scheme in ipairs(schemes) do for sensitivity=1,10 do for zoom=0,2 do
 if (onlySens==0 or onlySens==sensitivity) and (onlyZoom<0 or onlyZoom==zoom) then
  local counts={};for i=1,#patterns do counts[i]=0 end
  cases[#cases+1]={scheme=scheme,sens=sensitivity,zoom=zoom,patterns=counts}
 end
end end end
local caseFrames=24+#patterns*patternFrames
local current,initialized=-1,-1
local wire={{raw=0,ext=0,snes=false},{raw=0,ext=0,snes=false}}
local latched={wire[1],wire[2]}
local strobe=0
local serial={0,0}
local rejected,readBefore=false,{}
local fallbackChecks=0
local move,expected={},{ }
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 if failures<=40 then local f=assert(io.open(out..'/failures.log','ab'));f:write('frame '..frames..' case '..current..': '..why..'\n');f:close() end
end
local function state(frame)
 local elapsed=frame-start
 if elapsed<0 then return nil,0 end
 local index=elapsed//caseFrames+1
 if index>#cases then return nil,0 end
 local at=elapsed%caseFrames
 return cases[index],at<24 and 0 or ((at-24)//patternFrames+1),index,at
end
local function device(c,port)
 if c.scheme=='mixed' then return port==0,port==1 end
 return c.scheme=='snes',c.scheme=='southpaw'
end
local function encoded(c,port,pattern)
 local snes,southpaw=device(c,port);local raw,ext=0,0
 for name,bit in pairs({up=8,down=4,left=2,right=1,select=32}) do if pattern[name] then raw=raw|bit end end
 if pattern.fire then
  if snes then ext=ext|0x10 else raw=raw|(southpaw and 0x40 or 0x80) end
 end
 if pattern.strafe then raw=raw|((snes or southpaw) and 0x80 or 0x40) end
 return {raw=raw,ext=ext,snes=snes,southpaw=southpaw}
end
emu.addMemoryCallback(function() wr(sym.map_id,tonumber(os.getenv('CTRL_MAP'))) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 rejected=false
 for port=0,humans-1 do readBefore[port]={rd(sym.pad_held+port),rd(sym.pad_ext+port),rd(sym.snes_pad+port)} end
end,emu.callbackType.exec,sym.read_pads)
emu.addMemoryCallback(function()rejected=true end,emu.callbackType.exec,sym.read_pads_rejected)
emu.addMemoryCallback(function(_,value)
 if value&1~=0 then
  strobe=1
 elseif strobe~=0 then
  strobe=0;serial[1]=0;serial[2]=0
  -- A physical controller shifts a snapshot captured by the latch pulse.
  -- inputPolled may update the next buttons before this read has completed.
  latched={wire[1],wire[2]}
 end
end,emu.callbackType.write,0x4016)
for port=0,1 do
 emu.addMemoryCallback(function(_,value)
  local w=latched[port+1]
  if frames<start or not w.snes then return value end
  local n=serial[port+1];serial[port+1]=n+1
  local bit=n<8 and ((w.raw>>(7-n))&1) or (n<16 and ((w.ext>>(15-n))&1) or 1)
  return (value&0xFC)|(bit*2) -- NES Hub adapter serial data on D1
 end,emu.callbackType.read,0x4016+port)
end
emu.addMemoryCallback(function()
 if frames<start then return end
 local c,p,index,at=state(frames)
 if not c or at<28 then return end
 for port=0,humans-1 do
  local w=latched[port+1]
  if rejected then
   -- Bounded DMC retries deliberately retain the previous valid sample if
   -- the serial reads disagree. Verify that contract rather than requiring
   -- this rejected sample to equal the newly latched physical buttons.
   local old=readBefore[port]
   check(rd(sym.pad_held+port)==old[1] and rd(sym.pad_ext+port)==old[2] and rd(sym.snes_pad+port)==old[3],'rejected controller read changed the previous valid sample')
   fallbackChecks=fallbackChecks+1
  else
  check(rd(sym.pad_held+port)==w.raw,'port '..port..' controller byte '..rd(sym.pad_held+port)..' expected '..w.raw..' serial reads '..serial[port+1]..' disagrees with stable physical input')
  check(rd(sym.snes_pad+port)==(w.snes and 1 or 0),'port '..port..' controller type changed')
  if w.snes then check(rd(sym.pad_ext+port)==w.ext,'port '..port..' extension buttons '..rd(sym.pad_ext+port)..' expected '..w.ext..' changed') end
  end
  pollChecks=pollChecks+1
 end
end,emu.callbackType.exec,sym.look_sample)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 local c,p,index=state(frames);if not c then return end
 current=index
 wr(sym.gm_limit,255);wr(sym.gm_time,0);wr(sym.gm_time+1,0);wr(sym.gm_over,0)
 for actor=0,7 do wr(sym.a_score+actor,0) end -- keep a long control test in one match
 for port=0,humans-1 do
  local snes,southpaw=device(c,port)
  wr(sym.cfg_controls+2*port,(southpaw and 1 or 0)|((c.sens%2)*16))
  wr(sym.cfg_sens+2*port,port==0 and c.sens or (11-c.sens))
  wr(sym.a_flags+port,0xC8);wr(sym.a_hp+port,255);wr(sym.a_sh+port,255)
  if initialized~=index then
   wr(sym.a_w0+port,c.zoom==2 and 2 or 1);wr(sym.a_w1+port,0)
   wr(sym.a_mag0+port,c.zoom==2 and 4 or 12);wr(sym.a_res0+port,24)
   wr(sym.a_charge+port,0);wr(sym.a_cool+port,0);wr(sym.a_reload+port,0)
   wr(sym.a_zoom+port,c.zoom);wr(sym.a_carry+port,0)
  end
 end
 initialized=index
end,emu.callbackType.exec,sym.game_tick)
local sample={}
local lookChecks=0
emu.addMemoryCallback(function()
 if frames<start or rd(0xF7)==0 then return end
 for port=0,humans-1 do
  local pad=rd(sym.pad_held+port)
  local strafe=(rd(sym.snes_pad+port)~=0 or rd(sym.cfg_controls+2*port)&1~=0) and 128 or 64
  local direction=0
  if pad&32==0 and pad&strafe==0 and pad&3~=3 then direction=pad&2~=0 and -1 or (pad&1~=0 and 1 or 0) end
  local sensitivity=rd(sym.cfg_sens+2*port);if sensitivity==0 then sensitivity=3 end;sensitivity=math.min(sensitivity,10)
  local timer=rd(sym.a_tmr+port);local count=timer&31
  if timer&128==0 or (timer&64~=0)~=(direction<0) then count=0 end
  local rate=math.max(1,math.floor(sensitivity*({.4,.6,.8,1})[count//8+1]+.5))
  local zoom=rd(sym.a_zoom+port);local divisor=zoom==0 and 2 or (zoom==1 and 4 or 16)
  local angle=timer&128~=0 and (rd(sym.look_yaw_hi+port)*256+rd(sym.look_yaw_lo+port)) or (rd(sym.a_ang+port)*256+rd(sym.a_angf+port))
  local alive=rd(sym.a_flags+port)&0xC0==0xC0
  sample[port]={angle=angle,change=alive and direction*rate*256/divisor or 0,alive=alive,bank=rd(0xF6)}
 end
end,emu.callbackType.exec,sym.look_sample)
emu.addMemoryCallback(function()
 if frames<start then return end
 for port=0,humans-1 do
  local before=sample[port]
  if before then
   local angle=rd(sym.look_yaw_hi+port)*256+rd(sym.look_yaw_lo+port)
   if before.alive then
    local change=((angle-before.angle+32768)&65535)-32768
    check(change==before.change,'port '..port..' yaw changed outside the controller clock/ramp: '..change..' expected '..before.change)
    maxStep=math.max(maxStep,math.abs(change)/256);lookChecks=lookChecks+1
   end
   check(rd(0xF6)==before.bank,'NMI did not restore the interrupted program bank')
   sample[port]=nil
  end
 end
end,emu.callbackType.exec,sym.look_sample_done)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 local port=emu.getState()['cpu.x'];if port>=humans then return end
 move[port]=rd(sym.a_ang+port)*256+rd(sym.a_angf+port)
 local c,p=state(frames);if c and p>0 then c.patterns[p]=c.patterns[p]+1 end
end,emu.callbackType.exec,sym.do_move)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 local port=emu.getState()['cpu.x'];local before=move[port]
 if port>=humans or not before then return end
 local angle=rd(sym.a_ang+port)*256+rd(sym.a_angf+port)
 check(angle==before,'world tick applied human yaw a second time')
 moveChecks=moveChecks+1;move[port]=nil
end,emu.callbackType.exec,sym.do_weapons)
emu.addMemoryCallback(function(_,value)
 if frames<start then return end
 local actor=rd(sym.ov_cam)
 if actor<humans and rd(sym.a_flags+actor)&128~=0 then
  check(value==rd(sym.a_ang+actor),'living camera jumped away from its player')
  cameraChecks=cameraChecks+1
 end
end,emu.callbackType.write,sym.cam_ang)
emu.addEventCallback(function()
 local first,second={},{};local inputs={first,second}
 local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1;for c in e[3]:gmatch('.') do if c=='P' then port=2 else inputs[port][keys[c]]=true;port=1 end end
 end end
 local c,p=state(frames+1)
 if c then
  local pattern=p==0 and {fire=true} or patterns[p]
  for port=0,1 do
   wire[port+1]=encoded(c,port,pattern)
   local w=wire[port+1];local pad={}
   for key,bit in pairs({a=128,b=64,select=32,start=16,up=8,down=4,left=2,right=1}) do pad[key]=w.raw&bit~=0 end
   inputs[port+1]=pad
  end
 end
 emu.setInput(inputs[1],0,0);emu.setInput(inputs[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if frames>=start+#cases*caseFrames then
  local rows={}
  for _,c in ipairs(cases) do rows[#rows+1]=string.format('{"scheme":"%s","sens":%d,"zoom":%d,"patterns":[%s]}',c.scheme,c.sens,c.zoom,table.concat(c.patterns,',')) end
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"frames":%d,"failures":%d,"poll_checks":%d,"move_checks":%d,"camera_checks":%d,"max_angle_step":%.3f,"look_checks":%d,"fallback_checks":%d,"cases":[%s]}',frames,failures,pollChecks,moveChecks,cameraChecks,maxStep,lookChecks,fallbackChecks,table.concat(rows,',')));f:close();emu.stop(0)
 end
end,emu.eventType.endFrame)
