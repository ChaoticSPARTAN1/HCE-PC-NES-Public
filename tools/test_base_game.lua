local out=os.getenv('BASE_GAME_OUT')
local split=os.getenv('BASE_GAME_SPLIT')=='1'
local symbols,events={},{}
for k,v in os.getenv('BASE_GAME_SYMS'):gmatch('([%w_]+)=(%d+)') do symbols[k]=tonumber(v) end
for a,b,s in os.getenv('BASE_GAME_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local poses={{6025,3512,128},{4629,2116,64},{9685,12859,0},{11081,15652,192},
  {5444,3512,128},{10354,12859,0},{6025,3512,128}}
if os.getenv('BASE_GAME_ORBIT')=='1' then
 local wall=table.remove(poses)
 for direction=0,7 do
  local angle=direction*math.pi/4
  poses[#poses+1]={4629+math.floor(931*math.cos(angle)+.5),
    3512+math.floor(931*math.sin(angle)+.5),(128+direction*32)%256}
 end
 poses[#poses+1]=wall
end
local wallPose=#poses
local frames,pose,started,poseStart,views,captures,failures=0,1,false,0,0,0,0
local viewPose=1
local pagePoses,sampledFlips={},{ }
local lastDisplayPage,lastDisplayFlip,stableDisplayFrames=-1,-1,0
emu.addMemoryCallback(function()
 if started and poseStart>0 and emu.read(0xF6,emu.memType.nesDebug)==2 then
  local page=emu.read(symbols.oam_ptr+1,emu.memType.nesDebug)
  pagePoses[page]={pose=viewPose or pose,frame=frames}
 end
end,emu.callbackType.exec,symbols.oam_end)
local active=false
local savedGrid,savedHeights=nil,nil
local restoreChecks=0
local beginCycles,totalCycles,maxCycles=0,0,0
local timing={world={0,0},project={0,0},load={0,0},blit={0,0},marker={0,0}}
local lastPhase,lastPhaseCycle=nil,0
local markerCounts={0,0}
local markerBegin=nil
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
emu.addMemoryCallback(function()
  if rd(0xF6)~=2 or not started then return end
  markerBegin=rd(symbols.oam_i)
end,emu.callbackType.exec,symbols.base_team_markers)
emu.addMemoryCallback(function()
  if rd(0xF6)~=2 or markerBegin==nil then return end
  local page=rd(symbols.oam_ptr+1)*256
  for i=markerBegin,rd(symbols.oam_i)-4,4 do
    local pal=rd(page+i+2)&3
    if pal==2 or pal==3 then markerCounts[pal-1]=markerCounts[pal-1]+1 end
  end
  markerBegin=nil
end,emu.callbackType.exec,symbols.base_team_markers_done)
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function displayTrace(text)
 if os.getenv('BASE_GAME_SAMPLES')~='1' or pose>2 then return end
 local file=assert(io.open(out..'/display-trace.log','a'))
 file:write('frame'..frames..' pose'..pose..' '..text..'\n');file:close()
end
emu.addMemoryCallback(function()
 if rd(0xF6)~=46 then return end
 local work=rd(0xD4)+256*rd(0xD5);local nx,ny=0,0
 for i=64,119 do if rd(work+i)<48 then nx=nx+1 end end
 for i=120,159 do if rd(work+i)<24 then ny=ny+1 end end
 displayTrace(string.format('project base%d frame%d depth%d lateral%d plane%d/%d maps%d/%d',
  rd(work+10),rd(work+58),rd(work+4)+256*rd(work+5),rd(work+6)+256*rd(work+7),
  rd(work+44)+256*rd(work+45),rd(work+46)+256*rd(work+47),nx,ny))
end,emu.callbackType.exec,symbols.base_lod_time_project+3)
emu.addMemoryCallback(function(_,value)
 if value~=1 then return end
 local other=(rd(symbols.v_stage_hi)~4)*256;local mask=0
 for i=0,167 do mask=mask+rd(other+336+i) end
 displayTrace(string.format('publish buffer%d map%d cam%d,%d,%d actorflags%d hp%d mask%d marker%d,%d',
  rd(symbols.job_buf),rd(symbols.map_id),rd(symbols.cam_x)+256*rd(symbols.cam_x+1),
  rd(symbols.cam_y)+256*rd(symbols.cam_y+1),rd(symbols.cam_ang),rd(symbols.a_flags),rd(symbols.a_hp),mask,
  rd(other+936),rd(other+937)))
end,emu.callbackType.write,symbols.job_ready)
local function check(ok,reason)
  if not ok then
    failures=failures+1
    if failures>60 then return end
    emu.log(reason)
    local f=assert(io.open(out..'/failures.log','a'));f:write(reason..'\n');f:close()
  end
end
local queuedFrame,uploadFrame=nil,nil
local displayFrames,displayBytes,patternChecks=0,0,0
-- Debug reads must not clock the mapper or alter the picture under test.
emu.addMemoryCallback(function(_,value)
 if not started or value~=1 then return end
 local base=0x6000+rd(symbols.job_buf)*1024
 queuedFrame={stage={}}
 for i=0,1023 do queuedFrame.stage[i]=rd(base+i) end
end,emu.callbackType.write,symbols.job_ready)
emu.addMemoryCallback(function(_,value)
 if started and value==1 and queuedFrame then uploadFrame=queuedFrame;queuedFrame=nil end
end,emu.callbackType.write,symbols.up_active)
emu.addMemoryCallback(function()
 if not started or not uploadFrame then return end
 local nt=0x2000+rd(symbols.front_nt)*1024
 for view=0,(split and 1 or 0) do
  local height=split and 12 or 20;local half=height//2
  for y=0,height-1 do
   local sy=(y<half and y or (height+half-1-y))+view*12
   local row=(split and (view==0 and 2 or 16) or 4)+y
   for x=2,29 do
    check(emu.read(nt+row*32+x,emu.memType.nesPpuDebug)==uploadFrame.stage[x*32+sy],
     'displayed base picture differs from its submitted frame')
    displayBytes=displayBytes+1
   end
  end
 end
 displayFrames=displayFrames+1;uploadFrame=nil
end,emu.callbackType.write,symbols.flip_count)
local romFile=assert(io.open(os.getenv('BASE_GAME_ROM'),'rb'));local romBytes=romFile:read('*a');romFile:close()
local chrOffset=16+romBytes:byte(5)*16384
local function checkPatterns()
 if not started or poseStart==0 then return end
 local first=rd(symbols.disp_chr+2)
 for i=0,4095 do check(emu.read(i,emu.memType.nesPpuDebug)==romBytes:byte(chrOffset+first*1024+i+1),
  'displayed base background pattern bank differs') end
 patternChecks=patternChecks+1
end
if split then
 emu.addMemoryCallback(checkPatterns,emu.callbackType.exec,symbols.irq_d_font)
 emu.addMemoryCallback(checkPatterns,emu.callbackType.exec,symbols.irq_d_hud)
else
 emu.addMemoryCallback(checkPatterns,emu.callbackType.exec,symbols.irq_s_r3)
end
local savedPoses={}
local poseCacheChecks,rayReuseChecks=0,0
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 then return end
  local work=rd(0xD4)+rd(0xD5)*256
  savedPoses[rd(work+10)]={rd(work+4),rd(work+5),rd(work+6),rd(work+7),rd(work+58),rd(work+51)}
end,emu.callbackType.exec,symbols.base_lod_save_pose)
local reusedRays=nil
local rayFields={'ray_hh','ray_hue','ray_w','ray_key','ray_plane','ray_u'}
emu.addMemoryCallback(function()
  if rd(0xF6)~=0 then return end
  reusedRays={}
  for x=0,55 do
    if rd(symbols.ray_hue+x)&1==0 then
      local values={}
      for _,field in ipairs(rayFields) do values[#values+1]=rd(symbols[field]+x) end
      reusedRays[x]=values
    end
  end
end,emu.callbackType.exec,symbols.render_filtered_view)
emu.addMemoryCallback(function()
  if rd(0xF6)~=0 or not reusedRays then return end
  for x,values in pairs(reusedRays) do
    for i,field in ipairs(rayFields) do check(rd(symbols[field]+x)==values[i],'unchanged canyon ray changed '..field..' '..x) end
    rayReuseChecks=rayReuseChecks+1
  end
  reusedRays=nil
end,emu.callbackType.exec,symbols.render_finish)
local frameCycle,framePose=nil,0
local frameCycles,frameSamples=0,0
emu.addMemoryCallback(function()
  if not started then return end
  frameCycle=emu.getState()['cpu.cycleCount'];framePose=pose
end,emu.callbackType.exec,symbols.frame)
emu.addMemoryCallback(function()
  if frameCycle and framePose<=4 then
    frameCycles=frameCycles+emu.getState()['cpu.cycleCount']-frameCycle;frameSamples=frameSamples+1
  end
  frameCycle=nil
end,emu.callbackType.exec,symbols.submit_frame)
local expectedOam,oamAddress=nil,0
local oamChecks,irqChecks=0,0
local startupFrame,firstRender=nil,nil
local nmiPending=false
local latestEnable=0
emu.addMemoryCallback(function()
  nmiPending=true
  if not started then return end
  if not startupFrame then startupFrame=frames end
  if frames>startupFrame+45 and (not firstRender or frames>firstRender+20) then return end
  local f=assert(io.open(out..'/startup-timing.log','a'))
  f:write(string.format('nmi frame%d blank%d ready%d queue%d up%d job%d\n',frames,rd(symbols.vblank_done),rd(symbols.nmi_ready),rd(symbols.vram_queue_len),rd(symbols.up_active),rd(symbols.job_ready)));f:close()
end,emu.callbackType.exec,symbols.nmi)
emu.addMemoryCallback(function(_,value)
  if nmiPending and value~=0 then
    nmiPending=false
    if started and poseStart>0 then
      local state=emu.getState();local line=state['ppu.scanline']
      if line<200 then line=line+262 end
      latestEnable=math.max(latestEnable,line+state['ppu.cycle']/341)
      check(line+state['ppu.cycle']/341<=260,'NMI display enable missed pre-render margin')
    end
  end
  if not startupFrame or (frames>startupFrame+45 and (not firstRender or frames>firstRender+20)) then return end
  local state=emu.getState()
  local f=assert(io.open(out..'/startup-timing.log','a'))
  f:write(string.format('mask frame%d value%d line%d dot%d pc%04X\n',frames,value,state['ppu.scanline'],state['ppu.cycle'],state['cpu.pc']));f:close()
end,emu.callbackType.write,0x2001)
emu.addMemoryCallback(function(_,value) oamAddress=value end,emu.callbackType.write,0x2003)
emu.addMemoryCallback(function(_,page)
  expectedOam={}
  for i=0,255 do expectedOam[(i+oamAddress)&255]=rd(page*256+i) end
end,emu.callbackType.write,0x4014)
emu.addMemoryCallback(function()
  if not started or poseStart==0 or not expectedOam then return end
  for i=0,255 do
    local actual=emu.read(i,emu.memType.nesSpriteRam)
    local wanted=expectedOam[i]
    if (i&3)==2 then actual=actual&0xE3;wanted=wanted&0xE3 end
    check(actual==wanted,'OAM corruption at byte '..i)
  end
  oamChecks=oamChecks+1
end,emu.callbackType.exec,symbols.irq_blank)
local irqLines=split and {irq_d_combo1=15,irq_d_font=107,irq_d_spr1=112,irq_d_combo2=127,irq_d_hud=221,irq_d_spr2=224,irq_blank=231}
  or {irq_s_combo=31,irq_s_hud=189,irq_s_spr=192,irq_blank=223}
for name,line in pairs(irqLines) do
  emu.addMemoryCallback(function()
    if not started or poseStart==0 then return end
    check(emu.getState()['ppu.scanline']==line,'IRQ scanline drift: '..name..' frame '..frames..' actual '..emu.getState()['ppu.scanline'])
    irqChecks=irqChecks+1
  end,emu.callbackType.exec,symbols[name])
end
local expectedDraw,expectedMask,drawStage,drawOther=nil,nil,0,0
local pixelChecks=0
local syntheticClipColumns=0
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 then return end
  local work=rd(0xD4)+rd(0xD5)*256
  drawStage=rd(work)*256;drawOther=(rd(work)~4)*256
  local half,row0=rd(work+1),rd(work+2)
  local centre=rd(work+4)+rd(work+5)*256
  local clip={}
  for x=0,55 do
    local sx=rd(work+64+x);local hh=0
    if sx<48 then
      local offset=rd(drawOther+288+sx)
      if offset~=128 then
        if offset>=128 then offset=offset-256 end
        local depth=centre+math.floor(offset*80/11)-64
        if depth>=0 then
          depth=math.floor(depth*255/256)>>rd(symbols.cam_zoom)
          local index=depth>>3
          hh=index>=512 and 1 or math.min(255,math.floor((112/math.tan(math.rad(35))*8/7/8)/((index+.5)/32)+.5))
        end
      end
    end
    local wall=rd(drawOther+880+x)
    clip[x]=hh>0 and wall>hh and wall or 0
    check(rd(drawOther+824+x)==clip[x],'column depth/foreground clip mismatch '..x)
    if os.getenv('BASE_GAME_SYNTHETIC_CLIPPING')=='1' and viewPose~=wallPose then
      -- Exercise all four tile corners independently, including heights that
      -- separate adjacent source rows. Keep the normal wall fixture intact.
      clip[x]=(x*7+views*3)%(half+2)
      wr(drawOther+824+x,clip[x]);syntheticClipColumns=syntheticClipColumns+1
    end
  end
  expectedDraw={};expectedMask={}
  for i=0,1023 do expectedDraw[i]=rd(drawStage+i) end
  for i=0,167 do expectedMask[i]=rd(drawOther+336+i) end
  local maskOffset=row0==12 and 84 or 0
  for y=0,half*2-1 do
    local sy=rd(work+120+y)
    local distance=y<half and half-y or y-half+1
    for x=0,55 do
      local sx=rd(work+64+x)
      if sx<48 and sy<24 and clip[x]<distance then
        local code=(rd(drawOther+sy*12+sx//4)>>((sx%4)*2))&3
        if code~=1 then
          local tileRow=y<half and y//2 or half+half//2-1-y//2
          local address=(x//2+2)*32+row0+tileRow
          local shift=(x%2)*2+(y%2)*4
          expectedDraw[address]=(expectedDraw[address]&(~(3<<shift)))|(code<<shift)
          expectedMask[maskOffset+(y//4)*14+x//4]=1
        end
      end
    end
  end
end,emu.callbackType.exec,symbols.base_lod_blit)
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 or not expectedDraw then return end
  for i=0,1023 do check(rd(drawStage+i)==expectedDraw[i],'game draw/reference byte mismatch '..i) end
  for i=0,167 do check(rd(drawOther+336+i)==expectedMask[i],'game mask/reference byte mismatch '..i) end
  expectedDraw=nil;expectedMask=nil;pixelChecks=pixelChecks+1
end,emu.callbackType.exec,symbols.base_lod_time_marker)
local function finishPhase()
  if lastPhase then
    local t=timing[lastPhase]
    t[1]=t[1]+emu.getState()['cpu.cycleCount']-lastPhaseCycle;t[2]=t[2]+1
  end
  lastPhase=nil
end
for name,_ in pairs(timing) do
  emu.addMemoryCallback(function()
    if rd(0xF6)~=46 then return end
    finishPhase();lastPhase=name;lastPhaseCycle=emu.getState()['cpu.cycleCount']
  end,emu.callbackType.exec,symbols['base_lod_time_'..name])
end
emu.addMemoryCallback(function()
  started=true
  wr(symbols.map_id,10);wr(symbols.init_humans,split and 2 or 1);wr(symbols.init_bots,0)
end,emu.callbackType.exec,symbols.start_match)
local function setPose()
  if not started or rd(0xF6)~=0 then return end
  if poseStart==0 then poseStart=frames end
  if not firstRender then firstRender=frames end
  local player=rd(symbols.v_view)
  if not savedGrid then viewPose=pose end
  local index=viewPose
  if split and player==1 then
    if viewPose<=4 then index=(viewPose+1)%4+1
    elseif viewPose<=6 then index=11-viewPose end
  end
  local p=poses[index]
  if viewPose==wallPose then
    local style=1
    while style<16 and rd(symbols.map_styles+style)&1~=0 do style=style+1 end
    check(style<16,'no terrain style for foreground occlusion test')
    for y=10,17 do wr(0x6800+y*64+22,style) end
  end
  wr(symbols.cam_x,p[1]);wr(symbols.cam_x+1,p[1]>>8)
  wr(symbols.cam_y,p[2]);wr(symbols.cam_y+1,p[2]>>8)
  wr(symbols.cam_ang,p[3]);wr(symbols.cam_frac,0)
  wr(symbols.a_xl+player,p[1]);wr(symbols.a_xh+player,p[1]>>8)
  wr(symbols.a_yl+player,p[2]);wr(symbols.a_yh+player,p[2]>>8)
  wr(symbols.a_ang+player,p[3]);wr(symbols.a_angf+player,0)
end
emu.addMemoryCallback(setPose,emu.callbackType.exec,symbols.render_occlusion)
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 then return end
  check(rd(symbols.up_active)==0 and rd(symbols.job_ready)==0,'filtered grid while a stage was busy')
  savedGrid={};savedHeights={}
  for i=0,4095 do savedGrid[i]=rd(0x6800+i) end
  for i=0,55 do savedHeights[i]=rd(symbols.ray_hh+i) end
end,emu.callbackType.exec,symbols.base_lod_hide_grid)
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 then return end
  check(savedGrid~=nil,'restore without saved grid')
  if savedGrid then
    for i=0,4095 do check(savedGrid[i]==rd(0x6800+i),'collision grid changed at '..i) end
    for i=0,55 do check(savedHeights[i]==rd(symbols.ray_hh+i),'sprite occlusion changed at '..i) end
    savedGrid=nil;savedHeights=nil;restoreChecks=restoreChecks+1
  end
end,emu.callbackType.exec,symbols.base_lod_grid_restored)
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 then return end
  check(rd(symbols.up_active)==0 and rd(symbols.job_ready)==0,'borrowed an uploading/queued stage')
  local other=(rd(symbols.v_stage_hi)~4)*256
  for base=0,1 do
    check(savedPoses[base]~=nil,'missing pose cache')
    if savedPoses[base] then
      for i=0,5 do check(rd(other+942+base*6+i)==savedPoses[base][i+1],'cached world pose changed '..base..' '..i) end
      poseCacheChecks=poseCacheChecks+1
    end
  end
  active=true;beginCycles=emu.getState()['cpu.cycleCount'];views=views+1
end,emu.callbackType.exec,symbols.base_lod_view)
emu.addMemoryCallback(function()
  if rd(0xF6)~=46 then return end
  finishPhase()
  if active then
    local cycles=emu.getState()['cpu.cycleCount']-beginCycles
    totalCycles=totalCycles+cycles;maxCycles=math.max(maxCycles,cycles)
  end
  active=false
  local other=(rd(symbols.v_stage_hi)~4)*256
  if viewPose==wallPose then
    local start=split and rd(symbols.v_view)*84 or 0
    for i=start,start+(split and 84 or 140)-1 do check(rd(other+336+i)==0,'foreground wall overwritten by base quadrant '..i) end
    check(rd(other+936)==255 and rd(other+939)==255,'base emblem visible through foreground wall')
  end
  local f=assert(io.open(out..'/anchors.log','a'))
  f:write(string.format('pose%d view%d: %d,%d,%d %d,%d,%d\n',pose,rd(symbols.v_view),rd(other+936),rd(other+937),rd(other+938),rd(other+939),rd(other+940),rd(other+941)));f:close()
end,emu.callbackType.exec,symbols.base_lod_view_done)
emu.addMemoryCallback(function(address)
  if active then check(false,'native base draw wrote live collision map '..address) end
end,emu.callbackType.write,0x6800,0x77FF)
emu.addEventCallback(function()
  local input={};local pad2={}
  local buttons={T='start',A='a',B='b',D='down',U='up',L='left',R='right',E='select'}
  if not started then
    for _,e in ipairs(events) do
      if frames+1>=e[1] and frames+1<=e[2] then
        local second=false
        for c in e[3]:gmatch('.') do if c=='P' then second=true elseif buttons[c] then (second and pad2 or input)[buttons[c]]=true end end
      end
    end
  end
  emu.setInput(input,0,0);emu.setInput(pad2,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
  frames=frames+1
  if os.getenv('BASE_GAME_SAMPLES')=='1' then
    local page,flip=rd(symbols.oam_page),rd(symbols.flip_count)
    if page==lastDisplayPage and flip==lastDisplayFlip then stableDisplayFrames=stableDisplayFrames+1
    else stableDisplayFrames=0;lastDisplayPage=page;lastDisplayFlip=flip end
    local e=pagePoses[page]
    if stableDisplayFrames>=2 and e and not sampledFlips[flip] then
      sampledFlips[flip]=true
      local f=assert(io.open(out..string.format('/display-pose%d-flip%03d-frame%d.png',e.pose,flip,frames),'wb'))
      f:write(emu.takeScreenshot());f:close()
      f=assert(io.open(out..'/display-samples.log','a'))
      f:write(string.format('frame%d pose%d sourceframe%d page%d flip%d front%d chr%d\n',frames,e.pose,e.frame,page,flip,rd(symbols.front_nt),rd(symbols.disp_chr)))
      f:close()
    end
  end
  if poseStart>0 and frames-poseStart>=180 then
    local palette={15,33,39,23,15,26,39,23,15,33,16,45,15,26,16,45}
    for i=0,15 do check(rd(symbols.pal_buffer+i)==palette[i+1],'terrain/sky/metal palette mismatch '..i) end
    local f=assert(io.open(out..'/pose-'..pose..'.png','wb'));f:write(emu.takeScreenshot());f:close()
    captures=captures+1;pose=pose+1;poseStart=0
    if captures==#poses then
      local f=assert(io.open(out..'/result.json','w'))
      f:write(string.format('{"frames":%d,"captures":%d,"native_views":%d,"grid_restore_checks":%d,"pixel_reference_checks":%d,"oam_checks":%d,"irq_checks":%d,"display_frames":%d,"display_bytes":%d,"pattern_checks":%d,"synthetic_clip_columns":%d,"failures":%d,"native_cycles_mean":%.2f,"native_cycles_max":%d}',frames,captures,views,restoreChecks,pixelChecks,oamChecks,irqChecks,displayFrames,displayBytes,patternChecks,syntheticClipColumns,failures,totalCycles/math.max(1,views),maxCycles));f:close()
      local f=assert(io.open(out..'/profile.json','w'));f:write('{')
      local sep=''
      for name,t in pairs(timing) do f:write(string.format('%s"%s":{"cycles":%d,"calls":%d,"mean":%.2f}',sep,name,t[1],t[2],t[1]/math.max(1,t[2])));sep=',' end
      f:write(string.format(',"marker_cells":{"red":%d,"blue":%d},"nmi_margin_lines":%.3f,"pose_cache_checks":%d,"unchanged_ray_checks":%d,"full_frame_samples":%d,"full_frame_cycles_mean":%.2f,"full_frame_fps_estimate":%.3f}',markerCounts[1],markerCounts[2],261-latestEnable,poseCacheChecks,rayReuseChecks,frameSamples,frameCycles/math.max(1,frameSamples),1789773*frameSamples/math.max(1,frameCycles)));f:close()
      emu.stop(failures==0 and 0 or 1)
    end
  end
  if frames>5000 then error('base live-game smoke timed out') end
end,emu.eventType.endFrame)
