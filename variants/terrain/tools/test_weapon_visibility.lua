local sym,events={},{}
for k,v in os.getenv('VIS_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('VIS_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start,split=os.getenv('VIS_OUT'),tonumber(os.getenv('VIS_START')),os.getenv('VIS_SPLIT')=='1'
local frames,draws,cases,failures,missing,wantedTotal,gotTotal,maxMissing=0,0,0,0,0,0,0,0
local expected={}
local pageCases,shots={},{}
local pixels=os.getenv('VIS_PIXELS')=='1'
local pending=os.getenv('VIS_PENDING')=='1'
local pixelShots,pixelCount={},0
local pixelMetadata=pixels and assert(io.open(out..'/pixels.jsonl','w'))
local captureCount,lastPage,lastFlip,stableFrames=0,-1,-1,0
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function check(ok,why)
 if ok then return end
 failures=failures+1
 if failures<60 then local f=assert(io.open(out..'/failures.log','ab'));f:write(why..'\n');f:close() end
end
emu.addMemoryCallback(function() wr(sym.map_id,tonumber(os.getenv('VIS_MAP') or '0'));wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
local function gun()
 if frames<start then return end
 local player=rd(sym.ov_cam)
 if player==0 then draws=draws+1 end
 if draws==0 then return end -- native P2 may finish a pre-fixture P1 picture after the start time
 local index=math.min(959,draws-1);local weapon=index//96;local pose=(index//32)%3;local walk=index%32
 wr(sym.a_flags+player,0xD8);wr(sym.a_w0+player,weapon);wr(sym.a_wpose+player,0)
 wr(sym.fp_fire_pending+player,pending and pose==1 and weapon+1 or 0)
 wr(sym.a_flash+player,pose==1 and 3 or (pose==2 and 2 or 0))
 if pending and pose==1 then wr(sym.a_flash+player,0) end
 wr(sym.a_reload+player,0);wr(sym.a_cool+player,0);wr(sym.a_charge+player,0);wr(sym.a_carry+player,0)
 wr(sym.a_walk+player,walk);wr(sym.a_zoom+player,0);wr(sym.ov_zoom,0);wr(sym.rad_on+player,0)
 local tableAddress=split and sym.weapon_frame_table_split or sym.weapon_frame_table
 local frameIndex=weapon*4+((pose==2 or pending and pose==1) and 3 or pose)
 local pointer=rd(tableAddress+frameIndex*2)+256*rd(tableAddress+frameIndex*2+1)
 expected[player]={index=index,weapon=weapon,pose=pose,walk=walk,wanted=rd(pointer),first=rd(sym.oam_i)}
 if player==0 then pageCases[rd(sym.oam_ptr+1)]={index=index,weapon=weapon,pose=pose,walk=walk,players={}} end
end
emu.addMemoryCallback(function() if rd(0xF6)==15 and not split then gun() end end,emu.callbackType.exec,sym.fp_draw_s)
emu.addMemoryCallback(function() if rd(0xF6)==32 and split then gun() end end,emu.callbackType.exec,sym.fp_draw_d)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=2 then return end
 local player=rd(sym.ov_cam);local e=expected[player]
 if not e then return end
 local got=(rd(sym.oam_i)-e.first)//4
 cases=cases+1;wantedTotal=wantedTotal+e.wanted;gotTotal=gotTotal+got
 local lost=math.max(0,e.wanted-got);missing=missing+lost;maxMissing=math.max(maxMissing,lost)
 check(e.wanted>0,'empty expected weapon frame')
 if pending then check(rd(sym.fp_fire_pending+player)==0,'pending flash not consumed by a firing picture') end
 check(got==e.wanted,string.format('player%d weapon%d pose%d walk%d: emitted%d expected%d',player,e.weapon,e.pose,e.walk,got,e.wanted))
 check(rd(sym.oam_i)<=rd(sym.oam_lim),'weapon exceeded its OAM allocation')
 local packet=pageCases[rd(sym.oam_ptr+1)]
 if packet then packet.players[player]={first=e.first//4,count=got} end
 expected[player]=nil
end,emu.callbackType.exec,sym.oam_view)
emu.addMemoryCallback(function()
 if pixels or rd(0xF6)~=2 or draws<960 then return end
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"humans":%d,"mode":%d,"cases":%d,"failures":%d,"missing_cells":%d,"max_missing":%d,"expected_cells":%d,"actual_cells":%d,"frames":%d,"captures":%d}',
  rd(sym.cfg_humans),rd(sym.mode),cases,failures,missing,maxMissing,wantedTotal,gotTotal,frames,captureCount));f:close();emu.stop(0)
end,emu.callbackType.exec,sym.oam_end)
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local port=1;for c in e[3]:gmatch('.') do if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 local page,flip=rd(sym.oam_page),rd(sym.flip_count)
 if page==lastPage and flip==lastFlip then stableFrames=stableFrames+1
 else stableFrames=0;lastPage=page;lastFlip=flip end
 local e=pageCases[page]
 if pixels and stableFrames>=2 and e and e.players[0] and
  (not split or e.players[1]) and not pixelShots[e.index] then
  local f=assert(io.open(out..string.format('/case-%03d.png',e.index),'wb'))
  f:write(emu.takeScreenshot());f:close()
  local players={}
  for player=0,(split and 1 or 0) do
   local p=e.players[player]
   players[#players+1]=string.format('{"player":%d,"first":%d,"count":%d}',player,p.first,p.count)
  end
  local sprites={}
  for i=0,63 do
   local values={}
   for n=0,3 do values[#values+1]=emu.read(i*4+n,emu.memType.nesSpriteRam) end
   sprites[#sprites+1]='['..table.concat(values,',')..']'
  end
  pixelMetadata:write(string.format('{"index":%d,"weapon":%d,"pose":%d,"walk":%d,"players":[%s],"oam":[%s]}\n',
   e.index,e.weapon,e.pose,e.walk,table.concat(players,','),table.concat(sprites,',')))
  pixelMetadata:flush();pixelShots[e.index]=true;pixelCount=pixelCount+1
 end
 if pixels and draws>=960 and pixelCount==960 then
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"humans":%d,"mode":%d,"cases":%d,"failures":%d,"missing_cells":%d,"max_missing":%d,"expected_cells":%d,"actual_cells":%d,"frames":%d,"captures":%d,"pixel_captures":%d}',
   rd(sym.cfg_humans),rd(sym.mode),cases,failures,missing,maxMissing,wantedTotal,gotTotal,frames,captureCount,pixelCount))
  f:close();pixelMetadata:close();emu.stop(0)
 end
 -- The first frame after a late DMA can still contain the old picture. Wait
 -- until a complete picture has used the same displayed sprite page.
 if stableFrames>=2 and e and e.weapon<2 and e.pose<2 and
  (e.walk==0 or e.walk==8 or e.walk==24) and not shots[e.index] then
  local f=assert(io.open(out..string.format('/w%d-p%d-walk%02d.png',e.weapon,e.pose,e.walk),'wb'))
  f:write(emu.takeScreenshot());f:close();shots[e.index]=true;captureCount=captureCount+1
 end
end,emu.eventType.endFrame)
