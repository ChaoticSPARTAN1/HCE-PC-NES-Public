local out=os.getenv('MAP_OUT')
local ids,syms,events={},{},{}
for n in os.getenv('MAP_IDS'):gmatch('%d+') do ids[#ids+1]=tonumber(n) end
for k,v in os.getenv('MAP_SYMS'):gmatch('([%w_]+)=(%d+)') do syms[k]=tonumber(v) end
for a,b,s in os.getenv('MAP_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frame,index,start,gameStart=0,0,0,0
local loading,selected=false,0
local rows,expected,failures={},{},0
local badCombos={}
for n in os.getenv('MAP_BAD_COMBOS'):gmatch('%d+') do badCombos[tonumber(n)]=true end
local trace=assert(io.open(out .. '/timing.txt','w'))
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
local function shot(name)
  local f=assert(io.open(out .. '/' .. name .. '.png','wb'));f:write(emu.takeScreenshot());f:close()
end
emu.addMemoryCallback(function()
  index=index+1;start=frame;gameStart=0
  if not ids[index] then error('unexpected extra match') end
  wr(syms.map_id,ids[index])
  if os.getenv('MAP_NO_BOTS')=='1' then wr(syms.init_bots,0) end
  wr(syms.gm_type,tonumber(os.getenv('MAP_GAMETYPE')))
  wr(syms.gm_teams,os.getenv('MAP_GAMETYPE')=='1' and 1 or 0)
  rows[index]={map=ids[index],switches={},displayFrames={},startMin=999,startMax=-1,endMin=999,endMax=-1,missing=0,badTiles=0,captures=0,settled=0}
end,emu.callbackType.exec,syms.start_match)
emu.addMemoryCallback(function()
  if rd(0xF6)~=47 then return end
  loading=true;expected={}
  for i=0,15 do expected[i+1]=rd(syms.pal_buffer+i) end
end,emu.callbackType.exec,syms.ui_loading)
emu.addMemoryCallback(function()
  if rd(0xF6)~=0 or not loading then return end
  loading=false;gameStart=frame
  local r=rows[index];r.palette={}
  r.humans=rd(syms.mode)
  for i=0,15 do
    local value=rd(syms.pal_buffer+i);r.palette[i+1]=value
    if value~=expected[i+1] then failures=failures+1 end
  end
  for f,_ in pairs(r.displayFrames) do
    if not r.switches[f] then r.missing=r.missing+1 end
  end
  trace:write('map ' .. ids[index] .. ' loaded\n');trace:flush()
end,emu.callbackType.exec,syms.render_set_scale)
emu.addMemoryCallback(function()
  if loading and rd(0xF6)==47 and badCombos[emu.getState()['cpu.a']] then rows[index].badTiles=rows[index].badTiles+1 end
end,emu.callbackType.exec,syms.loading_tile_write)
emu.addMemoryCallback(function(_,value) selected=value%8 end,emu.callbackType.write,0x8000)
emu.addMemoryCallback(function(_,value)
  if not loading or selected~=0 then return end
  local s=emu.getState();local line=s['ppu.scanline']
  if line<0 or line>=240 or rd(0xF9)==0 then return end
  local r=rows[index]
  trace:write(string.format('%d line%d dot%d r0=%d fade%d\n',frame,line,s['ppu.cycle'],value,rd(syms.st_pal)));trace:flush()
  if value==0 then
    r.switches[frame]=true;r.startMin=math.min(r.startMin,line);r.startMax=math.max(r.startMax,line)
  else
    r.endMin=math.min(r.endMin,line);r.endMax=math.max(r.endMax,line)
  end
end,emu.callbackType.write,0x8001)
emu.addEventCallback(function()
  local input,second={},{};local buttons={T='start',A='a',D='down',U='up'}
  if index==0 then
    for _,e in ipairs(events) do
      if frame+1>=e[1] and frame+1<=e[2] then
        local port=1
        for c in e[3]:gmatch('.') do
          if c=='P' then port=2
          else (port==1 and input or second)[buttons[c]]=true;port=1 end
        end
      end
    end
  else
    local t=frame-start
    if t>=750 and t<753 then input.a=true end
    if t>=850 and t<853 then input.start=true end
  end
  emu.setInput(input,0,0)
  emu.setInput(second,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
  frame=frame+1
  if loading and rd(0xF9)~=0 and rd(syms.st_pal)==0 then
    rows[index].displayFrames[frame-1]=true
    rows[index].settled=rows[index].settled+1
    if frame%15==0 then shot('map' .. index .. '-loading-' .. frame) end
    local r=rows[index]
    if r.settled>3 and r.captures<24 then
      r.captures=r.captures+1
      local name='map' .. index .. '-stable-' .. r.captures
      shot(name)
      local f=assert(io.open(out .. '/' .. name .. '.txt','w'))
      for i=0,63 do
        f:write(emu.read(i*4+3,emu.memType.nesSpriteRam) .. ',' .. (emu.read(i*4,emu.memType.nesSpriteRam)+1) .. '\n')
      end
      f:close()
    end
  end
  if gameStart>0 and frame==gameStart+30 then shot('map' .. index .. '-game') end
  if index>0 and frame==start+450 then wr(syms.gm_over,1) end
  if index==#ids and gameStart>0 and frame>=gameStart+100 then
    local entries={}
    for _,r in ipairs(rows) do
      entries[#entries+1]=string.format('{"map":%d,"humans":%d,"start_min":%d,"start_max":%d,"end_min":%d,"end_max":%d,"missing_map_frames":%d,"overwritten_combo_tiles":%d,"captured_frames":%d,"palette":[%s]}',
        r.map,r.humans,r.startMin,r.startMax,r.endMin,r.endMax,r.missing,r.badTiles,r.captures,table.concat(r.palette,','))
    end
    local f=assert(io.open(out .. '/result.json','w'))
    f:write(string.format('{"matches":%d,"palette_failures":%d,"maps":[%s]}',index,failures,table.concat(entries,',')))
    f:close();trace:close();emu.stop(0)
  end
  if frame>#ids*1000+2000 then error('map display test timed out') end
end,emu.eventType.endFrame)
