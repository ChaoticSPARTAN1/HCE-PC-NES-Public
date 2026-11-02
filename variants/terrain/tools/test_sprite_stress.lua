-- Copied from reviewed reference-main/test_sprite_stress.lua (main 7c1a66e).
local sym,events={},{}
for k,v in os.getenv('SPRITE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('SPRITE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,split=os.getenv('SPRITE_OUT'),tonumber(os.getenv('SPRITE_START')),os.getenv('SPRITE_SPLIT')=='1'
local frames,views,flips,checks,failures=0,0,0,0,0
local handoffs,replayed,deferred,protected,dmaBytes,crowded=0,0,0,0,0,0
local contendedPages,worldCells=0,0
local interruptReadBypasses=0
local isolationProbes=0
local replay=nil
local snapshots,states={},{}
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 checks=checks+1
 if ok then return end
 failures=failures+1
 if failures<=30 then
  local f=assert(io.open(out..'/failures.log','a'));f:write('frame '..frames..': '..why..'\n');f:close()
 end
end
local function live() return frames>=start and rd(sym.mode)==(split and 2 or 1) end
local function owned(page)
 return page==rd(sym.oam_page) or (rd(sym.job_ready)~=0 and page==rd(sym.job_oam))
     or (rd(sym.up_active)~=0 and page==rd(sym.up_oam))
end

-- Replay an IRQ completion between allocator observations, at each of three
-- boundaries and each page it could mistake for free. No live ownership bytes,
-- stack, PC, rendering, or interrupt masks are changed. Only allocator reads see
-- the replay. At the return store we check its answer against the latest model,
-- then substitute a genuinely free live page so failures cannot poison the soak.
local pagePairs={{2,3},{3,2},{5,2}}
emu.addMemoryCallback(function()
 if not live() or handoffs>=9 then return end
 local pair=pagePairs[handoffs//3+1]
 replay={display=pair[1],upload=pair[2],active=1,boundary=handoffs%3,flipped=false}
end,emu.callbackType.exec,sym.pick_oam_page)
for name,boundary in pairs({oam_page=0,job_ready=1,up_active=2,job_oam=-1,up_oam=-1}) do
 emu.addMemoryCallback(function(_,value)
  if not replay then return value end
  local pc=emu.getState()['cpu.pc']
  if pc<sym.pick_oam_page or pc>=sym.oam_pages then
   interruptReadBypasses=interruptReadBypasses+1
   return value
  end
  local r=replay
  if r.probe_only then
   check(false,'real interrupt read escaped allocator replay scope')
   return value -- a negative fixture test must not corrupt the live uploader
  end
  local before=r.display
  if boundary==r.boundary and not r.flipped and emu.getState()['cpu.a']==r.upload then
   r.display=r.upload;r.active=0;r.flipped=true;replayed=replayed+1
  end
  if name=='oam_page' then return before end -- IRQ after this read
  if name=='up_active' then return r.active end
  if name=='up_oam' then return r.upload end
  return 0 -- no queued job in these reachable states
 end,emu.callbackType.read,sym[name])
end
-- Hold synthetic replay state across one genuine NMI, without changing CPU,
-- stack, ownership bytes, or interrupt timing. Every handler read must bypass
-- the model. Clear the probe when execution resumes at the saved return PC.
emu.addMemoryCallback(function()
 if not live() or replay or isolationProbes~=0 then return end
 local sp=emu.getState()['cpu.sp']
 local resume=rd(0x100+((sp+2)&255))+256*rd(0x100+((sp+3)&255))
 local probe={probe_only=true,display=2,upload=3,active=1}
 replay=probe;isolationProbes=isolationProbes+1
 emu.addMemoryCallback(function()
  if replay==probe then replay=nil end
 end,emu.callbackType.exec,resume)
end,emu.callbackType.exec,sym.nmi)
emu.addMemoryCallback(function(_,value)
 if not live() then return value end
 if replay and not replay.probe_only then
  check(replay.flipped,'allocator never reached the requested handoff')
  check(value~=replay.display and (replay.active==0 or value~=replay.upload),
        'allocator returned an owned page at handoff '..handoffs..' page '..value)
  handoffs=handoffs+1;replay=nil
  for _,page in ipairs({2,3,5}) do if not owned(page) then return page end end
  error('no live free page after allocator replay')
 end
 check(not owned(value),'live allocator returned an owned page')
 return value
end,emu.callbackType.write,sym.oam_pg)

-- Every real write to a page in any published ownership state is forbidden,
-- regardless of whether that byte happens to keep the same value.
for _,page in ipairs({2,3,5}) do
 emu.addMemoryCallback(function(address,value)
  if live() and owned(page) then
   protected=protected+1;check(false,string.format('write to published OAM %04X',address))
  end
  return value
 end,emu.callbackType.write,page*256,page*256+255)
end
emu.addMemoryCallback(function(_,value)
 if not live() or value~=1 then return end
 local page=rd(sym.job_oam);local bytes={}
 for i=0,255 do bytes[i]=rd(page*256+i) end
 snapshots[page]=bytes
end,emu.callbackType.write,sym.job_ready)
emu.addMemoryCallback(function(_,page)
 if not live() or not snapshots[page] then return end
 for i=0,255 do
  check(rd(page*256+i)==snapshots[page][i],'DMA source changed since publication')
  dmaBytes=dmaBytes+1
 end
end,emu.callbackType.write,0x4014)
local lastFlipValue=rd(sym.flip_count)
emu.addMemoryCallback(function(_,value)
 -- INC has a dummy write of the old value on the 6502.
 if live() and value~=lastFlipValue then flips=flips+1 end
 lastFlipValue=value
end,emu.callbackType.write,sym.flip_count)
emu.addMemoryCallback(function(_,value)
 if live() and (frames-start)%120<70 then deferred=deferred+1;return 0 end
 return value
end,emu.callbackType.read,sym.irq_budget)

emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
local function position(prefix,i,x,y)
 wr(sym[prefix..'_xl']+i,x);wr(sym[prefix..'_xh']+i,x>>8)
 wr(sym[prefix..'_yl']+i,y);wr(sym[prefix..'_yh']+i,y>>8)
end
emu.addMemoryCallback(function()
 if not live() then return end
 local player=emu.getState()['cpu.x']
 if player==0 then views=views+1 end
 local phase=(views-1)%3
 local weapon=((views-1)//3+player*7)%10
 states[player*30+weapon*3+phase]=true
 -- Move the camera fractionally and turn while both independent guns animate.
 for p=0,(split and 1 or 0) do
  wr(sym.a_flags+p,0xD8);wr(sym.a_hp+p,255);wr(sym.a_sh+p,255)
  position('a',p,20*256+64+(views*13)%128,20*256+64+(views*7)%128)
  wr(sym.a_ang+p,(views%17-8)&255);wr(sym.a_angf+p,(views*37)&255)
  wr(sym.a_zoom+p,0);wr(sym.rad_on+p,0);wr(sym.a_carry+p,0)
 end
 wr(sym.a_w0+player,weapon);wr(sym.a_flash+player,phase==0 and 0 or (phase==1 and 3 or 2))
 wr(sym.a_walk+player,views%32);wr(sym.a_wpose+player,0);wr(sym.a_reload+player,0)
 wr(sym.a_cool+player,0);wr(sym.a_charge+player,0)
 for a=2,7 do
  wr(sym.a_flags+a,0x98);wr(sym.a_hp+a,255);wr(sym.a_sh+a,255);wr(sym.a_team+a,a%2)
  position('a',a,(22+a%3)*256+128,20*256+(a-4)*48+(views*11)%64)
  wr(sym.a_walk+a,views+a)
 end
 for i=0,11 do
  wr(sym.p_type+i,i%4==0 and 7 or i%7);wr(sym.p_life+i,16);wr(sym.p_tgt+i,0)
  position('p',i,(22+i%4)*256+128,20*256+(i-5)*24)
 end
 for i=0,47 do
  wr(sym.it_id+i,i%10);wr(sym.it_tmr+i,0)
  wr(sym.it_x+i,22+i%4);wr(sym.it_y+i,19+(i//4)%3)
 end
 for i=0,5 do wr(sym.corpse_age+i,30);wr(sym.corpse_owner+i,2+i|16|64) end
 crowded=crowded+1
end,emu.callbackType.exec,sym.view_one)

-- Measure actual emitted contention, not just the number of fixture objects.
-- This is deliberately not a promise that all world pixels survive the NES
-- eight-sprite limit: the contract under test is immutable frame ownership.
emu.addMemoryCallback(function()
 if not live() or rd(0xF6)~=2 then return end
 local base=rd(sym.oam_ptr+1)*256
 local lines={}
 local contention=false
 for offset=0,rd(sym.oam_i)-4,4 do
  local top=rd(base+offset)+1
  if top<224 then
   if rd(base+offset+1)>=129 then worldCells=worldCells+1 end
   for y=top,math.min(top+15,223) do
    lines[y]=(lines[y] or 0)+1
    if lines[y]>8 then contention=true end
   end
  end
 end
 if contention then contendedPages=contendedPages+1 end
end,emu.callbackType.exec,sym.oam_end)

emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1
  for c in e[3]:gmatch('.') do if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if views>=160 and flips>=80 and handoffs==9 then
  local n=0;for _ in pairs(states) do n=n+1 end
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"frames":%d,"views":%d,"flips":%d,"checks":%d,"failures":%d,"handoff_cases":%d,"replayed_flips":%d,"protected_writes":%d,"dma_bytes":%d,"deferred_reads":%d,"crowded_views":%d,"weapon_states":%d,"contended_pages":%d,"world_cells":%d,"interrupt_read_bypasses":%d,"isolation_probes":%d}',
   frames,views,flips,checks,failures,handoffs,replayed,protected,dmaBytes,deferred,crowded,n,contendedPages,worldCells,interruptReadBypasses,isolationProbes))
  f:close();emu.stop(0)
 end
 if frames>start+20000 then error('sprite ownership stress timed out') end
end,emu.eventType.endFrame)
