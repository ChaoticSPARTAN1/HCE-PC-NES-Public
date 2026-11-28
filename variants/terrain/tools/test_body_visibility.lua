local sym,events,masks={},{},{}
for k,v in os.getenv('BODY_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('BODY_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
for tile,rows in os.getenv('BODY_MASKS'):gmatch('(%d+)=([%d,]+)') do
 local values={};for value in rows:gmatch('%d+') do values[#values+1]=tonumber(value) end
 masks[tonumber(tile)]=values
end
local out,start,split=os.getenv('BODY_OUT'),tonumber(os.getenv('BODY_START')),os.getenv('BODY_SPLIT')=='1'
local frames,draws,index=0,0,-1
local total=280
local distances={1,2,3,4,6,8,10}
local pageCases,rows,shots={},{},{}
local lastPage,lastFlip,stableFrames=-1,-1,0
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function fixture(n)
 return {index=n,weapon=n//28,fire=(n//14)%2,drop=n%2,distance=distances[(n//2)%7+1]}
end
emu.addMemoryCallback(function() wr(sym.map_id,0);wr(sym.init_bots,0) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start then return end
 local player=emu.getState()['cpu.x']
 if player==0 then draws=draws+1;index=math.min(total-1,(draws-1)//4) end
 local f=fixture(index)
 for y=12,40 do for x=12,40 do wr(0x6800+y*64+x,0) end end
 for p=0,(split and 1 or 0) do
  wr(sym.a_flags+p,0xC8);wr(sym.a_hp+p,255);wr(sym.a_sh+p,255)
  wr(sym.a_xl+p,128);wr(sym.a_xh+p,20);wr(sym.a_yl+p,128);wr(sym.a_yh+p,20)
  wr(sym.a_ang+p,0);wr(sym.a_angf+p,0);wr(sym.a_w0+p,f.weapon)
  wr(sym.a_flash+p,f.fire==1 and 3 or 0);wr(sym.a_wpose+p,0);wr(sym.a_reload+p,0)
  wr(sym.a_cool+p,0);wr(sym.a_charge+p,0);wr(sym.a_carry+p,0);wr(sym.a_walk+p,0)
  wr(sym.a_zoom+p,0);wr(sym.rad_on+p,0)
 end
 for a=2,7 do wr(sym.a_flags+a,0) end
 wr(sym.a_team+2,0)
 for i=0,5 do wr(sym.corpse_age+i,0) end
 wr(sym.corpse_owner,2|16|64);wr(sym.corpse_age,30)
 wr(sym.it_x+42,20+f.distance);wr(sym.it_y+42,20)
 wr(sym.body_gun+2,255) -- the actor has already respawned/detached
end,emu.callbackType.exec,sym.view_one)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=2 then return end
 for i=0,11 do wr(sym.p_type+i,255) end
 for i=0,47 do wr(sym.it_id+i,255);wr(sym.it_tmr+i,0) end
 local f=fixture(index)
 if f.drop==1 then wr(sym.it_id+42,0);wr(sym.it_x+42,20+f.distance);wr(sym.it_y+42,20) end
end,emu.callbackType.exec,sym.collect)
emu.addMemoryCallback(function()
 if frames>=start and rd(0xF6)==2 then pageCases[rd(sym.oam_ptr+1)]=fixture(index) end
end,emu.callbackType.exec,sym.oam_end)
local function popcount(v)
 local n=0;for bit=0,7 do if v&(1<<bit)~=0 then n=n+1 end end;return n
end
local function sample(f)
 local cells={}
 for i=0,63 do
  cells[#cells+1]={rd=emu.read(i*4,emu.memType.nesSpriteRam),tile=emu.read(i*4+1,emu.memType.nesSpriteRam),
    attr=emu.read(i*4+2,emu.memType.nesSpriteRam)}
 end
 for player=0,(split and 1 or 0) do
  local pixels,count=0,0
  for i,c in ipairs(cells) do
   local top=c.rd+1
   if masks[c.tile] and top>=(split and (player==0 and 16 or 128) or 32)
      and top+16<=(split and (player==0 and 108 or 224) or 192) then
    count=count+1
    for y=0,15 do
     local used=0
     for k=1,i-1 do if top+y-cells[k].rd>=1 and top+y-cells[k].rd<=16 then used=used+1 end end
     if used<8 then
      local row=(c.attr&128~=0) and (16-y) or (y+1)
      pixels=pixels+popcount(masks[c.tile][row])
     end
    end
   end
  end
  local key=f.index*2+player
  if not rows[key] then rows[key]={fixture=f,player=player,samples=0,body=count,pixels=pixels} end
  local r=rows[key];r.samples=r.samples+1;r.body=math.min(r.body,count);r.pixels=math.min(r.pixels,pixels)
 end
 if f.weapon<2 and f.distance<=2 and f.drop==1 and not shots[f.index] then
  local file=assert(io.open(out..string.format('/w%d-fire%d-distance%d.png',f.weapon,f.fire,f.distance),'wb'))
  file:write(emu.takeScreenshot());file:close();shots[f.index]=true
 end
end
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
 local f=pageCases[page]
 if stableFrames>=2 and f then sample(f) end
 if draws>=total*4 and rows[(total-1)*2+(split and 1 or 0)] then
  local cases={}
  for n=0,total-1 do for p=0,(split and 1 or 0) do
   local r=assert(rows[n*2+p],'missing displayed case '..n..' P'..p);local f=r.fixture
   cases[#cases+1]=string.format('{"weapon":%d,"fire":%d,"distance":%d,"drop":%d,"player":%d,"samples":%d,"body_cells":%d,"eligible_pixels":%d}',
    f.weapon,f.fire,f.distance,f.drop,p,r.samples,r.body,r.pixels)
  end end
  local file=assert(io.open(out..'/result.json','w'))
  file:write(string.format('{"frames":%d,"views":%d,"cases":[%s]}',frames,draws,table.concat(cases,',')))
  file:close();emu.stop(0)
 end
end,emu.eventType.endFrame)
