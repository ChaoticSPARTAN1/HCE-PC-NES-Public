-- Runtime placement is the only simulation shortcut: real weapon inputs spawn
-- projectiles; contact/fuses, splash, damage timers, render and audio run on CPU.
local sym,events={},{}
for k,v in os.getenv('FEEDBACK_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('FEEDBACK_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,split=os.getenv('FEEDBACK_OUT'),tonumber(os.getenv('FEEDBACK_START')),os.getenv('FEEDBACK_SPLIT')=='1'
local frames,index,step,failures=0,-1,0,0
local case,packet,pending=nil,nil,nil
local pages,records={},{}
local lastPage,lastFlip,stable=-1,-1,0
local select,physical,dmc,regs=0,0,nil,{}
local file=assert(io.open(os.getenv('FEEDBACK_ROM'),'rb'));local rom=file:read('*a');file:close()
local measurements=assert(io.open(out..'/measurements.jsonl','w'))
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function pp(a) return emu.read(a,emu.memType.nesPpuDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function word(a) return rd(a)+256*rd(a+1) end
local function live() return frames>=start and rd(sym.mode)==(split and 2 or 1) end
local function check(ok,why)
 if ok then return end;failures=failures+1
 if failures<=80 then local f=assert(io.open(out..'/failures.log','a'));f:write(string.format('case%d step%d frame%d: %s\n',index,step,frames,why));f:close() end
end
local function pos(prefix,i,x,y)
 wr(sym[prefix..'_xl']+i,x);wr(sym[prefix..'_xh']+i,x>>8)
 wr(sym[prefix..'_yl']+i,y);wr(sym[prefix..'_yh']+i,y>>8)
end
local function positions()
 for p=0,(split and 1 or 0) do
  pos('a',p,20*256+128,20*256+128);wr(sym.a_ang+p,0);wr(sym.a_angf+p,0)
 end
 -- Once contact has triggered, park the contact dummy outside this view to
 -- isolate the separate area victim (the stress gate covers crowded OAM).
 pos('a',2,case.event>=0 and 10*256 or (20+case.distance)*256+128,case.event>=0 and 10*256 or 20*256+64)
 pos('a',3,(20+case.distance)*256+128+(case.offset or 0),20*256+224)
end
local function init()
 case={id=index,kind=index//4,distance=(index%4)//2==0 and 4 or 12,shield=index%2,
       event=-1,eventStep=-1,audio=0,bytes=0,spawns=0,damage=0,views={}}
 records[#records+1]=case;step=0
 for y=12,40 do for x=12,40 do wr(0x6800+y*64+x,0) end end
 for i=0,7 do
  wr(sym.a_flags+i,(i==0 or (split and i==1) or i==2 or i==3) and 0x88 or 0)
  wr(sym.a_hp+i,255);wr(sym.a_sh+i,i==3 and (case.shield==1 and 255 or 0) or 255)
  wr(sym.a_team+i,1);wr(sym.a_needles+i,0);wr(sym.a_shdelay+i,255)
  for _,n in ipairs({'a_inp','a_turn','a_strafe','a_hurt','a_cool','a_reload','a_wpose','a_charge','a_carry','a_zoom','a_flash','a_walk'}) do wr(sym[n]+i,0) end
  wr(sym.a_w0+i,i==0 and (case.kind==0 and 3 or (case.kind==3 and 7 or 0)) or 1)
  wr(sym.a_w1+i,255);wr(sym.a_mag0+i,100);wr(sym.a_res0+i,0)
 end
 wr(sym.a_frag,2);wr(sym.a_plas,2);wr(sym.a_gsel,case.kind==2 and 1 or 0)
 wr(sym.aw_on,0);wr(sym.gm_over,0);wr(sym.gm_teams,0)
 for p=0,1 do wr(sym.rad_on+p,0) end
 for i=0,11 do wr(sym.p_type+i,255) end
 for i=0,47 do wr(sym.it_id+i,255);wr(sym.it_tmr+i,0) end
 positions()
end
local function finish()
 check(case.event>=0,'no real explosion event')
 check(case.spawns>0,'no real projectile spawn')
 check(case.damage>0,'area victim took no damage')
 check(case.damage==(case.kind==0 and 127 or (case.kind==3 and 70 or 120)),'controlled area damage changed')
 check(case.audio>0 and case.bytes>0,'explosion sample did not reach APU with ROM bytes')
 for p=0,(split and 1 or 0) do
  local v=case.views[p]
  check(v and v.blast>0,'no displayed eligible blast P'..p)
  check(v and v.spark>0,'no displayed eligible area-victim spark P'..p)
  if v then
   check(v.firstSpark-case.event<=60,'impact arrived too late P'..p)
   check(v.lastSpark-case.event<=90,'impact persisted too long P'..p)
   local minWidth=case.kind==0 and 32 or 16
   check(v.width>=minWidth,'blast not recognizable at distance P'..p)
   measurements:write(string.format('{"case":%d,"kind":%d,"distance":%d,"shield":%d,"player":%d,"damage":%d,"audio_starts":%d,"sample_bytes":%d,"blast_cells":%d,"blast_width":%d,"blast_height":%d,"eligible_blast_pixels":%d,"eligible_spark_pixels":%d,"spark_latency_frames":%d,"last_spark_frames":%d}\n',
    index,case.kind,case.distance,case.shield,p,case.damage,case.audio,case.bytes,v.blast,v.width,v.height,v.blastPixels,v.spark,v.firstSpark-case.event,v.lastSpark-case.event));measurements:write(string.format('{"palette":[%d,%d,%d]}\n',v.palette1 or -1,v.palette2 or -1,v.palette3 or -1));measurements:flush()
  end
 end
 if case.kind==1 then
  local rocket=records[index-3]
  for p=0,(split and 1 or 0) do if case.views[p] and rocket.views[p] then
   check(case.views[p].width<rocket.views[p].width,'frag not smaller than corresponding rocket')
  end end
 end
end
emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if live() and case and case.kind==0 then
  -- Rockets saturate at 255 damage. Put the separate area victim in the
  -- outer annulus so both shielded and exposed survivors can report impact.
  local offset=(emu.getState()['cpu.a']*3//4)*16
  case.offset=case.distance==4 and offset or -offset
  pos('a',3,(20+case.distance)*256+128+case.offset,20*256+224)
 end
end,emu.callbackType.exec,sym.splash_at)
emu.addMemoryCallback(function()
 if live() and case and index<4 then
  local actor=emu.getState()['cpu.x']
  measurements:write(string.format('{"damage_case":%d,"step":%d,"actor":%d,"amount":%d,"src":%d,"flags":%d,"hp":%d,"shield":%d}\n',index,step,actor,rd(sym.dmg_amt),rd(sym.dmg_src),rd(sym.dmg_flags),rd(sym.a_hp+actor),rd(sym.a_sh+actor)));measurements:flush()
 end
end,emu.callbackType.exec,sym.damage)
emu.addMemoryCallback(function()
 if not live() or rd(0xF6)~=1 then return end
 if index<0 then index=0;init()
 elseif (case.eventStep>=0 and step>case.eventStep+55) or step>220 then
  finish();index=index+1
  if index==16 then
   local f=assert(io.open(out..'/result.json','w'));f:write(string.format('{"cases":16,"failures":%d,"frames":%d}',failures,frames));f:close();measurements:close();emu.stop(0);return
  end
  init()
 end
 step=step+1;positions()
 for i=0,7 do wr(sym.a_inp+i,0);wr(sym.a_turn+i,0);wr(sym.a_strafe+i,0) end
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 if not live() or not case or rd(0xF6)~=1 then return end
 local actor=emu.getState()['cpu.x'];local input=0
 if actor==0 and case.event<0 then
  if case.kind==3 or step==1 then input=(case.kind==1 or case.kind==2) and 0x20 or 0x80 end
 end
 wr(sym.a_inp+actor,input)
end,emu.callbackType.exec,sym.do_weapons)
emu.addMemoryCallback(function()
 if not live() or not case or rd(0xF6)~=13 then return end
 for i=0,11 do
  local kind=rd(sym.p_type+i)
  if kind~=255 and kind~=7 then
   -- Relocate only live spawned projectiles; never seed an explosion/damage/hurt.
   -- Frags retain their full original fuse; plasma contact starts its real fuse.
   if case.kind~=2 or rd(sym.p_tgt+i)==255 then
    pos('p',i,(20+case.distance)*256+128,20*256+64)
    wr(sym.p_vx+i,0);wr(sym.p_vy+i,0)
   end
  end
 end
end,emu.callbackType.exec,sym.proj_update)
emu.addMemoryCallback(function(_,v)
 if not live() or not case then return end
 if v~=255 and v~=7 then case.spawns=case.spawns+1 end
 if v==7 and case.event<0 then case.event=frames;case.eventStep=step end
end,emu.callbackType.write,sym.p_type,sym.p_type+11)
emu.addMemoryCallback(function()
 if not live() or not case then return end
 positions()
 case.damage=math.max(case.damage,255-rd(sym.a_hp+3)+(case.shield==1 and (255-rd(sym.a_sh+3)) or 0))
end,emu.callbackType.exec,sym.view_one)
-- Correlate actual sample admission/registers/bank/bytes with this case's event.
emu.addMemoryCallback(function(_,v) select=v end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,v) if select&7==6 then physical=v end end,emu.callbackType.write,0x8001)
emu.addMemoryCallback(function() dmc=emu.getState()['cpu.a'] end,emu.callbackType.exec,sym.start_dmc)
for _,a in ipairs({0x4010,0x4012,0x4013}) do emu.addMemoryCallback(function(_,v) regs[a]=v end,emu.callbackType.write,a) end
emu.addMemoryCallback(function(_,v)
 if not live() or not case or case.event<0 or not dmc or v&16==0 then return end
 local wanted=case.kind==2 and sym.DMC_PLASMA_EXPL or (case.kind==3 and sym.DMC_NEEDLER_EXPL or sym.DMC_FRAG_EXPL)
 if dmc~=wanted then return end
 local bank=rd(sym.audio_bank_map+rd(sym.RES_DMC_BANK+dmc));local address=rd(sym.RES_DMC_ADDR+dmc);local length=rd(sym.RES_DMC_LEN+dmc)
 check(frames-case.event<=12,'explosion audio too late')
 check(physical==bank and regs[0x4010]==rd(sym.RES_DMC_RATE+dmc) and regs[0x4012]==address and regs[0x4013]==length,'wrong DMC bank/registers')
 check(0xC000+address*64+length*16+1<=0xE000,'DMC window overflow')
 for i=0,length*16 do check(rd(0xC000+address*64+i)==rom:byte(17+bank*8192+address*64+i),'wrong sample byte');case.bytes=case.bytes+1 end
 case.audio=case.audio+1
end,emu.callbackType.write,0x4015)
-- Trace emitted ranges, then match cells against *displayed* hardware OAM. No
-- assumption that being written to an allocated page makes a sprite visible.
-- Decode linked source metasprites/CHR/palettes, independently of PPU state.
local function source_byte(address)
 return rom:byte(1+sym.ROM_SPRITE_OFFSET+address-sym.ROM_SPRITE_START)
end
local function source_word(address) return source_byte(address)+256*source_byte(address+1) end
local function signed(v) return v>=128 and v-256 or v end
local function source_cells(pointer,x,y)
 local cells={}
 for n=0,source_byte(pointer)-1 do
  local a=pointer+1+n*4
  cells[#cells+1]={top=y+signed(source_byte(a)),tile=source_byte(a+1),attr=source_byte(a+2),x=x+signed(source_byte(a+3))}
 end
 return cells
end
local function source_palette(palette,ink) return rom:byte(1+sym.ROM_PALETTE+palette*4+ink) end
local function close()
 if pending and packet then
  pending.count=(rd(sym.oam_i)-pending.first)//4
  pending.cells={}
  local base=rd(sym.oam_ptr+1)*256
  for offset=pending.first,rd(sym.oam_i)-4,4 do
   pending.cells[#pending.cells+1]={top=rd(base+offset)+1,tile=rd(base+offset+1),attr=rd(base+offset+2),x=rd(base+offset+3)}
  end
  if pending.kind=='spark' then
   packet.case.attempts=packet.case.attempts or {}
   local key=pending.player
   if not packet.case.attempts[key] then
    packet.case.attempts[key]=true
    measurements:write(string.format('{"spark_attempt_case":%d,"player":%d,"step":%d,"anchor":[%d,%d],"first":%d,"count":%d,"offset":%d}\n',packet.case.id,key,step,pending.x,pending.y,pending.first,pending.count,packet.case.offset or 0));measurements:flush()
   end
  end
  if pending.count>0 then packet.groups[#packet.groups+1]=pending end
 end
 pending=nil
end
emu.addMemoryCallback(function()
 if not live() or not case or rd(0xF6)~=2 then return end
 packet={case=case,groups={},bodies={}};pending=nil
end,emu.callbackType.exec,sym.oam_begin)
for _,name in ipairs({'draw_ent','tracker_dots','oam_next_view','oam_end'}) do
 emu.addMemoryCallback(function()
  if not live() or rd(0xF6)~=2 then return end
  close()
  if name=='oam_end' then pages[rd(sym.oam_ptr+1)]=packet end
 end,emu.callbackType.exec,sym[name])
end
emu.addMemoryCallback(function()
 if not live() or not packet or rd(0xF6)~=2 then return end
 close();local pointer=word(sym.ptr1);local kind=nil
 if pointer==sym.muzzle_flash_world and rd(sym.zap_actor)==3 then kind='spark' end
 for i=0,2 do if pointer==word(sym.explosion_table+i*2) then kind='blast' end end
 if kind then pending={kind=kind,player=rd(sym.ov_cam),first=rd(sym.oam_i),x=word(sym.ax),y=word(sym.ay),pointer=pointer} end
 if rd(sym.zap_actor)==3 then
  for i=0,sym.ACTOR_SIZE_COUNT*3-1 do
   if pointer==source_word(sym.actor_frame_table+i*2) then
    packet.bodies[rd(sym.ov_cam)]=source_cells(pointer,word(sym.ax),word(sym.ay))
   end
  end
 end
end,emu.callbackType.exec,sym.emit)
local function colour(s,x,y,source)
 if x<0 or x>=8 or y<0 or y>=16 then return 0 end
 local row=s.attr&128~=0 and 15-y or y
 local col=s.attr&64~=0 and x or 7-x
 local tile=(s.tile&254)+(row//8);local base=(s.tile&1)*4096+tile*16+row%8
 local bit=1<<col
 if source then
  assert(s.tile>=128,'source oracle expects actor or FX slot')
  local page=s.tile<192 and sym.ACTOR_PAGE or sym.FX_PAGE
  local offset=16+rom:byte(5)*16384+page*1024+(tile&63)*16+row%8
  return (rom:byte(1+offset)&bit~=0 and 1 or 0)+(rom:byte(9+offset)&bit~=0 and 2 or 0)
 end
 return (pp(base)&bit~=0 and 1 or 0)+(pp(base+8)&bit~=0 and 2 or 0)
end
local function on_body(packet,p,x,y)
 for _,s in ipairs(packet.bodies[p] or {}) do
  if colour(s,x-s.x,y-s.top,true)~=0 then return true end
 end
 return false
end
local function sample(packet)
 local cells={}
 for i=0,63 do
  cells[i]={top=emu.read(i*4,emu.memType.nesSpriteRam)+1,tile=emu.read(i*4+1,emu.memType.nesSpriteRam),attr=emu.read(i*4+2,emu.memType.nesSpriteRam),x=emu.read(i*4+3,emu.memType.nesSpriteRam)}
 end
 for _,g in ipairs(packet.groups) do
  local c=packet.case;local p=g.player
  if not c.views[p] then c.views[p]={blast=0,spark=0,width=0,height=0,blastPixels=0,firstSpark=999999,lastSpark=0} end
  local v=c.views[p];local pixels,count,blocked,occluded=0,0,0,0;local points={};local onVictim=0;local blockers={};local x0,y0,x1,y1=256,256,0,0
  local top=split and (p==0 and 16 or 128) or 32
  local bottom=split and (p==0 and 108 or 224) or 192
  for _,s in ipairs(g.cells) do
   local i=nil
   for j=0,63 do local actual=cells[j]
    if actual.top==s.top and actual.tile==s.tile and actual.attr==s.attr and actual.x==s.x then i=j;break end
   end
   local sourceMatch=false
    for _,intended in ipairs(source_cells(g.pointer,g.x,g.y)) do
     if intended.top==s.top and intended.x==s.x and intended.tile==s.tile and intended.attr&0xFC==s.attr&0xFC then sourceMatch=true;break end
    end
    check(sourceMatch,'FX cell differs from linked source metasprite')
    check(i~=nil,'emitted FX missing from displayed hardware OAM')
   if i==nil then return end
   check(s.top>=top and s.top+16<bottom,'FX crosses viewport boundary')
   check(math.abs(s.x-g.x)<=32 and math.abs(s.top-g.y)<=32,'FX detached from projected anchor')
   local palette=s.attr&3
   if g.kind=='spark' then
    check(palette==(c.shield==1 and 3 or 2),'area impact colour wrong for shield/body on blue-team victim')
   elseif c.kind==2 then check(palette==3,'plasma blast not blue')
   else check(palette==2,'warm blast not warm') end
   -- Record installed ramp colours, not just the OAM palette selector.
   v.palette1=pp(0x3F10+palette*4+1);v.palette2=pp(0x3F10+palette*4+2);v.palette3=pp(0x3F10+palette*4+3)
   x0=math.min(x0,s.x);x1=math.max(x1,s.x+8);y0=math.min(y0,s.top);y1=math.max(y1,s.top+16)
   for y=0,15 do
    local earlier={}
    for j=0,i-1 do if s.top+y>=cells[j].top and s.top+y<cells[j].top+16 then earlier[#earlier+1]=j end end
    for x=0,7 do
     local ink=colour(s,x,y,true)
      check(ink==colour(s,x,y),'installed FX pattern differs from linked ROM art')
      if ink~=0 then check(pp(0x3F10+palette*4+ink)==source_palette(palette,ink),'installed FX palette differs from linked ROM palette') end
     if ink~=0 and source_palette(palette,ink)~=source_palette(0,0) then
      if #earlier>=8 then
       blocked=blocked+1
       for _,j in ipairs(earlier) do blockers[j]=true end
      else
       pixels=pixels+1
       local covered=false
       for _,j in ipairs(earlier) do
        if colour(cells[j],s.x+x-cells[j].x,s.top+y-cells[j].top)~=0 then covered=true;break end
       end
       if covered then occluded=occluded+1
       else
         points[#points+1]=string.format('[%d,%d,%d]',s.x+x,s.top+y,source_palette(palette,ink))
         if g.kind=='spark' and on_body(packet,p,s.x+x,s.top+y) then onVictim=onVictim+1 end
        end
      end
     end
    end
   end
   count=count+1
  end
  local key=p..'-'..g.kind
  c.captures=c.captures or {}
  if #points>0 and not c.captures[key] then
   local name=string.format('case%02d-P%d-%s.png',c.id,p,g.kind)
   local image=assert(io.open(out..'/'..name,'wb'));image:write(emu.takeScreenshot());image:close()
   measurements:write(string.format('{"pixel_capture_case":%d,"player":%d,"kind":"%s","image":"%s","on_victim_pixels":%d,"oracle":"linked-ROM","points":[%s]}\n',c.id,p,g.kind,name,onVictim,table.concat(points,',')));measurements:flush()
   c.captures[key]=true
  end
  if g.kind=='spark' and not v.scanlineDiagnostic then
   local indices={};for j in pairs(blockers) do indices[#indices+1]=j end;table.sort(indices)
   measurements:write(string.format('{"spark_scanline_case":%d,"player":%d,"blocked_pixels":%d,"eligible_pixels":%d,"occluded_pixels":%d,"earlier_indices":[%s]}\n',c.id,p,blocked,pixels,occluded,table.concat(indices,',')));measurements:flush()
   v.scanlineDiagnostic=true
  end
  if g.kind=='blast' then
   v.blast=math.max(v.blast,count);v.width=math.max(v.width,x1-x0);v.height=math.max(v.height,y1-y0);v.blastPixels=math.max(v.blastPixels,pixels)
  elseif #points>0 and onVictim>0 then
    -- Timing requires unobscured on-victim pixels, not just scanline admission.
   v.spark=math.max(v.spark,#points);v.firstSpark=math.min(v.firstSpark,frames);v.lastSpark=math.max(v.lastSpark,frames)
  end
 end
end
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1;for ch in e[3]:gmatch('.') do if ch=='P' then port=2 else pads[port][keys[ch]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 local page,flip=rd(sym.oam_page),rd(sym.flip_count)
 if page==lastPage and flip==lastFlip then stable=stable+1 else stable=0;lastPage=page;lastFlip=flip end
 if stable>=2 and pages[page] then sample(pages[page]) end
 if frames>start+35000 then error('combat feedback timeout') end
end,emu.eventType.endFrame)
