local out,start=os.getenv('SKY_OUT'),tonumber(os.getenv('SKY_START'))
local syms,events={},{}
for k,v in os.getenv('SKY_SYMS'):gmatch('([%w_]+)=(%d+)') do syms[k]=tonumber(v) end
for a,b,s in os.getenv('SKY_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frame,checks,failures,tiles=0,0,0,0
local expected,base=nil,0
local hues={1,0,1,0,0,1,0,0,0,0,1,0,1,1,1,0,0,1,1}
local masks={2,8,32,128}
local trace=assert(io.open(out .. '/trace.txt','w'))
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
emu.addMemoryCallback(function() wr(syms.map_id,5) end,emu.callbackType.exec,syms.start_match)
emu.addMemoryCallback(function()
  if frame<start or rd(0xF6)~=1 then return end
  for y=14,46 do for x=14,46 do wr(0x6800+y*64+x,0) end end
  wr(0x6800+30*64+34,1) -- retained foreground pillar must clip the sky decoration
  for p=0,rd(syms.mode)-1 do
    wr(syms.a_xl+p,128);wr(syms.a_yl+p,128)
    wr(syms.a_xh+p,30);wr(syms.a_yh+p,30)
    wr(syms.a_flags+p,0xC8);wr(syms.a_hp+p,255);wr(syms.a_sh+p,255)
  end
  for p=2,7 do wr(syms.a_flags+p,0) end
end,emu.callbackType.exec,syms.game_tick)
emu.addMemoryCallback(function()
  if frame<start or rd(0xF6)~=syms.SKY_RENDER_BANK then return end
  base=rd(syms.v_stage_hi)*256;expected={}
  for i=0,1023 do expected[i]=rd(base+i) end
  for view=0,rd(syms.mode)-1 do
    local angle=({0,16,32,64,128,240})[((checks//10+view)%6)+1]
    wr(syms.sky_camera+view,angle)
    local row0,nt0,half=0,4,10
    if rd(syms.mode)==2 then row0=view*12;nt0=view==0 and 2 or 16;half=6 end
    for qx=0,13 do
      local a=(angle+3*qx-19)&255
      local d=math.min(a,256-a)
      if d<32 then
        local row=1+(d*d)//128
        if rd(syms.mode)==2 then row=row//2 end
        local qr=row&0xFE
        local left=(qx*2+2)*32+row0
        if expected[left+qr]==0x55 and expected[left+qr+1]==0x55 and
           expected[left+32+qr]==0x55 and expected[left+32+qr+1]==0x55 then
          expected[left+row]=0xFA;expected[left+32+row]=0xFA;tiles=tiles+2
          local nt=nt0+qr
          local at=0x3C0+(nt//4)*8+(qx+1)//2
          local mask=masks[((nt&2)|((qx+1)&1))+1]
          expected[at]=(expected[at] & (255-mask)) | (hues[rd(syms.map_id)+1]==1 and mask or 0)
        end
      end
    end
  end
end,emu.callbackType.exec,syms.render_skies)
emu.addMemoryCallback(function()
  if not expected then return end
  checks=checks+1
  for i=0,1023 do
    if rd(base+i)~=expected[i] then
      failures=failures+1
      if failures<20 then trace:write(string.format('frame%d offset%d got%d wanted%d\n',frame,i,rd(base+i),expected[i]));trace:flush() end
    end
  end
  if checks==5 or checks==55 then
    local f=assert(io.open(out .. '/sky-' .. checks .. '.png','wb'));f:write(emu.takeScreenshot());f:close()
  end
  expected=nil
end,emu.callbackType.exec,syms.update_weapon_pals)
emu.addEventCallback(function()
  for player=0,1 do
    local p={};local keys={T='start',A='a',D='down'}
    for _,e in ipairs(events) do
      if frame+1>=e[1] and frame+1<=e[2] then
        local text=e[3];local target=0
        if text:sub(1,1)=='P' then target=1;text=text:sub(2) end
        if target==player then for c in text:gmatch('.') do p[keys[c]]=true end end
      end
    end
    if player==1 and frame<40 then p.start=true end
    emu.setInput(p,0,player)
  end
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
  frame=frame+1
  if checks>=60 then
    local f=assert(io.open(out .. '/result.json','w'))
    f:write(string.format('{"checks":%d,"failures":%d,"ring_tiles":%d,"mode":%d}',checks,failures,tiles,rd(syms.mode)))
    f:close();trace:close();emu.stop(0)
  end
  if frame>start+6000 then error('Sky test timed out') end
end,emu.eventType.endFrame)
