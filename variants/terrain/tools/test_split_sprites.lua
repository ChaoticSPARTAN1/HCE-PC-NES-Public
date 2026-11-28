local out, start = os.getenv('PAIR_OUT'), tonumber(os.getenv('PAIR_START'))
local syms, pages, events = {}, {}, {}
for k,v in string.gmatch(os.getenv('PAIR_SYMS'), '([%w_]+)=(%d+)') do syms[k]=tonumber(v) end
for k,v in string.gmatch(os.getenv('PAIR_PAGES'), '(%w+)=([%d,]+)') do
  pages[k]={}; for n in string.gmatch(v,'%d+') do table.insert(pages[k],tonumber(n)) end
end
for a,b,s in string.gmatch(os.getenv('PAIR_SCRIPT'), '(%d+)%-(%d+):(%a+)') do
  table.insert(events,{tonumber(a),tonumber(b),s})
end
local frames, failures, seen, expected = 0, 0, {}, {}
local radar,radarSeen={},{}
local trace=io.open(out .. '/checks.txt','w')
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
local function check(ok,why)
  if not ok then failures=failures+1; trace:write(frames .. ' ' .. why .. '\n'); trace:flush() end
end
local function phase() return math.min(79,math.max(0,(frames-start)//20)) end
emu.addEventCallback(function()
  for player=0,1 do
    local input={}
    if player==1 and frames<40 then input.start=true end
    for _,e in ipairs(events) do
      if frames+1>=e[1] and frames+1<=e[2] then
        local text=e[3]; local p=0
        if text:sub(1,1)=='P' then p=1;text=text:sub(2) end
        if p==player then
          local map={U='up',D='down',L='left',R='right',A='a',B='b',T='start',E='select'}
          for c in text:gmatch('.') do input[map[c]]=true end
        end
      end
    end
    emu.setInput(input,0,player)
  end
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function()
  if rd(0xF6)~=32 or frames<start then return end
  local p=rd(syms.ov_cam)
  local ph=phase();local pose=ph%8;local weapon=ph//8
  if p==1 then weapon=9-weapon end
  wr(syms.a_flags+p,0xC8);wr(syms.rad_on+p,0);wr(syms.ov_zoom,0)
  wr(syms.a_zoom+p,0);wr(syms.a_walk+p,0);wr(syms.a_w0+p,weapon)
  wr(syms.a_wpose+p,pose==4 and 0x60 or (pose==5 and 0x64 or 0))
  wr(syms.a_flash+p,pose==1 and 3 or (pose==3 and 2 or 0))
  wr(syms.a_reload+p,pose==2 and 20 or 0);wr(syms.a_cool+p,0);wr(syms.a_charge+p,0)
  wr(syms.a_carry+p,pose==6 and 1 or (pose==7 and 3 or 0))
  local page
  if pose<4 then page=pages.weapon[weapon*4+pose+1]
  elseif pose==4 then page=pages.melee[weapon+1]
  elseif pose==5 then page=pages.grenade[1]
  else page=pages.objective[pose==6 and 1 or 3] end
  expected[p]={page=page+64,phase=ph,first=rd(syms.oam_i)}
end,emu.callbackType.exec,syms.fp_draw_d)
emu.addMemoryCallback(function()
  if rd(0xF6)~=2 or frames<start then return end
  local p=rd(syms.ov_cam);local e=expected[p]
  if not e then return end
  local last=rd(syms.oam_i);local limit=p==0 and 128 or 252
  check(e.first==(p==0 and 0 or 128),'view allocation start P' .. p)
  check(last>e.first and last<=limit,'missing or overflowing weapon P' .. p)
  check(rd(syms.fp_pg)==e.page,'wrong CHR page P' .. p .. ' phase ' .. e.phase)
  local base=rd(syms.oam_ptr)+rd(syms.oam_ptr+1)*256
  for pos=e.first,last-4,4 do
    local y=rd(base+pos)+1;local tile=rd(base+pos+1)
    check(tile%2==1,'even sprite tile')
    check(y>=(p==0 and 16 or 128) and y+16<(p==0 and 108 or 224),'view boundary')
  end
  seen[p*80+e.phase]=true;expected[p]=nil
end,emu.callbackType.exec,syms.oam_view)
emu.addMemoryCallback(function()
  if rd(0xF6)~=2 or frames<start+1600 then return end
  local player=rd(syms.ov_cam)
  local limit=rd(syms.oam_lim)
  local free=frames>=start+1630 and 4 or 0
  wr(syms.cfg_tracker,1)
  wr(syms.oam_i,limit-free)
  local x=rd(syms.a_xl+player)+rd(syms.a_xh+player)*256+256
  local y=rd(syms.a_yl+player)+rd(syms.a_yh+player)*256
  for actor=2,7 do
    wr(syms.a_flags+actor,0x98)
    wr(syms.a_xl+actor,x%256);wr(syms.a_xh+actor,(x//256)%256)
    wr(syms.a_yl+actor,y%256);wr(syms.a_yh+actor,(y//256)%256)
  end
  local base=rd(syms.oam_ptr)+rd(syms.oam_ptr+1)*256
  local protected={}
  for pos=limit,255 do protected[pos]=rd(base+pos) end
  radar[player]={base=base,limit=limit,free=free,bytes=protected}
end,emu.callbackType.exec,syms.tracker_dots)
local function radarDone(player)
  if rd(0xF6)~=2 then return end
  local r=radar[player]
  if not r then return end
  check(rd(syms.oam_i)==r.limit,'radar exceeded or failed to fill view allocation P' .. player)
  for pos,value in pairs(r.bytes) do check(rd(r.base+pos)==value,'radar overwrote reserved OAM P' .. player) end
  radarSeen[player*2+(r.free==0 and 0 or 1)]=true
  radar[player]=nil
end
emu.addMemoryCallback(function() radarDone(0) end,emu.callbackType.exec,syms.oam_next_view)
emu.addMemoryCallback(function() radarDone(1) end,emu.callbackType.exec,syms.oam_end)
emu.addEventCallback(function()
  frames=frames+1
  if frames>=start+1660 then
    local n=0;for _ in pairs(seen) do n=n+1 end
    local stress=0;for _ in pairs(radarSeen) do stress=stress+1 end
    local file=io.open(out .. '/result.json','w')
    file:write(string.format('{"humans":%d,"mode":%d,"zapper":%d,"failures":%d,"cases":%d,"radar_stress_cases":%d}',
      rd(syms.cfg_humans),rd(syms.mode),rd(0x071E),failures,n,stress));file:close();trace:close()
    emu.stop(0)
  end
end,emu.eventType.endFrame)
