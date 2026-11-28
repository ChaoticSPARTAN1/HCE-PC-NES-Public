local out,start=os.getenv('PICKUP_OUT'),tonumber(os.getenv('PICKUP_START'))
local split=os.getenv('PICKUP_SPLIT')=='1'
local sym,events={},{}
for k,v in os.getenv('PICKUP_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('PICKUP_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frames,draws=0,0
local pose,rows,first={},{},nil
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function row()
 local viewer=rd(sym.ov_cam);local n=pose[viewer]
 if not n or n>=200 then return nil end
 local key=n*2+viewer
 if not rows[key] then rows[key]={viewer=viewer,weapon=n//20,pickup=(n%20)//2,fire=n%2,attempts=0,chr=0,emit=0,visible=0} end
 return rows[key]
end
emu.addMemoryCallback(function() wr(sym.map_id,0) end,emu.callbackType.exec,sym.start_match)
local function gun()
 if frames<start then return end
 local viewer=rd(sym.ov_cam)
 if viewer==0 then draws=draws+1 end
 local n=math.max(0,(draws-5)//2);pose[viewer]=n
 wr(sym.a_w0+viewer,math.min(9,n//20));wr(sym.a_flash+viewer,n%2==1 and 3 or 0)
 wr(sym.a_wpose+viewer,0);wr(sym.a_reload+viewer,0);wr(sym.a_cool+viewer,0);wr(sym.a_charge+viewer,0)
 wr(sym.a_carry+viewer,0);wr(sym.a_zoom+viewer,0);wr(sym.a_walk+viewer,0);wr(sym.rad_on+viewer,0)
end
emu.addMemoryCallback(function() if rd(0xF6)==15 then gun() end end,emu.callbackType.exec,sym.fp_draw_s)
emu.addMemoryCallback(function() if rd(0xF6)==32 then gun() end end,emu.callbackType.exec,sym.fp_draw_d)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=2 then return end
 for i=(split and 2 or 1),7 do wr(sym.a_flags+i,0) end
 for i=0,11 do wr(sym.p_type+i,255) end
 for i=0,47 do wr(sym.it_id+i,255) end
 local n=pose[rd(sym.ov_cam)] or 0
 -- The split viewport crops more ground vertically; use an in-view floor point.
 wr(sym.it_id,(n%20)//2);wr(sym.it_tmr,0);wr(sym.it_x,split and 24 or 22);wr(sym.it_y,20)
end,emu.callbackType.exec,sym.collect)
emu.addMemoryCallback(function()
 if rd(0xF6)==2 and emu.getState()['cpu.y']==0 then local r=row();if r then r.attempts=r.attempts+1 end end
end,emu.callbackType.exec,sym.item)
emu.addMemoryCallback(function() if rd(0xF6)==2 then local r=row();if r then r.chr=r.chr+1 end end end,emu.callbackType.exec,sym.ir)
emu.addMemoryCallback(function() if rd(0xF6)==2 then local r=row();if r then r.emit=r.emit+1;first=rd(sym.oam_i) end end end,emu.callbackType.exec,sym.pput)
emu.addMemoryCallback(function()
 if rd(0xF6)~=2 or not first then return end
 local r=row();local base=rd(sym.oam_ptr)+256*rd(sym.oam_ptr+1)
 if r then for i=first,rd(sym.oam_i)-4,4 do if rd(base+i)~=255 then r.visible=r.visible+1 end end end
 first=nil
end,emu.callbackType.exec,sym.od)
emu.addEventCallback(function()
 local p,q={},{};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local pad=p;for c in e[3]:gmatch('.') do if c=='P' then pad=q else pad[keys[c]]=true;pad=p end end
 end end
 emu.setInput(p,0,0);emu.setInput(q,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if frames==start-25 then for y=12,40 do for x=12,40 do wr(0x6800+y*64+x,0) end end end
 if frames>=start-25 then for viewer=0,(split and 1 or 0) do
  wr(sym.a_flags+viewer,0xC8);wr(sym.a_hp+viewer,255);wr(sym.a_sh+viewer,255)
  wr(sym.a_xl+viewer,128);wr(sym.a_yl+viewer,128);wr(sym.a_xh+viewer,20);wr(sym.a_yh+viewer,20);wr(sym.a_ang+viewer,0)
 end end
 if draws>406 then
  local cases={}
  for n=0,199 do for viewer=0,(split and 1 or 0) do
   local r=rows[n*2+viewer] or {viewer=viewer,weapon=n//20,pickup=(n%20)//2,fire=n%2,attempts=0,chr=0,emit=0,visible=0}
   cases[#cases+1]=string.format('{"viewer":%d,"weapon":%d,"pickup":%d,"fire":%d,"attempts":%d,"chr_rejections":%d,"emit_calls":%d,"visible_cells":%d}',r.viewer,r.weapon,r.pickup,r.fire,r.attempts,r.chr,r.emit,r.visible)
  end end
  local f=assert(io.open(out..'/result.json','w'));f:write(string.format('{"frames":%d,"views":%d,"cases":[%s]}',frames,draws,table.concat(cases,',')));f:close();emu.stop(0)
 end
 if frames>start+20000 then error('pickup views timed out') end
end,emu.eventType.endFrame)
