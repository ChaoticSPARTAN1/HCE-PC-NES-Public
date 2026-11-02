-- Real controller flow. The only RAM write is the documented match-end fixture.
local out=assert(os.getenv('SOURCE_FLOW_OUT'))
local e=dofile(out..'/flow.lua')
local s=e.labels
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
local checks,failures,frames,polls=0,{},0,0
local stage='boot'
local buttons={}
local runner=nil
local frontends,postgames,gameTicks,stopCalls,shots=0,0,0,0,0
local starts,streamFetches,streamState,rate=0,0,0,0
local active=false
local expectedHumans=e.control=='split' and 2 or 1
local firstGameFrame=nil
local returned=false
local endFixture=false
local done=false
local mapperSelect,r7Bank,r7Checks,cueReads=0,nil,0,0
local function check(ok,msg)
 checks=checks+1
 if not ok then failures[#failures+1]=msg end
end
local function finish()
 if done then return end;done=true
 if e.source_effects_r7 then
  check(r7Checks>100,'insufficient R7 restoration checks')
  check(cueReads>0,'source cue bank never read')
 end
 local f=assert(io.open(out..'/result.json','w'))
 f:write('{"pass":',#failures==0 and 'true' or 'false',',"checks":',checks,',"frames":',frames,',"input_polls":',polls,
 ',"r7_checks":',r7Checks,',"source_cue_reads":',cueReads,',"source_starts":',starts,',"source_stop_calls":',stopCalls,',"game_ticks":',gameTicks,',"weapon_audio_requests":',shots,
 ',"frontends":',frontends,',"postgames":',postgames,',"restart_fetches":',streamFetches,
 ',"expected_humans":',expectedHumans,',"actual_humans":',rd(s.cfg_humans),',"mode":',rd(s.mode),
 ',"zapper_device":',rd(0x071A),',"match_end_fixture":',endFixture and 'true' or 'false',',"stage":',string.format('%q',stage),',"failures":[')
 for i,msg in ipairs(failures) do if i>1 then f:write(',') end;f:write(string.format('%q',msg)) end
 f:write(']}');f:close();emu.stop(#failures==0 and 0 or 1)
end
local function wait(n)
 local start=frames
 repeat coroutine.yield() until frames-start>=n
end
local function phase(b,n)
 buttons=b;local p,f=polls,frames
 repeat coroutine.yield() until frames-f>=n and polls-p>=2
 buttons={}
end
local function shot(name)
 local f=assert(io.open(out..'/'..name..'.png','wb'));f:write(emu.takeScreenshot());f:close()
end
local function run()
 stage='lobby'
 wait(30)
 check(rd(s.st_humans)==expectedHumans,'actual lobby human count')
 check(streamState==1 and starts>=1,'original menu stream not active in lobby')
 if e.control=='zapper' then check(rd(0x071A)==1,'actual Zapper model not detected') end
 shot('lobby')
 stage='start'
 phase({start=true},12)
 local deadline=frames+1800
 repeat coroutine.yield() until firstGameFrame or frames>deadline
 check(firstGameFrame~=nil,'actual controller start did not reach game')
 if not firstGameFrame then finish();return end
 check(rd(s.cfg_humans)==expectedHumans,'game human count changed')
 check(rd(s.mode)==expectedHumans,'game entered wrong solo/split mode')
 check(streamState==0,'source stream owns audio after entering gameplay')
 check((rate&0x80)==0,'source DMC IRQ still enabled in gameplay')
 check(stopCalls>0,'front-end did not explicitly release source audio')
 stage='play'
 wait(45);shot('game')
 phase({a=true},90)
 check(gameTicks>5,'actual gameplay did not advance')
 check(shots>0,'gameplay weapon/announcer audio request not observed')
 check(streamState==0,'source music restarted during gameplay')
 -- A bounded fixture drives the normal game-over/announcer/postgame path.
 endFixture=true;wr(s.gm_over,1);stage='postgame'
 deadline=frames+1800
 repeat coroutine.yield() until postgames>0 or frames>deadline
 check(postgames>0,'normal match end did not reach postgame')
 if postgames==0 then finish();return end
 wait(90);phase({a=true},16);wait(30)
 deadline=frames+1800
 repeat coroutine.yield() until frontends>=2 and starts>=2 or frames>deadline
 check(frontends>=2 and starts>=2,'return to lobby did not restart original menu source')
 if frontends>=2 and starts>=2 then
  stage='returned';returned=true;streamFetches=0;wait(90)
  check(streamFetches>100,'restarted menu did not actually fetch audio')
  check(streamState==1,'restarted menu lost source ownership')
  check(rd(s.cfg_humans)==expectedHumans,'return changed human configuration')
  shot('returned')
 end
 finish()
end
if e.source_effects_r7 then
 emu.addMemoryCallback(function(a,v)
  if a==0x8000 then mapperSelect=v
  elseif a==0x8001 and (mapperSelect&7)==7 then r7Bank=v&63 end
 end,emu.callbackType.write,0x8000,0x8001)
 emu.addMemoryCallback(function()
  if r7Bank then
   r7Checks=r7Checks+1
   if r7Bank~=rd(0xF6) and #failures<20 then check(false,'audio NMI changed interrupted R7 mapping') end
  end
 end,emu.callbackType.exec,s.audio_update_return)
 emu.addMemoryCallback(function() if r7Bank==48 then cueReads=cueReads+1 end end,
  emu.callbackType.read,0xA000,0xBFFF)
end
emu.addMemoryCallback(function(a,v) streamState=v end,emu.callbackType.write,0xE9)
emu.addMemoryCallback(function(a,v)
 if a==0x4010 then rate=v end
 if a==0x4015 then
  if (v&16)==0 then active=false
  elseif streamState==1 and rate==0x80 and not active then starts=starts+1;active=true end
 end
end,emu.callbackType.write,0x4010,0x4015)
emu.addMemoryCallback(function() if returned and streamState==1 then streamFetches=streamFetches+1 end end,
 emu.callbackType.read,0xC000,0xDFFF)
emu.addMemoryCallback(function() if rd(s.cur_bank_a000)==4 then frontends=frontends+1 end end,emu.callbackType.exec,s.ui_frontend)
emu.addMemoryCallback(function() if rd(s.cur_bank_a000)==4 then postgames=postgames+1 end end,emu.callbackType.exec,s.ui_postgame)
emu.addMemoryCallback(function() stopCalls=stopCalls+1 end,emu.callbackType.exec,s.source_menu_stop)
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)==1 and (rd(s.a_flags)&8)~=0 then
  gameTicks=gameTicks+1
  if not firstGameFrame then firstGameFrame=frames end
 end
end,emu.callbackType.exec,s.game_tick)
emu.addMemoryCallback(function() if stage=='play' then shots=shots+1 end end,emu.callbackType.exec,s.dmc_play)
emu.addMemoryCallback(function()
 if rd(s.cur_bank_a000)==5 and not runner then runner=coroutine.create(run) end
end,emu.callbackType.exec,s.upd_pregame)
emu.addEventCallback(function()
 polls=polls+1
 local p1,p2={},{}
 if not runner then
  local keys={T='start',A='a',B='b',D='down',U='up',L='left',R='right'}
  for _,event in ipairs(e.events) do
   if frames>=event.first and frames<=event.last then
    local port2=false
    for c in event.buttons:gmatch('.') do
     if c=='P' then port2=true
     elseif keys[c] then (port2 and p2 or p1)[keys[c]]=true;port2=false end
    end
   end
  end
 else p1=buttons end
 emu.setInput(p1,0,0);if e.control~='zapper' then emu.setInput(p2,0,1) end
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if runner and coroutine.status(runner)~='dead' then
  local ok,err=coroutine.resume(runner)
  if not ok then check(false,tostring(err));finish() end
 end
 if frames>6500 then check(false,'controller/source audio flow timeout');finish() end
end,emu.eventType.endFrame)
