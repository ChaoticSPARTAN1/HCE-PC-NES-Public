local out=os.getenv('CLIP_OUT')
local sym={};for k,v in os.getenv('CLIP_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
local dimensions={};for w,h in os.getenv('CLIP_DIMS'):gmatch('(%d+),(%d+)') do dimensions[#dimensions+1]={tonumber(w),tonumber(h)} end
local file=assert(io.open(out..'/cases.bin','rb'));local cases=file:read('*a');file:close()
local function write(name,data)local f=assert(io.open(out..'/'..name,'wb'));f:write(data);f:close()end
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function word(a,v)wr(a,v);wr(a+1,v>>8)end
local function signed(v)return ((v+32768)&65535)-32768 end
-- Execution callbacks can repeat a fetch. Advance each input only after its
-- result callback, and count that result once.
local started,pending=false,false
local index,checked,rejected,hits,failures=0,0,0,0,0
local x,y,dx,dy,base
-- A tiny RAM harness repeatedly calls the real BANK00 helper. It owns only
-- this isolated emulator and stops before returning to the interrupted game.
emu.addMemoryCallback(function()
 if started or rd(0xF6)~=0 then return end
 started=true
 wr(0x2000,0);wr(0xE000,0);wr(0x4015,0)
 wr(0xF7,0);wr(0xF8,0);wr(0xF9,0)
 local code={0xEA,0x78,0xA9,0,0x8D,0,0x20,0x8D,0,0xE0,0x20,sym.ts_may_hit&255,sym.ts_may_hit>>8,0x08,0x68,0x8D,0x80,0x60,0x4C,0x0A,0x60}
 for i,value in ipairs(code) do wr(0x6000+i-1,value) end
 local state=emu.getState();state['cpu.pc']=0x6000;emu.setState(state)
end,emu.callbackType.exec,sym.ts_may_hit)
emu.addMemoryCallback(function()
 if not started or pending then return end
 if index*9>=#cases then
  if rejected==0 or hits==0 then failures=failures+1 end
  write('result.json',string.format('{"cases":%d,"rejected":%d,"coarse_box_hits":%d,"failures":%d}',checked,rejected,hits,failures));emu.stop(failures==0 and 0 or 1);return
 end
 x,y,dx,dy,base=string.unpack('<hhhhB',cases,index*9+1);index=index+1
 pending=true
 word(sym.tr_ray_x,x);word(sym.tr_ray_y,y);word(sym.ts_coarse_dx,dx);word(sym.ts_coarse_dy,dy);wr(sym.ts_base,base)
end,emu.callbackType.exec,0x600A)
emu.addMemoryCallback(function()
 if not started or not pending then return end
 pending=false
 local width,height=table.unpack(dimensions[base+1]);local px,py=x,y;local hit=false
 for _=1,32 do
  px,py=signed(px+dx),signed(py+dy)
  if 0<=(px+512)//64 and (px+512)//64<width+16 and 0<=(py+512)//64 and (py+512)//64<height+16 then hit=true end
 end
 local reject=rd(0x6080)&1~=0
 checked=checked+1
 if hit then hits=hits+1 end
 if reject then rejected=rejected+1 end
 if reject and hit then
  failures=failures+1
  write('failure.txt',string.format('case=%d x=%d y=%d dx=%d dy=%d base=%d',index,x,y,dx,dy,base));emu.stop(1)
 end
end,emu.callbackType.exec,0x6012)
-- The exact game ROM boots normally until its first base trace.
local frame=0
emu.addEventCallback(function()
 frame=frame+1
 if frame>10000 then write('timeout.txt','clip harness timed out');emu.stop(1) end
end,emu.eventType.endFrame)
local events={}
for a,b,s in os.getenv('CLIP_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
emu.addEventCallback(function()
 if started then return end
 local p={}
 for _,event in ipairs(events) do
  if frame>=event[1] and frame<=event[2] then
   for c in event[3]:gmatch('.') do local k=({A='a',B='b',T='start',E='select',U='up',D='down',L='left',R='right'})[c];if k then p[k]=true end end
  end
 end
 emu.setInput(p,0,0)
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function()wr(sym.map_id,10);wr(sym.init_humans,1);wr(sym.init_bots,0)end,emu.callbackType.exec,sym.start_match)
