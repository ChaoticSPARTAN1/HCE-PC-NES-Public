-- Explicit ammo/pose/health/timer/death fixtures, not access proof.
-- Never write aw_on/aw_all/aw_tot or CPU registers. Menus, Select, radial,
-- pickups, reload and respawn run normally; only cfg is a match setup fixture.
local out=os.getenv('INV_OUT')
local s,events={},{}
for k,v in os.getenv('INV_SYMS'):gmatch('([%w_]+)=(%d+)') do s[k]=tonumber(v) end
for a,b,k in os.getenv('INV_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),k} end
local function numbers(name) local t={};for n in os.getenv(name):gmatch('%d+') do t[#t+1]=tonumber(n) end;return t end
local mag,res,pick,energy=numbers('INV_MAG'),numbers('INV_RES'),numbers('INV_PICK'),numbers('INV_ENERGY')
local startmag,startres=numbers('INV_STARTMAG'),numbers('INV_STARTRES')
local safe=numbers('INV_SAFE')
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local trace=assert(io.open(out..'/trace.txt','w'))
local checks,failures,frames,polls,ticks,match,completed=0,0,0,0,0,0,0
local buttons,runner,transition={{},{}},nil,nil
local spawned,promoted={},0
local function check(ok,msg)
 checks=checks+1;if not ok then failures=failures+1;trace:write('case '..match..': '..msg..'\n');trace:flush() end
end
local function mask(p,w) return (w==0 and 2 or (w==8 and 4 or 0)) << (p*2) end
local function hidden(p,w) return rd(s.aw_tot+10*p+w)+((rd(s.aw_all)&mask(p,w))~=0 and 256 or 0) end
local function total(p,w)
 if rd(s.a_w0+p)==w then return rd(s.a_mag0+p)+rd(s.a_res0+p) end
 if rd(s.aw_on)==0 then if rd(s.a_w1+p)==w then return rd(s.a_mag1+p)+rd(s.a_res1+p) end;return 0 end
 return hidden(p,w)
end
local function inventory(p) local t={};for w=0,9 do t[w]=total(p,w) end;return t end
local function same(p,b,label)
 for w=0,9 do check(total(p,w)==b[w],label..' human '..p..' ID '..w..' expected '..b[w]..' got '..total(p,w)) end
end
local function sleep(n) local t=ticks;repeat coroutine.yield() until ticks-t>=n end
local function phase(p,b,n)
 local t,f,q=ticks,frames,polls;buttons[p+1]=b
 repeat coroutine.yield() until ticks-t>=n and frames-f>=2 and polls-q>=2
end
local function input(p,b,n) phase(p,b,n);phase(p,{},16) end
local function pose(p,x,y)
 wr(s.a_xh+p,x);wr(s.a_yh+p,y);wr(s.a_xl+p,128);wr(s.a_yl+p,128)
end
local function park(p) pose(p,safe[1+2*p],safe[2+2*p]) end
local function select(p,w)
 for _=1,11 do if rd(s.a_w0+p)==w then return end;input(p,{select=true},2) end
 check(false,'cannot select ID '..w)
end
local function cycle(p)
 local before=inventory(p);local other=inventory(1-p)
 for _=1,10 do input(p,{select=true},2) end
 same(p,before,'round trip');same(1-p,other,'other-human independence')
 for w=0,9 do
  if energy[w+1]~=0 then check(total(p,w)<=100,'energy exceeds100 ID '..w) end
 end
 check((rd(s.aw_all)&mask(p,rd(s.a_w0+p)))==0,'equipped high flag not cleared')
end
-- Observe promotion atomically: no normal per-tick timer evolution can mask a
-- reset of the uninvoking player's equipped state, health or control timers.
local saved={}
local fields={'a_w0','a_mag0','a_res0','a_hp','a_sh','a_reload','a_charge','a_cool','a_stimer','a_btimer','a_zoom','a_wpose','rad_on','rad_dir','sx_tim','tick_ext'}
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)~=1 then return end
 saved={}
 for p=0,1 do
  saved[p]={w=rd(s.a_w1+p),n=rd(s.a_mag1+p)+rd(s.a_res1+p)}
  for _,f in ipairs(fields) do saved[p][f]=rd(s[f]+p) end
 end
end,emu.callbackType.exec,s.aw_promote_humans)
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)~=1 then return end
 promoted=promoted+1
 for p=0,1 do
  for _,f in ipairs(fields) do check(rd(s[f]+p)==saved[p][f],'promotion reset human '..p..' '..f) end
  check(hidden(p,saved[p].w)==saved[p].n,'secondary migration lost rounds human '..p)
  check(rd(s.a_w1+p)==255,'second slot not migrated')
 end
end,emu.callbackType.exec,s.aw_promote_done)
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)~=1 or match==0 then return end
 local p=emu.getState()['cpu.x'];if not p or p>=2 then return end
 for slot=0,1 do
  local w=rd(s[slot==0 and 'a_w0' or 'a_w1']+p)
  check(rd(s[slot==0 and 'a_mag0' or 'a_mag1']+p)==startmag[w+1],'raw nondefault magazine mismatch')
  check(rd(s[slot==0 and 'a_res0' or 'a_res1']+p)==startres[w+1],'raw nondefault reserve mismatch')
 end
 spawned[p]=(spawned[p] or 0)+1
end,emu.callbackType.exec,s.aw_fill)
local function pickup(p,w)
 local slot=nil
 for i=0,rd(s.item_n)-1 do if rd(s.it_id+i)==w and rd(s.it_tmr+i)==0 then slot=i;break end end
 check(slot~=nil,'missing actual physical pickup ID '..w);if not slot then return end
 local before=total(p,w);local cap=mag[w+1]+res[w+1]
 local expected=math.min(cap,before+mag[w+1]+pick[w+1])
 pose(p,rd(s.it_x+slot),rd(s.it_y+slot))
 local bound=ticks+80
 repeat sleep(1) until total(p,w)==expected or ticks>=bound
 park(p)
 check(total(p,w)==expected,'wide pickup did not conserve/clamp human '..p..' ID '..w..' expected '..expected..' got '..total(p,w))
 check(rd(s.it_tmr+slot)>0,'pickup not actually consumed')
end
local modes={0,0,0,0,1,2,0}
local function run()
 sleep(20);park(0);park(1);sleep(2)
 check((rd(s.aw_all)&1)==0,'override leaked across match restart')
 for p=0,1 do check(spawned[p]~=nil,'missing actual loadout boundary') end
 if match<=4 then
  -- Legitimate NORMAL slots, including total256 whose low byte is zero.
  -- Distinct health/timers are fixtures; no hidden storage or mode injection.
  for p=0,1 do
   local w=p==0 and 0 or 8;local second=p==0 and 8 or 0
   local n=(match==2 and 300 or (match==3 and mag[w+1]+res[w+1] or 256))
   local n1=match==3 and mag[second+1]+res[second+1] or n
   wr(s.a_w0+p,w);wr(s.a_mag0+p,mag[w+1]);wr(s.a_res0+p,n-mag[w+1])
   wr(s.a_w1+p,second);wr(s.a_mag1+p,mag[second+1]);wr(s.a_res1+p,n1-mag[second+1])
   wr(s.a_hp+p,61-13*p);wr(s.a_sh+p,22+11*p)
   wr(s.a_reload+p,70+9*p);wr(s.a_charge+p,5+p);wr(s.a_cool+p,3+2*p)
  end
  local before={inventory(0),inventory(1)}
  input(0,{select=true,up=true,left=true},18)
  check(promoted==match,'normal migration did not run once')
  for p=0,1 do for _,w in ipairs({0,8}) do check(total(p,w)==before[p+1][w],'owned total lost at promotion human '..p..' ID '..w) end end
  cycle(0);cycle(1)
  if match==1 or match==4 then
   -- Two distinct cases qualify hidden AND equipped map pickup paths.
   for p=0,1 do
    local w=(match==1 and (p==0 and 8 or 0) or (p==0 and 0 or 8))
    if match==4 then select(p,w) else select(p,p==0 and 0 or 8) end
    pickup(p,w)
   end
   cycle(0);cycle(1)
  end
  local beforeGrant={inventory(0),inventory(1)}
  for _=1,2 do input(0,{select=true,up=true,left=true},18);input(1,{select=true,up=true,left=true},18) end
  for p=0,1 do for w=0,9 do check(total(p,w)>=beforeGrant[p+1][w],'repeated radial grant decreased owned rounds') end end
  cycle(0);cycle(1)
  if match==1 then
   -- Actual firing + automatic reload depletes a high total, never wraps/refills.
   select(0,0);local other=inventory(1);local bound=ticks+12000
   buttons[1]={a=true}
   repeat sleep(1) until total(0,0)==0 or ticks>=bound
   phase(0,{},16)
   check(total(0,0)==0,'high AR did not deplete through fire/reload')
   same(1,other,'depletion independence')
   for _=1,12 do input(0,{select=true},2) end
   check(total(0,0)==0,'empty high total revived on switch')
  end
 elseif match==5 or match==6 then
  -- Configured Short Range has a source-derived 300-round flame secondary.
  for p=0,1 do
   check(total(p,8)==startmag[9]+startres[9] or (match==6 and total(p,8)==mag[9]+res[9]),'Short Range flame total not lossless')
   select(p,8);cycle(p)
  end
 else
  check(rd(s.aw_all)==0,'normal restart leaked hidden high flags')
  check(rd(s.a_w1)==1 and rd(s.a_w1+1)==1,'mode change did not restore normal slots')
 end
 if match<7 then
  -- Death/respawn of only P0 must not reset P1's flags or ammunition.
  local other=inventory(1);local count=spawned[0]
  wr(s.a_flags,rd(s.a_flags)&0x7F);wr(s.a_hp,0);wr(s.a_resp,3)
  sleep(25);park(0)
  check(spawned[0]>count,'ordinary respawn missing')
  same(1,other,'respawn independence')
  for p=0,1 do for w=0,9 do check(total(p,w)<=mag[w+1]+res[w+1],'respawn capacity exceeded') end end
 end
 completed=completed+1;wr(s.gm_over,1);transition=frames
end
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)~=s.apply_bank then return end
 match=match+1;spawned={}
 wr(s.cfg_map,tonumber(os.getenv('INV_MAP')));wr(s.cfg_allwpn,modes[match])
 wr(s.cfg_weapons,(match==5 or match==6) and 8 or 0);wr(s.cfg_bots,0)
 wr(s.cfg_time_limit,0);wr(s.cfg_score_limit,99);wr(s.cfg_type,0)
 transition=nil;buttons={{},{}};runner=coroutine.create(run)
end,emu.callbackType.exec,s.apply_cfg)
emu.addMemoryCallback(function() if rd(s.cur_bank_a000)==1 then ticks=ticks+1 end end,emu.callbackType.exec,s.game_tick)
local done=false
local function finish()
 if done then return end;done=true
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"matches":%d,"checks":%d,"failures":%d,"frames":%d,"logic_ticks":%d,"input_polls":%d,"promotions":%d}',completed,checks,failures,frames,ticks,polls,promoted))
 f:close();trace:close();emu.stop(0)
end
emu.addEventCallback(function()
 polls=polls+1;local p,q={},{}
 if match==0 then
  local keys={T='start',A='a',D='down'}
  for _,e in ipairs(events) do if frames>=e[1] and frames<=e[2] then
   local target=p;for c in e[3]:gmatch('.') do if c=='P' then target=q elseif keys[c] then target[keys[c]]=true end end
  end end
  -- Script ends in lobby; START launches the first ordinary match.
  if frames>=780 and frames<788 then p={start=true} end
 elseif transition then
  local d=frames-transition;if d>=400 and d<408 then p={a=true} end;if d>=650 and d<658 then p={start=true} end
 else p=buttons[1];q=buttons[2] end
 emu.setInput(p,0,0);emu.setInput(q,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if completed==7 then finish();return end
 if runner and coroutine.status(runner)~='dead' then
  local ok,err=coroutine.resume(runner);if not ok then check(false,tostring(err));finish() end
 end
 if frames>110000 or (transition and frames-transition>1400) then check(false,'overflow timeout');finish() end
end,emu.eventType.endFrame)
