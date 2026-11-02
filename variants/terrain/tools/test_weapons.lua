local out,start=os.getenv('WEAPON_OUT'),tonumber(os.getenv('WEAPON_START'))
local syms,events={},{}
for k,v in os.getenv('WEAPON_SYMS'):gmatch('([%w_]+)=(%d+)') do syms[k]=tonumber(v) end
for a,b,s in os.getenv('WEAPON_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frame,tick,phase,step,failures=0,0,-1,0,0
-- Leave a natural quiet interval between isolated shots: the single DMC
-- channel correctly rejects lower-priority requests while a louder cue plays.
local weaponTicks=30
local firstLimit=weaponTicks*10
local shots,charged,combined,splash=0,0,0,0
local tracking=0
local sounds,sfx={},{}
local hardwareSounds,hardwareSfx={},{}
local hardwareDmcStarts,hardwareSampleChecks,hardwareReadyCues=0,0,0
local pendingDmc,pendingSfx=nil,nil
local dmcRegs={}
local mapperSelect,mappedAudio=0,0
local romFile=assert(io.open(os.getenv('WEAPON_ROM'),'rb'))
local rom=romFile:read('*a');romFile:close()
local trace=assert(io.open(out .. '/trace.txt','w'))
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,msg)
  if not ok then failures=failures+1;trace:write(string.format('phase%d step%d: %s\n',phase,step,msg));trace:flush() end
end
emu.addMemoryCallback(function(_,v) mapperSelect=v end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,v)
  if mapperSelect&7==6 then mappedAudio=v end
end,emu.callbackType.write,0x8001)
emu.addMemoryCallback(function()
  if frame>=start then pendingDmc=emu.getState()['cpu.a'] end
end,emu.callbackType.exec,syms.start_dmc)
for _,address in ipairs({0x4010,0x4012,0x4013}) do
  emu.addMemoryCallback(function(_,v) dmcRegs[address]=v end,emu.callbackType.write,address)
end
emu.addMemoryCallback(function(_,v)
  if frame<start or phase<0 or v&0x10==0 or pendingDmc==nil then return end
  local id=pendingDmc
  local bank=rd(syms.audio_bank_map+rd(syms.RES_DMC_BANK+id))
  local address=rd(syms.RES_DMC_ADDR+id)
  local length=rd(syms.RES_DMC_LEN+id)
  check(mappedAudio==bank,'DMC started from the wrong physical bank')
  check(dmcRegs[0x4010]==rd(syms.RES_DMC_RATE+id),'DMC rate register mismatch')
  check(dmcRegs[0x4012]==address and dmcRegs[0x4013]==length,'DMC address/length mismatch')
  local cpuAddress=0xC000+address*64
  local byteLength=length*16+1
  check(cpuAddress+byteLength<=0xE000,'DMC sample exceeds its audio window')
  for i=0,byteLength-1 do
    check(rd(cpuAddress+i)==rom:byte(17+bank*8192+address*64+i),'DMC bytes differ from the selected ROM sample')
    hardwareSampleChecks=hardwareSampleChecks+1
  end
  hardwareSounds[id]=true;hardwareDmcStarts=hardwareDmcStarts+1
end,emu.callbackType.write,0x4015)
emu.addMemoryCallback(function()
  if frame>=start then pendingSfx=emu.getState()['cpu.a'] end
end,emu.callbackType.exec,syms.start_sfx)
emu.addMemoryCallback(function(_,v)
  if frame>=start and phase>=0 and v>0 and pendingSfx~=nil then
    hardwareSfx[pendingSfx]=true
    if pendingSfx==15 then hardwareReadyCues=hardwareReadyCues+1 end
  end
end,emu.callbackType.write,syms.s_prio,syms.s_prio+3)
local function pos(prefix,i,x,y)
  wr(syms[prefix..'_xl']+i,x);wr(syms[prefix..'_xh']+i,x>>8)
  wr(syms[prefix..'_yl']+i,y);wr(syms[prefix..'_yh']+i,y>>8)
end
local function init()
  for yy=15,25 do for xx=15,25 do wr(0x6800+yy*64+xx,0) end end
  pos('a',0,20*256+128,20*256+128)
  pos('a',2,22*256+128,20*256+128)
  pos('a',3,22*256+128,20*256+160)
  wr(syms.a_ang,0);wr(syms.a_zoom,0);wr(syms.a_carry,0)
  wr(syms.aw_on,0);wr(syms.gm_teams,0)
  wr(syms.a_flags,0xC8);wr(syms.a_hp,255);wr(syms.a_sh,255)
  for i=1,7 do wr(syms.a_flags+i,0) end
  wr(syms.a_w0,phase<10 and phase or (phase==10 and 5 or (phase==11 and 6 or 0)))
  wr(syms.a_w1,255);wr(syms.a_mag0,100);wr(syms.a_res0,0)
  wr(syms.a_cool,0);wr(syms.a_reload,0);wr(syms.a_wpose,0);wr(syms.a_charge,0)
  for i=0,11 do wr(syms.p_type+i,255) end
  if phase==10 or phase==12 then
    wr(syms.a_flags+2,0x88);wr(syms.a_hp+2,255);wr(syms.a_sh+2,0)
    wr(syms.a_needles+2,0)
  end
  if phase==11 then wr(syms.a_charge,99) end
  if phase==12 then wr(syms.a_flags+3,0x88);wr(syms.a_hp+3,255);wr(syms.a_sh+3,0) end
end
emu.addMemoryCallback(function()
  if frame<start or rd(0xF6)~=1 then return end
  tick=tick+1
  local wanted=tick<=firstLimit and (tick-1)//weaponTicks or
    (tick<=firstLimit+90 and 10 or (tick<=firstLimit+250 and 11 or 12))
  if wanted~=phase then phase=wanted;step=0;init() end
  step=step+1
  -- Keep bots inert while still exercising actual weapon/projectile functions.
  for i=1,7 do if i~=2 and i~=3 then wr(syms.a_flags+i,0) end end
  for i=2,3 do wr(syms.a_inp+i,0);wr(syms.a_turn+i,0);wr(syms.a_strafe+i,0) end
  wr(syms.a_hp,255);wr(syms.a_sh,255)
end,emu.callbackType.exec,syms.game_tick)
emu.addMemoryCallback(function()
  if frame<start or rd(0xF6)~=1 or emu.getState()['cpu.x']~=0 then return end
  local fire=phase<10 and step==1 or phase==10 and step<=35 or phase==11
  wr(syms.a_inp,fire and 0x80 or 0)
  if phase==12 and step<=7 then
    wr(syms.p_type,2);wr(syms.p_owner,0);wr(syms.p_tgt,255);wr(syms.p_life,10)
    pos('p',0,rd(syms.a_xl+2)+rd(syms.a_xh+2)*256,rd(syms.a_yl+2)+rd(syms.a_yh+2)*256)
    wr(syms.p_vx,0);wr(syms.p_vy,0)
  end
  if phase==10 and step==37 then
    pos('a',2,22*256+128,20*256+240) -- move the acquired target off the initial ray
  end
end,emu.callbackType.exec,syms.do_weapons)
emu.addMemoryCallback(function()
  if frame<start or rd(0xF6)~=1 or emu.getState()['cpu.x']~=0 then return end
  if phase<10 and step==1 then
    check(rd(syms.a_mag0)<100,'weapon did not consume ammunition')
    check(sounds[phase]~=nil,'weapon fire sample missing')
    check(rd(syms.fp_fire_pending)==phase+1,'actual shot did not latch its first-person flash')
    shots=shots+1
  end
  if phase==11 and step==1 then
    check((rd(syms.a_wpose)&2)~=0 and rd(syms.a_cool)>0,'overheat did not lock weapon')
    check(rd(syms.a_mag0)==100,'overheat fired a round')
  end
  if phase==11 and step<=75 then check(rd(syms.a_mag0)==100,'shot during vent') end
end,emu.callbackType.exec,syms.do_timers)
emu.addMemoryCallback(function()
  if frame>=start then sounds[emu.getState()['cpu.a']]=true end
end,emu.callbackType.exec,syms.dmc_play)
emu.addMemoryCallback(function()
  if frame>=start then sfx[emu.getState()['cpu.a']]=true end
end,emu.callbackType.exec,syms.sfx_play)
emu.addMemoryCallback(function(_,v)
  if phase==10 and v==8 then charged=1 end
  if phase==12 and v==7 then combined=1 end
end,emu.callbackType.write,syms.p_type,syms.p_type+11)
emu.addMemoryCallback(function(addr,v)
  if phase==10 and rd(syms.p_type+addr-syms.p_ang)==8 and v~=0 then tracking=1 end
end,emu.callbackType.write,syms.p_ang,syms.p_ang+11)
emu.addMemoryCallback(function(addr,v)
  if phase==10 and rd(syms.p_type+addr-syms.p_tgt)==8 then
    trace:write(string.format('charged target=%d at step%d\n',v,step));trace:flush()
  end
end,emu.callbackType.write,syms.p_tgt,syms.p_tgt+11)
emu.addEventCallback(function()
  local p={};local keys={T='start',A='a',D='down'}
  for _,e in ipairs(events) do if frame+1>=e[1] and frame+1<=e[2] then for c in e[3]:gmatch('.') do p[keys[c]]=true end end end
  emu.setInput(p,0,0)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
  frame=frame+1
  if phase==12 then splash=math.max(splash,255-rd(syms.a_hp+3)) end
  if tick>=firstLimit+270 then
    check(sounds[33]~=nil,'charged release audio missing')
    check(sounds[36]~=nil,'plasma rifle vent audio missing')
    check(sounds[35]~=nil,'plasma pistol ready audio missing')
    check(sounds[37]~=nil,'Needler supercombine audio missing')
    check(sfx[15]~=nil,'vent completion cue missing')
    for _,id in ipairs({0,1,2,3,4,5,6,7,8,9,33,35,36,37}) do
      check(hardwareSounds[id]~=nil,'requested DMC sample never reached playback: '..id)
    end
    check(hardwareSfx[15]~=nil,'vent completion cue never acquired its APU channel')
    local sampleIds={}
    for id,_ in pairs(hardwareSounds) do sampleIds[#sampleIds+1]=id end
    table.sort(sampleIds)
    local f=assert(io.open(out .. '/result.json','w'))
    f:write(string.format('{"ticks":%d,"failures":%d,"weapon_shots":%d,"charged":%d,"tracking":%d,"supercombine":%d,"splash_damage":%d,"hardware_dmc_starts":%d,"hardware_sample_checks":%d,"hardware_ready_cues":%d,"hardware_sample_ids":[%s]}',tick,failures,shots,charged,tracking,combined,splash,hardwareDmcStarts,hardwareSampleChecks,hardwareReadyCues,table.concat(sampleIds,',')))
    f:close();trace:close();emu.stop(0)
  end
  if frame>start+12000 then error('Weapon test timed out') end
end,emu.eventType.endFrame)
