-- Inventory access test. Only cfg setup, match end and death fixture writes;
-- never write aw_on/aw_all/aw_tot, weapon IDs, ammunition or controller latches.
local out=os.getenv('CYCLE_OUT')
local split=os.getenv('CYCLE_SPLIT')=='1'
local syms,events,oracle,physical={},{},{},{}
for k,v in os.getenv('CYCLE_SYMS'):gmatch('([%w_]+)=(%d+)') do syms[k]=tonumber(v) end
for a,b,s in os.getenv('CYCLE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local function parse(s,t)
 for row in (s..';'):gmatch('(.-);') do local r={};for n in row:gmatch('%d+') do r[#r+1]=tonumber(n) end;t[#t+1]=r end
end
parse(os.getenv('CYCLE_ORACLE'),oracle);parse(os.getenv('CYCLE_PHYSICAL'),physical)
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local frames,match,failures,checks,completed=0,0,0,0,0
local buttons={{},{}}
local runner,transition=nil,nil
local trace=assert(io.open(out..'/trace.txt','w'))
local function check(ok,msg)
 checks=checks+1
 if not ok then failures=failures+1;trace:write('match '..match..': '..msg..'\n');trace:flush() end
end
local ticks,polls,edges=0,0,0
local target=assert(tonumber(os.getenv('CYCLE_TARGET')))
local frameBudget=assert(tonumber(os.getenv('CYCLE_FRAME_BUDGET')))
local ammo={};parse(os.getenv('CYCLE_AMMO'),ammo)
local spawned={}
-- Only endFrame resumes the runner. Catch-up CPU game ticks cannot replace
-- the requested state before an actual input poll. Every press and release
-- spans at least two physical polls/frames AND observed logic ticks.
local function sleep(n)
 local untilTick=ticks+n
 repeat coroutine.yield() until ticks>=untilTick
end
local function phase(p,b,n)
 local f,t,q=frames,ticks,polls
 buttons[p+1]=b
 repeat coroutine.yield() until frames-f>=2 and polls-q>=2 and ticks-t>=n
end
local function input(p,b,n) phase(p,b,n);phase(p,{},16) end
local function total(p,w)
 if rd(syms.a_w0+p)==w then return rd(syms.a_mag0+p)+rd(syms.a_res0+p) end
 if rd(syms.cfg_allwpn)==0 and (rd(syms.aw_all)&1)==0 then
  if rd(syms.a_w1+p)==w then return rd(syms.a_mag1+p)+rd(syms.a_res1+p) end
  return 0
 end
 local mask=(w==0 and 2 or (w==8 and 4 or 0)) << (p*2)
 return rd(syms.aw_tot+p*10+w)+((rd(syms.aw_all)&mask)~=0 and 256 or 0)
end
local function inventory(p)
 local r={};for w=0,9 do r[w]=total(p,w) end;return r
end
-- THREE-MODE specification; replaces the superseded OFF=map-cycle oracle.
local function expected(map,mode)
 local r={[0]=true,[1]=true}
 if mode==1 then for _,w in ipairs(oracle[map+1]) do r[w]=true end end
 if mode==2 then for w=0,9 do r[w]=true end end
 return r
end
local function pickups(map)
 local ids=physical[map+1]
 check(rd(syms.item_n)==#ids,'physical item count changed')
 for j,v in ipairs(ids) do check(rd(syms.it_id+j-1)==v,'physical item ID changed at slot '..(j-1)) end
end
local pickupRounds={{},{}}
local itemBefore={}
local function pickupCount(p,w) return pickupRounds[p+1][w] or 0 end
emu.addMemoryCallback(function()
 if rd(syms.cur_bank_a000)~=1 then return end
 local p=emu.getState()['cpu.x']
 if p and p<2 then itemBefore[p]=inventory(p) end
end,emu.callbackType.exec,syms.take_item)
emu.addMemoryCallback(function()
 if rd(syms.cur_bank_a000)~=1 then return end
 local p=emu.getState()['cpu.x']
 if not p or p>=2 or not itemBefore[p] then return end
 for w=0,9 do
  local delta=total(p,w)-itemBefore[p][w]
  if delta>0 then pickupRounds[p+1][w]=pickupCount(p,w)+delta end
 end
 itemBefore[p]=nil
end,emu.callbackType.exec,syms.taken)
local function cycle(p,wanted,label)
 local seen={};local before=inventory(p);local picked={}
 for w=0,9 do picked[w]=pickupCount(p,w) end
 for _=1,10 do
  local w=rd(syms.a_w0+p);seen[w]=true
  input(p,{select=true},2)
 end
 -- Ten presses may not wrap a map set whose cardinality doesn't divide ten.
 for w=0,9 do
  check((seen[w] or false)==(wanted[w] or false),label..' player '..p..' ID '..w..' access mismatch')
  local expectedRounds=before[w]+pickupCount(p,w)-picked[w]
  check(total(p,w)==expectedRounds,label..' cycle changed rounds ID '..w..' expected '..expectedRounds..' got '..total(p,w))
 end
 local n=0;for _ in pairs(wanted) do n=n+1 end
 local start=rd(syms.a_w0+p)
 for _=1,n do input(p,{select=true},2) end
 check(rd(syms.a_w0+p)==start,label..' wrap failed')
 -- Real radial W = previous; E = next. Holding opens the ring, release runs it.
 input(p,{select=true,left=true},18)
 input(p,{select=true,right=true},18)
 check(rd(syms.a_w0+p)==start,label..' previous/next round trip failed')
end
local function run_match()
 sleep(20)
 local map=(match-1)//3
 local mode=(match-1)%3
 check(rd(syms.map_id)==map,'configured map not loaded')
 check(rd(syms.cfg_allwpn)==mode,'saved/menu configuration changed')
 if mode==0 then
  check(rd(syms.a_w0)==0 and rd(syms.a_w1)==1,'normal two-slot starting inventory')
  for p=0,(split and 1 or 0) do check(spawned[p]==true,'missing raw starting-loadout boundary player '..p) end
 end
 check(rd(syms.cfg_humans)==(split and 2 or 1),'human count mismatch')
 if split then check(rd(syms.a_flags+1)&0xC0==0xC0,'player 2 is not a live human') end
 check((rd(syms.aw_all)&1)==0,'radial override leaked across matches')
 pickups(map)
 local want=expected(map,mode)
 cycle(0,want,'spawn')
 if split then cycle(1,want,'spawn') end
 if match==1 then
  -- Return naturally to AR, then exhaust it through real fire and automatic
  -- reload. This also checks independent human inventories in true split play.
  for _=1,10 do if rd(syms.a_w0)==0 then break end;input(0,{select=true},2) end
  local p2=split and inventory(1) or nil
  local bound=ticks+assert(tonumber(os.getenv('CYCLE_DEPLETION')))
   buttons[1]={a=true}
   repeat sleep(1) until total(0,0)==0 or ticks>=bound
   phase(0,{},16)
  check(total(0,0)==0,'AR did not deplete through fire/reload')
  local after=inventory(0)
  for _=1,12 do input(0,{select=true},2) end
  for w=0,9 do check(total(0,w)==after[w],'depleted cycling refilled ID '..w) end
  if split then for w=0,9 do check(total(1,w)==p2[w],'P1 changed P2 ammunition') end end
 end
 -- Ordinary death/respawn path; no give_loadout/aw_fill injection.
 for p=0,(split and 1 or 0) do
  wr(syms.a_flags+p,rd(syms.a_flags+p)&0x7F);wr(syms.a_hp+p,0);wr(syms.a_resp+p,3)
 end
 sleep(25)
 cycle(0,want,'respawn')
 if split then cycle(1,want,'respawn') end
 pickups(map)
 if match==1 then
  -- Explicit radial NW ALL GUNS overrides MAP DEFAULT for this match only.
  local other=split and inventory(1) or nil
  local hp,sh=rd(syms.a_hp+1),rd(syms.a_sh+1)
  input(0,{select=true,up=true,left=true},18)
  if split then
   for w=0,1 do check(total(1,w)==other[w],'global override changed P2 owned rounds ID '..w) end
   check(rd(syms.a_hp+1)==hp and rd(syms.a_sh+1)==sh,'global override healed P2')
  end
  if split then cycle(1,expected(map,2),'radial override P2') end
  cycle(0,expected(map,2),'radial override')
  check(rd(syms.cfg_allwpn)==0,'radial override overwrote saved option')
 end
 completed=completed+1
 wr(syms.gm_over,1)
 transition=frames
end
emu.addMemoryCallback(function()
 if rd(syms.cur_bank_a000)~=syms.apply_bank then return end
 match=match+1
 if match>target then error('unexpected extra match') end
 spawned={}
 wr(syms.cfg_map,(match-1)//3)
 wr(syms.cfg_allwpn,(match-1)%3)
 wr(syms.cfg_weapons,0);wr(syms.cfg_bots,0)
 wr(syms.cfg_time_limit,0);wr(syms.cfg_score_limit,99);wr(syms.cfg_type,0)
 transition=nil;buttons={{},{}}
 runner=coroutine.create(run_match)
end,emu.callbackType.exec,syms.apply_cfg)
emu.addMemoryCallback(function()
 if rd(syms.cur_bank_a000)==1 then ticks=ticks+1 end
end,emu.callbackType.exec,syms.game_tick)
-- aw_fill entry is the ordinary give_loadout tail, before physical pickup
-- scanning or sandbox generosity. Read CPU.X, never write it or call loadout.
emu.addMemoryCallback(function()
 if rd(syms.cur_bank_a000)~=1 or match==0 then return end
 local p=emu.getState()['cpu.x']
 if not p or p>=(split and 2 or 1) then return end
 for slot=0,1 do
  local w=rd(syms[slot==0 and 'a_w0' or 'a_w1']+p)
  local expected=ammo[w+1]
  check(expected~=nil,'invalid raw loadout ID')
  if expected then
   check(rd(syms[slot==0 and 'a_mag0' or 'a_mag1']+p)==expected[1],'raw starting magazine player '..p..' ID '..w)
   check(rd(syms[slot==0 and 'a_res0' or 'a_res1']+p)==expected[2],'raw starting reserve player '..p..' ID '..w)
  end
 end
 spawned[p]=true
end,emu.callbackType.exec,syms.aw_fill)
local function finish()
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"matches":%d,"checks":%d,"failures":%d,"split":%s,"frames":%d,"logic_ticks":%d,"input_polls":%d,"input_edges":%d}',completed,checks,failures,tostring(split),frames,ticks,polls,edges));f:close();trace:close();emu.stop(0)
end
local lastInput=''
emu.addEventCallback(function()
 polls=polls+1
 local p,q={},{}
 if match==0 then
  local keys={T='start',A='a',D='down'}
  for _,e in ipairs(events) do if frames>=e[1] and frames<=e[2] then
   local target=p
   for c in e[3]:gmatch('.') do if c=='P' then target=q elseif keys[c] then target[keys[c]]=true end end
  end end
 elseif transition then
  local d=frames-transition
  if d>=400 and d<408 then p={a=true} end
  if d>=650 and d<658 then p={start=true} end
 else p=buttons[1];q=buttons[2] end
 local state=''
 for _,b in ipairs({p,q}) do for _,key in ipairs({'select','left','right','up','a','start'}) do state=state..(b[key] and '1' or '0') end end
 if state~=lastInput then
  edges=edges+1;lastInput=state
  local f=io.open(out..'/input-edges.txt','a')
  f:write(string.format('%d %d %d %s\n',frames,ticks,polls,state));f:close()
 end
 emu.setInput(p,0,0);emu.setInput(q,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if completed==target then finish();return end
 if runner and coroutine.status(runner)~='dead' then
  local ok,err=coroutine.resume(runner)
  if not ok then trace:write(tostring(err)..'\n');trace:flush();error(err) end
 end
 if transition and frames-transition>1400 then check(false,'postgame/menu restart timeout');finish();return end
 if frames>frameBudget then check(false,'cycle test timeout');finish() end
end,emu.eventType.endFrame)
