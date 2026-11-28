local out,start=os.getenv('PIPE_OUT'),tonumber(os.getenv('PIPE_START'))
local split=os.getenv('PIPE_SPLIT')=='1'
local pressure=os.getenv('PIPE_BACKPRESSURE')=='1'
local sym,events={},{}
for k,v in os.getenv('PIPE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('PIPE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frames,flips,rays,checks,failures,deferred,views=0,0,0,0,0,0,0
local queue,upload,visible=nil,nil,nil
local chrBytes=0
local handoffs=0
local romFile=assert(io.open(os.getenv('PIPE_ROM'),'rb'));local rom=romFile:read('*a');romFile:close()
local chrOffset=16+rom:byte(5)*16384
local headings={}
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 checks=checks+1
 if not ok then
  failures=failures+1
  if failures<=30 then local f=assert(io.open(out..'/failures.log','ab'));f:write('frame '..frames..': '..why..'\n');f:close() end
 end
end
local function bytes(base,count) local t={};for i=0,count-1 do t[i]=rd(base+i) end;return t end
local function compare(base,wanted,count,why) for i=0,count-1 do check(rd(base+i)==wanted[i],why..' byte '..i) end end
emu.addMemoryCallback(function()
 if frames<start then return end
 local sp=emu.getState()['cpu.sp']
 local ret=rd(0x100+((sp+2)&255))+256*rd(0x100+((sp+3)&255))
 if ret>=sym.irq_blank and ret<sym.irq_blank_end then
  handoffs=handoffs+1
  check((rd(0x100+((sp+1)&255))&4)==0,'delayed NMI will restore the old blanking interrupt mask')
 end
end,emu.callbackType.exec,sym.nmi)
emu.addMemoryCallback(function() wr(sym.map_id,tonumber(os.getenv('PIPE_MAP'))) end,emu.callbackType.exec,sym.start_match)
-- Defer only the renderer uploader; normal NMI, audio, input and scanline IRQs
-- continue. This exercises a queued frame waiting while the next one is drawn.
emu.addMemoryCallback(function(_,value)
 if pressure and frames>=start and (frames-start)%120<70 then deferred=deferred+1;return 0 end
 return value
end,emu.callbackType.read,sym.irq_budget)
emu.addMemoryCallback(function()
 if frames<start then return end
 local actor=emu.getState()['cpu.x']
 if actor>1 then return end
 if actor==0 then views=views+1 end
 wr(sym.a_w0+actor,(views+actor)%10);wr(sym.a_zoom+actor,(views//11)%2)
 wr(sym.a_ang+actor,(views*7+actor*101)&255);wr(sym.a_angf+actor,(views*73)&255)
 wr(sym.rad_on+actor,0);wr(sym.a_carry+actor,0)
 wr(sym.a_flags+actor,0xC8);wr(sym.a_hp+actor,255);wr(sym.a_sh+actor,255)
end,emu.callbackType.exec,sym.view_one)
local expected=0
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=0 then return end
 local angle=rd(sym.cam_ang);headings[angle]=true
 local actor=rd(sym.ov_cam)
 check(angle==rd(sym.a_ang+actor) and rd(sym.cam_frac)==rd(sym.a_angf+actor),'rendered camera differs from its living player')
 local camera=angle*4+rd(sym.cam_frac)//64
 check(rd(sym.cam10)+256*rd(sym.cam10+1)==camera,'camera-to-ray angle changed')
 local table=rd(sym.cam_zoom)==0 and sym.ray_off0 or (rd(sym.cam_zoom)==1 and sym.ray_off1 or sym.ray_off2)
 local offset=rd(table+rd(sym.ray_i));if offset>=128 then offset=offset-256 end
 expected=(camera+offset)&1023
 rays=rays+1
end,emu.callbackType.exec,sym.cast_one)
for name,quadrant in pairs({dda_pp=0,dda_np=1,dda_nn=2,dda_pn=3}) do
 emu.addMemoryCallback(function()
  if frames<start or rd(0xF6)~=0 then return end
  check(rd(sym.ang)+256*rd(sym.ang_hi)==expected,'ray direction is not camera plus column offset')
  -- Integer direction tables round tiny axis components to zero, whose sign
  -- does not affect a ray. Check both nonzero components independently.
  local a=expected*2*math.pi/1024;local cx,cy=math.cos(a),math.sin(a)
  local xneg=quadrant==1 or quadrant==2;local yneg=quadrant>=2
  check(math.abs(cx)<1/127 or xneg==(cx<0),'DDA chose the opposite x direction')
  check(math.abs(cy)<1/127 or yneg==(cy<0),'DDA chose the opposite y direction')
 end,emu.callbackType.exec,sym[name])
end
emu.addMemoryCallback(function(_,value)
 if frames<start or value~=1 then return end
 check(queue==nil,'new frame overwrote the pending queue entry')
 local buffer=rd(sym.job_buf)
 queue={buffer=buffer,stage=bytes(0x6000+buffer*1024,1024),chr=bytes(sym.job_chr,8),sp=bytes(sym.job_sp,2),oam=rd(sym.job_oam)}
end,emu.callbackType.write,sym.job_ready)
emu.addMemoryCallback(function(_,value)
 if frames<start or value~=1 then return end
 if not queue then return end -- a pre-fixture frame can already be in flight
 upload=queue;queue=nil
 check(rd(sym.up_buf)==upload.buffer and rd(sym.up_oam)==upload.oam,'uploader took the wrong completed frame')
 compare(sym.job_chr_latch,upload.chr,8,'queued weapon/CHR changed before upload')
 compare(sym.job_sp_latch,upload.sp,2,'queued world/CHR changed before upload')
end,emu.callbackType.write,sym.up_active)
emu.addMemoryCallback(function()
 if frames<start or not upload then return end
 local nt=0x2000+rd(sym.front_nt)*1024
 for view=0,(split and 1 or 0) do
  local height=split and 12 or 20;local half=height//2
  for y=0,height-1 do
   local sy=(y<half and y or (height+half-1-y))+(view*12)
   local row=(split and (view==0 and 2 or 16) or 4)+y
   for x=2,29 do
    local actual=emu.read(nt+row*32+x,emu.memType.nesPpuDebug)
    check(actual==upload.stage[x*32+sy],'displayed background belongs to a different camera frame')
   end
  end
 end
 compare(sym.disp_chr,upload.chr,8,'displayed weapon page belongs to another frame')
 compare(sym.disp_sp,upload.sp,2,'displayed world page belongs to another frame')
 check(rd(sym.oam_page)==upload.oam,'displayed OAM belongs to another frame')
 flips=flips+1;visible=upload;upload=nil
end,emu.callbackType.write,sym.flip_count)
local function pattern_page(slot)
 if frames<start or not visible then return end
 for bank=0,1 do
  local page=visible.chr[slot+bank]
  -- Single-view slot 5 is always the pickup page at this point. Slot 6 is
  -- only a later R3-switch page and does not affect this comparison.
  for i=0,1023 do
   local actual=emu.read(0x1000+bank*1024+i,emu.memType.nesPpuDebug)
   check(actual==rom:byte(chrOffset+page*1024+i+1),'PPU fetched weapon/pickup tiles from another frame')
   chrBytes=chrBytes+1
  end
 end
end
if split then
 emu.addMemoryCallback(function() pattern_page(4) end,emu.callbackType.exec,sym.irq_d_font)
 emu.addMemoryCallback(function() pattern_page(6) end,emu.callbackType.exec,sym.irq_d_hud)
else
 emu.addMemoryCallback(function() pattern_page(4) end,emu.callbackType.exec,sym.irq_s_r3)
end
emu.addEventCallback(function()
 local p,q={},{};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local pad=p;for c in e[3]:gmatch('.') do if c=='P' then pad=q else pad[keys[c]]=true;pad=p end end
 end end
 if frames>=start then p.a=true;q.a=split end
 emu.setInput(p,0,0);emu.setInput(q,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if views>=256 and flips>=50 then
  local n=0;for _,_ in pairs(headings) do n=n+1 end
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"frames":%d,"views":%d,"flips":%d,"rays":%d,"checks":%d,"failures":%d,"headings":%d,"deferred_reads":%d,"chr_bytes":%d,"interrupt_handoffs":%d}',frames,views,flips,rays,checks,failures,n,deferred,chrBytes,handoffs));f:close();emu.stop(0)
 end
 if frames>start+20000 then error('frame pipeline timed out') end
end,emu.eventType.endFrame)
