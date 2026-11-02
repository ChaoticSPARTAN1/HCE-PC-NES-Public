-- Actual controller lobby/persistence test. Deliberately NO emu.write calls.
local out=os.getenv('INV_OUT')
local s,events={},{}
for k,v in os.getenv('INV_SYMS'):gmatch('([%w_]+)=(%d+)') do s[k]=tonumber(v) end
for a,b,k in os.getenv('INV_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),k} end
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function readstr(p)
 local t={};for i=0,40 do local b=rd(p+i);if b==0 then break end;t[#t+1]=string.char(b) end;return table.concat(t)
end
local trace=assert(io.open(out..'/trace.txt','w'))
local checks,failures,frames,polls,updates=0,0,0,0,0
local buttons,runner={},nil
local labels,hints={},{}
local expected=tonumber(os.getenv('INV_EXPECT'))
local skill=tonumber(os.getenv('INV_SKILL'))
local reboot=os.getenv('INV_REBOOT')=='1'
local label={'INVENTORY: MAP DEFAULT','INVENTORY: MAP CYCLE','INVENTORY: SANDBOX'}
local hint={'TWO SLOTS / NORMAL PICKUPS','SELECT CYCLES MAP WEAPONS','ALL 10 / EXTRA START AMMO'}
local function check(ok,msg)
 checks=checks+1;if not ok then failures=failures+1;trace:write(msg..'\n');trace:flush() end
end
local function mode()
 local v=rd(s.st_skill);if v&0x80~=0 then return 0 elseif v&0x40~=0 then return 2 else return 1 end
end
local function sleep(n) local f=frames;repeat coroutine.yield() until frames-f>=n end
local function phase(b,n)
 local p,f,u=polls,frames,updates;buttons=b
 repeat coroutine.yield() until polls-p>=2 and frames-f>=n and updates-u>=2
end
local function tap(key) phase({[key]=true},3);phase({},12) end
local function verify(m)
 check(mode()==m,'controller inventory mode expected '..m)
 check((rd(s.st_skill)&3)==skill,'bot skill changed by inventory')
 check(labels[label[m+1]]==true,'label did not reach actual text renderer mode '..m)
 check(hints[hint[m+1]]==true,'hint did not reach actual text renderer mode '..m)
end
local function run()
 sleep(20)
 check(mode()==expected,'loaded/default mode mismatch')
 check((rd(s.st_skill)&3)==skill,'loaded bot skill mismatch')
 check((rd(s.st_skill)&0x3C)==0,'invalid encoding was not normalized')
 local row=rd(s.cfg_teams)==0 and 2 or rd(s.st_humans)+2
 for _=1,8 do if rd(s.ui_sel)==row then break end;tap('down') end
 check(rd(s.ui_sel)==row,'inventory row not selected by controller')
 sleep(20);verify(expected)
 if not reboot then
  local m=expected
  -- Both full wraps, checking each actual render/hint; not cfg injection.
  for _,key in ipairs({'right','right','right','left','left','left'}) do
   labels={};hints={};tap(key);m=(m+(key=='right' and 1 or 2))%3;verify(m)
  end
  -- Adjacent bot-skill control still works and preserves inventory bits.
  tap('up');tap('right');check((rd(s.st_skill)&3)==(skill+1)%4,'skill right broken')
  check(mode()==m,'skill control changed inventory')
  tap('left');tap('down');check((rd(s.st_skill)&3)==skill,'skill left broken')
  while m~=2 do tap('right');m=(m+1)%3 end
 end
 verify(2)
 -- START runs cfg_build and save_commit; read the result in real gameplay.
 phase({start=true},3);buttons={}
end
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)~=5 then return end
 updates=updates+1
 if not runner then runner=coroutine.create(run) end
end,emu.callbackType.exec,s.upd_pregame)
for _,spec in ipairs({{'text_big',labels},{'text_small_pad',hints}}) do
 local name=spec[1]
 emu.addMemoryCallback(function()
  if rd(s.cur_bank_a000)~=5 then return end
  local p=rd(s.ui_ptr)+256*rd(s.ui_ptr+1)
  local str=readstr(p)
  if name=='text_big' then labels[str]=true else hints[str]=true end
 end,emu.callbackType.exec,s[name])
end
local done=false
local function finish()
 if done then return end;done=true
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"checks":%d,"failures":%d,"frames":%d,"input_polls":%d,"menu_updates":%d,"loaded_mode":%d,"selected_mode":2,"cold_process":%s}',checks,failures,frames,polls,updates,expected,tostring(reboot)))
 f:close();trace:close();emu.stop(0)
end
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)~=1 or not runner then return end
 check(rd(s.cfg_allwpn)==2,'actual cfg_build did not select sandbox')
 check(rd(s.cfg_bot_skill)==skill,'cfg bot skill mismatch')
 local fresh=skill==1
 check(rd(s.cfg_controls)==(fresh and 0 or 0x11),'profile1 controls/pistol changed')
 check(rd(s.cfg_p2_controls)==0,'profile2 controls/pistol changed')
 check(rd(s.cfg_rumble)==(fresh and 0 or 3),'profile1 rumble changed')
 check(rd(s.cfg_p2_rumble)==(fresh and 0 or 2),'profile2 rumble changed')
 check(rd(s.cfg_sens)==(fresh and 3 or 2),'profile1 sensitivity changed')
 check(rd(s.cfg_p2_sens)==3,'profile2 sensitivity changed')
 finish()
end,emu.callbackType.exec,s.game_tick)
emu.addEventCallback(function()
 polls=polls+1
 local b={}
 if not runner then
  local keys={T='start',A='a',D='down'}
  for _,e in ipairs(events) do if frames>=e[1] and frames<=e[2] then for c in e[3]:gmatch('.') do if keys[c] then b[keys[c]]=true end end end end
 else b=buttons end
 emu.setInput(b,0,0);emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if runner and coroutine.status(runner)~='dead' then
  local ok,err=coroutine.resume(runner);if not ok then check(false,tostring(err));finish() end
 end
 if frames>6000 then check(false,'UI timeout');finish() end
end,emu.eventType.endFrame)
