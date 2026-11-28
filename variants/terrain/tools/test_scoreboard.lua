local out,case,start=os.getenv('SCORE_OUT'),os.getenv('SCORE_CASE'),tonumber(os.getenv('SCORE_START'))
local sym,events={},{}
for k,v in os.getenv('SCORE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('SCORE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local frames,phase,actor,shown=0,0,nil,0
local names={{},{}}
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function string_at(a) local s='';for i=0,20 do local v=rd(a+i);if v==0 then break end;s=s..string.char(v) end;return s end
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 or phase>0 then return end
 phase=1
 if case=='custom' then
  for profile,name in ipairs({'ALPHA','BRAVO'}) do
   for i=0,9 do wr(0x7F05+(profile-1)*12+i,i<#name and name:byte(i+1) or 0) end
  end
 end
 -- State bytes reside in internal RAM, distinct from the battery records.
 if case=='custom' then wr(0x07C6,0);wr(0x07C7,1) else wr(0x07C6,1);wr(0x07C7,1) end
 for i=0,7 do wr(0x7FAD+i,rd(0x07C0+i)) end
 local low,high=0x5A,0xC3
 for i=0,180 do low=(low+rd(0x7F00+i))&255;local v=low~high;high=((v<<1)|(v>>7))&255 end
 wr(0x7FB5,low);wr(0x7FB6,high)
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function()
 if phase==0 or rd(0xF6)~=5 then return end
 actor=rd(sym.pg_order+emu.getState()['cpu.a'])
end,emu.callbackType.exec,sym.pg_draw_row)
emu.addMemoryCallback(function()
 if not actor or actor>1 or rd(0xF6)~=5 then actor=nil;return end
 local ptr=rd(0xC0)+256*rd(0xC1)
 names[phase][actor+1]=string_at(ptr);actor=nil
end,emu.callbackType.exec,sym.text_big)
emu.addMemoryCallback(function()
 if phase>0 and rd(0xF6)==5 and names[phase][1] and names[phase][2] then shown=frames end
end,emu.callbackType.exec,sym.screen_show)
emu.addEventCallback(function()
 local p,q={},{};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then
  local pad=p;for c in e[3]:gmatch('.') do if c=='P' then pad=q else pad[keys[c]]=true;pad=p end end
 end end
 if phase==1 and shown==0 then p.start=true end
 if phase==1 and shown>0 and frames-shown>=40 and frames-shown<45 then p.start=true end
 emu.setInput(p,0,0);emu.setInput(q,0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 if phase==1 and shown>0 and frames-shown==30 then local f=assert(io.open(out..'/pause.png','wb'));f:write(emu.takeScreenshot());f:close() end
 if phase==1 and shown>0 and frames-shown>=100 then phase=2;shown=0;wr(sym.gm_over,1);wr(sym.gm_winner,0) end
 if phase==2 and shown>0 and frames-shown>=30 then
  local f=assert(io.open(out..'/postgame.png','wb'));f:write(emu.takeScreenshot());f:close()
  f=assert(io.open(out..'/result.json','w'));f:write(string.format('{"pause":["%s","%s"],"postgame":["%s","%s"]}',names[1][1],names[1][2],names[2][1],names[2][2]));f:close();emu.stop(0)
 end
 if frames>start+1600 then error('scoreboard timeout') end
end,emu.eventType.endFrame)
