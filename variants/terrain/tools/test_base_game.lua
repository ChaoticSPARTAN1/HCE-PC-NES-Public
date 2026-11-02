local out=os.getenv('BASE_GAME_OUT')
local split=os.getenv('BASE_GAME_SPLIT')=='1'
local symbols,events={},{}
for k,v in os.getenv('BASE_GAME_SYMS'):gmatch('([%w_]+)=(%d+)') do symbols[k]=tonumber(v) end
for a,b,s in os.getenv('BASE_GAME_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local poses={{6025,3512,128},{4629,2116,64},{9685,12859,0},{11081,15652,192},{6025,3512,128}}
local frames,pose,started,poseStart,views,captures,failures=0,1,false,0,0,0,0
local active=false
local savedGrid,savedHeights=nil,nil
local viewPose=1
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
local function check(ok,reason)
  if not ok then
    failures=failures+1;emu.log(reason)
    local f=assert(io.open(out..'/failures.log','a'));f:write(reason..'\n');f:close()
  end
end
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
  local p=poses[viewPose==5 and 5 or (split and player==1 and ((viewPose+1)%4+1) or viewPose)]
  if viewPose==5 then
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
  if viewPose==5 then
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
  if poseStart>0 and frames-poseStart>=180 then
    local palette={15,33,39,23,15,26,39,23,15,33,16,45,15,26,16,45}
    for i=0,15 do check(rd(symbols.pal_buffer+i)==palette[i+1],'terrain/sky/metal palette mismatch '..i) end
    local f=assert(io.open(out..'/pose-'..pose..'.png','wb'));f:write(emu.takeScreenshot());f:close()
    captures=captures+1;pose=pose+1;poseStart=0
    if captures==5 then
      local f=assert(io.open(out..'/result.json','w'))
      f:write(string.format('{"frames":%d,"captures":%d,"native_views":%d,"grid_restore_checks":%d,"pixel_reference_checks":%d,"oam_checks":%d,"irq_checks":%d,"failures":%d,"native_cycles_mean":%.2f,"native_cycles_max":%d}',frames,captures,views,restoreChecks,pixelChecks,oamChecks,irqChecks,failures,totalCycles/math.max(1,views),maxCycles));f:close()
      local f=assert(io.open(out..'/profile.json','w'));f:write('{')
      local sep=''
      for name,t in pairs(timing) do f:write(string.format('%s"%s":{"cycles":%d,"calls":%d,"mean":%.2f}',sep,name,t[1],t[2],t[1]/math.max(1,t[2])));sep=',' end
      f:write(string.format(',"marker_cells":{"red":%d,"blue":%d},"nmi_margin_lines":%.3f}',markerCounts[1],markerCounts[2],261-latestEnable));f:close()
      emu.stop(failures==0 and 0 or 1)
    end
  end
  if frames>5000 then error('base live-game smoke timed out') end
end,emu.eventType.endFrame)
