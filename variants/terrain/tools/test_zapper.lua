local out, case = os.getenv('ZAP_OUT'), os.getenv('ZAP_CASE')
local start = tonumber(os.getenv('ZAP_PLAY'))
local rapid = case=='auto' or case=='auto_pistol' or case=='semi_pistol' or case=='auto_release'
local charge = case:sub(1,7)=='charge_'
local long = rapid or charge
local releaseAt=start+(charge and (case=='charge_cancel' and 65 or 240) or (rapid and 170 or 56))
local lobby = tonumber(os.getenv('ZAP_LOBBY'))
local syms, events = {}, {}
for k, v in string.gmatch(os.getenv('ZAP_SYMS'), '([%w_]+)=(%d+)') do syms[k] = tonumber(v) end
for a, b, s in string.gmatch(os.getenv('ZAP_SCRIPT'), '(%d+)%-(%d+):(%a+)') do
  table.insert(events, {tonumber(a), tonumber(b), s})
end
local progress=io.open(out .. '/progress.txt','w')
for k,v in pairs(syms) do progress:write(k .. '=' .. v .. '\n') end
progress:flush()
local frames, probes, target, before, spent, aimedX, aimedY = 0, 0, 255, nil, 0, -1, -1
local damage, projectiles, angle_errors = 0, 0, 0
local cursorSeen,cursorReturned=0,0
local lateRepeatRequests=0
local charged,chargedTarget=0,255
local waitRelease=0
local bodyTiles,corpseCells={},0
for tile in (os.getenv('ZAP_BODY_TILES') or ''):gmatch('%d+') do bodyTiles[tonumber(tile)]=true end
local function rd(a) return emu.read(a, emu.memType.nesDebug) end
local function wr(a, v) emu.write(a, v & 255, emu.memType.nesDebug) end
if case=='auto_release' then
  emu.addMemoryCallback(function()
    if probes<2 or waitRelease~=0 or rd(0x077F)~=1 then return end
    local sp=emu.getState()['cpu.sp']
    local ret=rd(0x100+((sp+1)&255))+256*rd(0x100+((sp+2)&255))
    if ret>=syms.zap_wait and ret<syms.zap_wait+24 then
      waitRelease=1;releaseAt=frames+1
    end
  end,emu.callbackType.exec,syms.buffer_free)
  local function waiting()
    local pc=emu.getState()['cpu.pc']
    return waitRelease==1 and frames<releaseAt+3 and pc>=syms.buffer_free and pc<syms.pick_oam_page
  end
  -- Hold the uploader busy briefly at the pending optical repeat, then release
  -- the actual emulated trigger. This avoids a fixed frame-count timing race.
  emu.addMemoryCallback(function(_,value) return waiting() and 1 or value end,emu.callbackType.read,syms.up_active)
  emu.addMemoryCallback(function(_,value) return waiting() and 0 or value end,emu.callbackType.read,syms.up_buf)
end
if os.getenv('ZAP_MAP') then
  emu.addMemoryCallback(function() wr(syms.map_id,tonumber(os.getenv('ZAP_MAP'))) end,
    emu.callbackType.exec,syms.start_match)
end
local function shot(name)
  local file = io.open(out .. '/' .. name .. '.png', 'wb')
  file:write(emu.takeScreenshot()); file:close()
end
if os.getenv('ZAP_TRACE') then
  emu.addMemoryCallback(function()
    if rd(0xF6)==34 then
      progress:write(string.format('light-frame frame%d previous-light%d box%d tile%d\n',frames,rd(0xC5),rd(0xC0),rd(0xC4)));progress:flush()
    end
  end,emu.callbackType.exec,syms.zap_light_frame)
  emu.addMemoryCallback(function()
    if rd(0xF6)==34 then
      progress:write(string.format('rect frame%d tile%d box%d n%d\n',frames,rd(0xC4),rd(0xC0),rd(0x0721)));progress:flush()
    end
  end,emu.callbackType.exec,syms.zap_rect)
  local litFrame=-1
  emu.addMemoryCallback(function(_,value)
    if rd(0xF6)==34 and value&8==0 and litFrame~=frames then
      litFrame=frames;local state=emu.getState()
      progress:write(string.format('lit frame%d line%d dot%d pc%04X\n',frames,state['ppu.scanline'],state['ppu.cycle'],state['cpu.pc']));progress:flush()
    end
    return value
  end,emu.callbackType.read,0x4017)
  emu.addMemoryCallback(function(_,value)
    if frames>=start+40 then
      progress:write(string.format('nwrite frame%d val%d bank%d pc%04X\n',frames,value,rd(0xF6),emu.getState()['cpu.pc']));progress:flush()
    end
  end,emu.callbackType.write,0x0721)
end
emu.addMemoryCallback(function()
  local state=emu.getState();local slot=state['cpu.y']
  if frames>=start+50 and rd(0xF6)==1 and slot and rd(syms.p_owner+slot)==0 then
    projectiles=projectiles+1
    if rd(syms.p_ang+slot)~=rd(0x0726) then angle_errors=angle_errors+1 end
  end
end,emu.callbackType.exec,syms.proj_set_vel)
emu.addMemoryCallback(function(addr,value)
  local slot=addr-syms.p_tgt
  if frames>=start+50 and rd(syms.p_type+slot)==8 and rd(syms.p_owner+slot)==0 then
    charged=1;chargedTarget=value
  end
end,emu.callbackType.write,syms.p_tgt,syms.p_tgt+11)
emu.addMemoryCallback(function()
  if frames >= start+35 and (case == 'hit' or case == 'rocket_hit' or rapid or (charge and case~='charge_miss')) and rd(0x0727)==1 then
    for i=0,rd(0x0721)-1 do
      local b=0x0780+5*i
      if rd(b)==2 then aimedX=(rd(b+1)+rd(b+3))//2; aimedY=(rd(b+2)+rd(b+4))//2 end
    end
  end
end, emu.callbackType.exec, syms.zap_frame)
emu.addMemoryCallback(function()
  if rd(0xF6) == 34 then
    probes = probes + 1
    if case=='auto_release' and frames>releaseAt+2 and rd(0x077F)==1 then lateRepeatRequests=lateRepeatRequests+1 end
    if os.getenv('ZAP_TRACE') then
      progress:write(string.format('probe %d frame%d aim%d,%d n%d ',probes,frames,aimedX,aimedY,rd(0x0721)))
      for i=0,rd(0x0721)*5-1 do progress:write(rd(0x0780+i) .. ',') end
      progress:write(string.format(' hp%d flags%d P1%d\n',rd(syms.a_hp+2),rd(syms.a_flags+2),rd(syms.a_flags)));progress:flush()
    end
  end
end, emu.callbackType.exec, syms.zap_probe)
-- Stuck / ambient-light fixture is injected only into the optical bit. Other
-- cases use the emulator's real optical detector and the rendered white boxes.
if case == 'ambient' then
  emu.addMemoryCallback(function(_, value)
    if rd(0xF6)==34 then return value & 0xF7 end
    return value
  end,
    emu.callbackType.read, 0x4017, 0x4017)
end
-- Serial SNES R through the expansion data line (D1), with the Zapper still
-- present in port 2. The actual ROM performs detection, mapping and firing.
if case=='snes_r' then
  local serial=0
  emu.addMemoryCallback(function(_,value) if (value&1)~=0 then serial=0 end end,emu.callbackType.write,0x4016)
  emu.addMemoryCallback(function(_,value)
    if frames<start then return value end
    local pressed=frames>=start+50 and frames<start+56 and serial==11
    serial=serial+1
    return (value&0xFC) | (pressed and 2 or 0)
  end,emu.callbackType.read,0x4016)
end
emu.addEventCallback(function()
  local p = {}
  local buttons = {U='up', D='down', L='left', R='right', A='a', B='b', T='start', E='select'}
  for _, ev in ipairs(events) do
    if frames + 1 >= ev[1] and frames + 1 <= ev[2] then
      for c in string.gmatch(ev[3], '.') do p[buttons[c]] = true end
    end
  end
  emu.setInput(p, 0, 0)
  emu.setInput({x=aimedX, y=aimedY, trigger=case~='snes_r' and frames >= start+50 and frames < releaseAt}, 0, 1)
end, emu.eventType.inputPolled)
emu.addEventCallback(function()
  frames = frames + 1
  if os.getenv('ZAP_TRACE') and rd(0xF6)==34 then shot('flash-' .. frames) end
  if frames % 60 == 0 then progress:write(frames .. "\n"); progress:flush() end
  if frames == lobby then shot('lobby') end
  if frames >= start and (frames < start+48 or (long and frames<start+360)) then
    -- Controlled target fixture: one living enemy straight ahead. Physics,
    -- projection, clipping, white-box display and light sensing remain real.
    if frames == start then
      wr(syms.cfg_controls,(rd(syms.cfg_controls)&0xEF)|(case=='auto_pistol' and 0x10 or 0))
      local cx,cy=rd(syms.a_xh),rd(syms.a_yh)
      for yy=math.max(1,cy-5),math.min(62,cy+5) do
        for xx=math.max(1,cx-5),math.min(62,cx+5) do wr(0x6800+yy*64+xx,0) end
      end
    end
    local angle = rd(syms.a_ang) * 2 * math.pi / 256
    local x = rd(syms.a_xh)*256 + rd(syms.a_xl) + math.floor(480*math.cos(angle))
    local y = rd(syms.a_yh)*256 + rd(syms.a_yl) + math.floor(480*math.sin(angle))
    wr(syms.a_xl+2, x); wr(syms.a_xh+2, x >> 8)
    wr(syms.a_yl+2, y); wr(syms.a_yh+2, y >> 8)
    wr(syms.a_flags+2, 0x88); wr(syms.a_sh+2, 0)
    if frames<start+48 then wr(syms.a_hp+2,255) end
    if long then wr(syms.a_hp,255);wr(syms.a_sh,255) end
    for actor=3,7 do wr(syms.a_flags+actor, 0) end
    if frames<start+48 then
      wr(syms.a_w0, charge and 5 or (case:sub(1,6)=='rocket' and 3 or ((case=='auto' or case=='auto_release') and 0 or (case=='overheat' and 6 or 1))))
      wr(syms.a_cool, 0); wr(syms.a_reload, 0)
      wr(syms.a_carry, 0); wr(syms.a_mag0, charge and 100 or ((case=='auto' or case=='auto_release') and 60 or 12))
    end
    if case=='corpse' then
      wr(syms.a_flags+2,0)
      wr(syms.corpse_owner,2|((x&192)>>3)|((y&192)>>1));wr(syms.corpse_age,30)
      wr(syms.it_x+42,x>>8);wr(syms.it_y+42,y>>8);wr(syms.it_id+42,255)
      local count,x0,x1,y0,y1=0,255,0,255,0
      for i=0,63 do
        local top=emu.read(i*4,emu.memType.nesSpriteRam)+1
        if bodyTiles[emu.read(i*4+1,emu.memType.nesSpriteRam)] and top<240 then
          local left=emu.read(i*4+3,emu.memType.nesSpriteRam)
          count=count+1;x0=math.min(x0,left);x1=math.max(x1,left+8)
          y0=math.min(y0,top);y1=math.max(y1,top+16)
        end
      end
      corpseCells=math.max(corpseCells,count)
      if count>0 then aimedX=(x0+x1)//2;aimedY=(y0+y1)//2 end
    end
  end
  if case=='charge_reload' and frames==start+90 then wr(syms.a_reload,255) end
  if frames == start+48 then
    progress:write(string.format('boxes=%d actor=%d first=%d flags=%d teams=%d P1=%d P2=%d\n',rd(0x0721),rd(0x0723),rd(0x0722),rd(syms.a_flags+2),rd(syms.gm_teams),rd(syms.a_team),rd(syms.a_team+2)));progress:flush()
    before = rd(syms.a_mag0)
    if case=='empty' then wr(syms.a_mag0,0);before=0 end
    if case=='reload' then wr(syms.a_reload,255) end
    if case=='reload_release' then wr(syms.a_reload,30) end
    if case=='cooldown' or case=='overheat' then wr(syms.a_cool,255) end
    if case=='overheat' then wr(syms.a_charge,100) end
    if case=='queued' then wr(syms.a_cool,10) end
    if (case == 'hit' or case == 'rocket_hit' or case=='auto') then
      for i=0,rd(0x0721)-1 do
        local b=0x0780+5*i
        if rd(b)==2 then aimedX=(rd(b+1)+rd(b+3))//2; aimedY=(rd(b+2)+rd(b+4))//2 end
      end
    end
    shot('before')
  end
  if frames > start+50 then
    if case=='empty' and frames==start+90 then wr(syms.a_mag0,12) end
    if rd(0x077C)>0 and (rd(0x077A)~=128 or rd(0x077B)~=112) then cursorSeen=1 end
    if cursorSeen==1 and rd(0x077C)==0 then cursorReturned=1 end
    if rd(0x0720) ~= 255 and probes > 0 then target=rd(0x0720) end
    if before then spent=math.max(spent, before-rd(syms.a_mag0)); damage=math.max(damage,255-rd(syms.a_hp+2)) end
  end
  if frames >= start+(charge and 360 or (rapid and 220 or 180)) then
    shot('after')
    local file = io.open(out .. '/result.json', 'w')
    file:write(string.format('{"device":%d,"humans":%d,"mode":%d,"active":%d,"probes":%d,"target":%d,"spent":%d,"resumed":%d,"aimX":%d,"aimY":%d,"damage":%d,"projectiles":%d,"angle_errors":%d,"cursor_seen":%d,"cursor_returned":%d,"snes":%d,"late_repeat_requests":%d,"charged":%d,"charged_target":%d,"wait_release":%d,"corpse_cells":%d}',
      rd(0x071A),rd(syms.cfg_humans),rd(syms.mode),rd(0x071E),probes,target,spent,
      rd(0xF7)==1 and 1 or 0,aimedX,aimedY,damage,projectiles,angle_errors,cursorSeen,cursorReturned,rd(syms.snes_pad),lateRepeatRequests,charged,chargedTarget,waitRelease,corpseCells))
    file:close(); emu.stop(0)
  end
end, emu.eventType.endFrame)
