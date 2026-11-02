local sym,events={},{}
for key,value in os.getenv('CUE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[key]=tonumber(value) end
for a,b,s in os.getenv('CUE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start=os.getenv('CUE_OUT'),tonumber(os.getenv('CUE_START'))
local file=assert(io.open(os.getenv('CUE_ROM'),'rb'));local rom=file:read('*a');file:close()
local frames,phase,step,failures,reloads,rejected,reloadSounds,sampleChecks=0,-1,0,0,0,0,0,0
local desired,energy,capacity,reloadTicks,duration=0,0,0,0,0
local seen,hold,started={},false,false
local select,physical,pending,pendingSfx=0,0,nil,nil
local registers={}
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 if ok then return end;failures=failures+1
 local f=assert(io.open(out..'/failures.log','ab'));f:write(string.format('phase%d step%d: %s\n',phase,step,why));f:close()
end
emu.addMemoryCallback(function(_,v) select=v end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,v) if select&7==6 then physical=v end end,emu.callbackType.write,0x8001)
emu.addMemoryCallback(function() if frames>=start then pending=emu.getState()['cpu.a'] end end,emu.callbackType.exec,sym.start_dmc)
for _,address in ipairs({0x4010,0x4012,0x4013}) do
 emu.addMemoryCallback(function(_,v) registers[address]=v end,emu.callbackType.write,address)
end
emu.addMemoryCallback(function(_,v)
 if phase<0 or pending==nil or v&16==0 then return end
 local id=pending;local bank=rd(sym.audio_bank_map+rd(sym.RES_DMC_BANK+id))
 local address,length=rd(sym.RES_DMC_ADDR+id),rd(sym.RES_DMC_LEN+id)
 check(physical==bank,'wrong DMC physical bank')
 check(registers[0x4010]==rd(sym.RES_DMC_RATE+id),'wrong DMC rate')
 check(registers[0x4012]==address and registers[0x4013]==length,'wrong DMC address/length')
 check(0xC000+address*64+length*16+1<=0xE000,'DMC window overflow')
 for i=0,length*16 do
  check(rd(0xC000+address*64+i)==rom:byte(17+bank*8192+address*64+i),'DMC sample byte mismatch')
  sampleChecks=sampleChecks+1
 end
 seen[id]=true
end,emu.callbackType.write,0x4015)
emu.addMemoryCallback(function() if frames>=start then pendingSfx=emu.getState()['cpu.a'] end end,emu.callbackType.exec,sym.start_sfx)
emu.addMemoryCallback(function(_,v)
 if phase==10 and v>0 and pendingSfx==sym.SFX_CHARGE_HOLD then hold=true end
end,emu.callbackType.write,sym.s_prio,sym.s_prio+3)
emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
local function init()
 local weapon=phase==10 and 5 or phase
 energy=rd(sym.wp_energy+weapon);capacity=rd(sym.wp_mag+weapon)
 reloadTicks=rd(sym.wp_reload+weapon);desired=rd(sym.wp_reload_sound+weapon)
 duration=phase==10 and 160 or 100+reloadTicks
 seen={};started=false;step=0
 for i=0,7 do wr(sym.a_flags+i,i==0 and 0xC8 or 0);wr(sym.a_inp+i,0);wr(sym.a_turn+i,0);wr(sym.a_strafe+i,0) end
 wr(sym.a_w0,weapon);wr(sym.a_w1,255);wr(sym.a_mag0,phase==10 and 100 or (energy==0 and 1 or 0));wr(sym.a_res0,255)
 for _,name in ipairs({'a_cool','a_reload','a_wpose','a_charge','a_carry','a_zoom'}) do wr(sym[name],0) end
 wr(sym.aw_on,0);wr(sym.gm_over,0)
end
local function finish_case()
 if phase<10 then
  if energy==0 then
   check(started,'reload never started');check(rd(sym.a_reload)==0,'reload did not finish')
   check(rd(sym.a_mag0)==capacity,string.format('reload magazine transfer %d expected%d',rd(sym.a_mag0),capacity))
   check(rd(sym.a_res0)==256-capacity,'reload reserve transfer incorrect')
   check(seen[desired],'reload sample did not reach DMC playback')
   reloads=reloads+1;if seen[desired] then reloadSounds=reloadSounds+1 end
  else
   check(not started and rd(sym.a_reload)==0,'energy weapon accepted manual reload')
   check(rd(sym.a_mag0)==0 and rd(sym.a_res0)==255,'energy reload changed ammunition')
   rejected=rejected+1
  end
 else
  check(seen[sym.DMC_CHARGE_START],'charge-start sample did not reach playback')
  check(seen[sym.DMC_CHARGE_FIRE],'charged release sample did not reach playback')
  check(hold,'charge-hold cue did not acquire its APU channel')
 end
end
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 if phase<0 then phase=0;init()
 elseif step>=duration then
  finish_case();phase=phase+1
  if phase==11 then
   local f=assert(io.open(out..'/result.json','w'))
   f:write(string.format('{"weapons":10,"failures":%d,"reloads":%d,"energy_reloads_rejected":%d,"reload_sample_starts":%d,"sample_byte_checks":%d,"charge_start":%d,"charge_release":%d,"charge_hold_channel":%d,"frames":%d}',
    failures,reloads,rejected,reloadSounds,sampleChecks,seen[sym.DMC_CHARGE_START] and 1 or 0,seen[sym.DMC_CHARGE_FIRE] and 1 or 0,hold and 1 or 0,frames))
   f:close();emu.stop(0);return
  end
  init()
 end
 step=step+1;wr(sym.a_hp,255);wr(sym.a_sh,255)
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 if phase<0 or phase>10 or rd(0xF6)~=1 or emu.getState()['cpu.x']~=0 then return end
 local input=0
 if phase<10 and step==61 then input=8 end
 -- The weapon routine decrements the timer first. At one remaining tick the
 -- reload completes before firing, so exercise only ticks still locked after it.
 if phase<10 and step>61 and rd(sym.a_reload)>1 then input=128 end
 if phase==10 and step>=61 and step<=100 then input=128 end
 wr(sym.a_inp,input)
end,emu.callbackType.exec,sym.do_weapons)
emu.addMemoryCallback(function()
 if phase<0 or phase>10 or rd(0xF6)~=1 or emu.getState()['cpu.x']~=0 then return end
 if phase<10 and rd(sym.a_reload)>0 then
  started=true;check(rd(sym.a_mag0)==1,'shot or ammunition change while reloading')
 end
end,emu.callbackType.exec,sym.do_timers)
emu.addEventCallback(function()
 local input={};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  for c in e[3]:gmatch('.') do input[keys[c]]=true end
 end end
 emu.setInput(input,0,0)
end,emu.eventType.inputPolled)
emu.addEventCallback(function() frames=frames+1 end,emu.eventType.endFrame)
