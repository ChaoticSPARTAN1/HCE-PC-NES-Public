local sym,events={},{}
for k,v in os.getenv('MOVE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('MOVE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start=os.getenv('MOVE_OUT'),tonumber(os.getenv('MOVE_START'))
local frames,ticks,failures,samples,deferred,resets=0,0,0,0,0,0
local labels={'neutral','right-fast','neutral','right-delayed','neutral','left-fast','neutral','left-delayed','strafe','zoom-right','neutral','zoom-left','release','respawn'}
local phases={};for i,name in ipairs(labels) do phases[i]={name=name,samples=0,yaw=0,flips=0,ticks=0} end
local before=nil
local killed=false
local previousFlip=nil
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function phase() return (frames-start)//240+1 end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 if failures<=30 then local f=assert(io.open(out..'/trace.txt','ab'));f:write('frame '..frames..' '..why..'\n');f:close() end
end
emu.addMemoryCallback(function() wr(sym.map_id,tonumber(os.getenv('MOVE_MAP'))) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function(_,value)
 local p=phase()
 -- Fully stall only the two delay phases. Partial windows compared different
 -- view costs and did not reliably produce a slower display in native terrain.
 -- Facing/output assertions are unchanged; this is a stronger lag fixture.
 if p==4 or p==8 then deferred=deferred+1;return 0 end
 return value
end,emu.callbackType.read,sym.irq_budget)
emu.addMemoryCallback(function()
 local p=phase();if p<1 or p>#phases or rd(0xF6)~=1 then return end
 ticks=ticks+1;phases[p].ticks=phases[p].ticks+1
 wr(sym.gm_limit,255);wr(sym.gm_over,0);wr(sym.gm_time,0);wr(sym.gm_time+1,0)
 for i=0,7 do wr(sym.a_score+i,0) end
 wr(sym.cfg_controls,0);wr(sym.cfg_sens,3);wr(sym.aw_on,0)
 wr(sym.a_hp,255);wr(sym.a_sh,255);wr(sym.a_carry,0)
 wr(sym.a_w0,2);wr(sym.a_mag0,4);wr(sym.a_zoom,(p==10 or p==12) and 2 or 0)
 if p==14 and not killed then
  killed=true;wr(sym.a_flags,0x48);wr(sym.a_resp,1)
 end
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 local p=phase();if p<1 or p>#phases or rd(0xF7)==0 then return end
 local alive=rd(sym.a_flags)&0xC0==0xC0
 local timer=rd(sym.a_tmr);local pad=rd(sym.pad_held)
 local direction=pad&0x60==0 and (pad&3==1 and 1 or (pad&3==2 and -1 or 0)) or 0
 local count=timer&31
 if timer&128==0 or (timer&64~=0)~=(direction<0) then count=0 end
 local rate=({1,2,2,3})[count//8+1]
 local zoom=rd(sym.a_zoom);local divisor=zoom==0 and 2 or (zoom==1 and 4 or 16)
 local yaw=rd(sym.look_yaw_hi)*256+rd(sym.look_yaw_lo)
 if alive and timer&128==0 then
  yaw=rd(sym.a_ang)*256+rd(sym.a_angf)
  if killed then resets=resets+1 end
 end
 before={phase=p,yaw=yaw,change=alive and direction*rate*256/divisor or 0,alive=alive}
end,emu.callbackType.exec,sym.look_sample)
emu.addMemoryCallback(function()
 if not before then return end
 if before.alive then
  local yaw=rd(sym.look_yaw_hi)*256+rd(sym.look_yaw_lo)
  local delta=((yaw-before.yaw+32768)&65535)-32768
  check(delta==before.change,'yaw delta '..delta..' expected '..before.change)
  local row=phases[before.phase];row.samples=row.samples+1;row.yaw=row.yaw+delta/256
  samples=samples+1
 end
 before=nil
end,emu.callbackType.exec,sym.look_sample_done)
emu.addEventCallback(function()
 local input={};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then for c in e[3]:gmatch('.') do input[keys[c]]=true end end end
 local p=(frames+1-start)//240+1
 if p>=1 and p<=#phases then
  input={}
  if p==2 or p==4 or p==9 or p==10 then input.right=true end
  if p==6 or p==8 or p==12 then input.left=true end
  if p==9 then input.b=true end
 end
 emu.setInput(input,0,0);emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 local p=phase()
 if p>=1 and p<=#phases then
  local flip=rd(sym.flip_count)
  if previousFlip and flip~=previousFlip then phases[p].flips=phases[p].flips+1 end
  previousFlip=flip
 end
 if frames>=start+#phases*240 then
  local rows={}
  for _,row in ipairs(phases) do rows[#rows+1]=string.format('{"name":"%s","samples":%d,"yaw_units":%.5f,"flips":%d,"ticks":%d}',row.name,row.samples,row.yaw,row.flips,row.ticks) end
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"ticks":%d,"failures":%d,"frames":%d,"look_samples":%d,"delayed_reads":%d,"respawn_resets":%d,"phases":[%s]}',ticks,failures,frames,samples,deferred,resets,table.concat(rows,',')));f:close();emu.stop(0)
 end
end,emu.eventType.endFrame)
