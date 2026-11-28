local out=os.getenv('TERRAIN_OUT')
local sym={}
for k,v in os.getenv('TERRAIN_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wrfile(name,data) local f=assert(io.open(out..'/'..name,'wb'));f:write(data);f:close() end
local function bytes(at,count)
 local b={};for i=0,count-1 do b[#b+1]=string.char(rd(at+i)) end;return table.concat(b)
end
local frames,renders,publishes,failures=0,0,0,0
local rendering=false
local vramWrites=0
local latestVramLine=0
local history={}
local renderFrames={}
local qualityFrames={}
local captureFrame,captureName=0,''
local fixture=0
local pendingFixture=0
local fixtureData
do local f=assert(io.open(out..'/fixtures.bin','rb'));fixtureData=f:read('*a');f:close() end
local function wr(a,v) emu.write(a,v,emu.memType.nesDebug) end
emu.addMemoryCallback(function()
 if frames<780 then return end
 fixture=math.min(fixture+1,#fixtureData//6)
 local offset=(fixture-1)*6
 wr(sym.cam_x,fixtureData:byte(offset+1));wr(sym.cam_x+1,fixtureData:byte(offset+2))
 wr(sym.cam_y,fixtureData:byte(offset+3));wr(sym.cam_y+1,fixtureData:byte(offset+4))
 wr(sym.cam_h,fixtureData:byte(offset+5));wr(sym.angle,fixtureData:byte(offset+6))
end,emu.callbackType.exec,sym.render)
emu.addMemoryCallback(function()
 local pose=bytes(sym.eye_x,2)..bytes(sym.eye_y,2)..bytes(sym.eye_h,1)..bytes(sym.eye_a,1)
 wrfile(string.format('terrain-%03d.bin',renders+1),pose..bytes(0x6000,3584)..bytes(0x7000,3584)..bytes(sym.eye_quality,1))
end,emu.callbackType.exec,sym.terrain_done)
local function check(ok,reason) if not ok then failures=failures+1;emu.log(reason) end end
emu.addMemoryCallback(function(_,value) rendering=(value & 0x18)~=0 end,emu.callbackType.write,0x2001)
emu.addMemoryCallback(function()
 if not rendering then return end
 vramWrites=vramWrites+1
 local state=emu.getState()
 local line=state['ppu.scanline']+state['ppu.cycle']/341
 latestVramLine=math.max(latestVramLine,line)
 check(line>=241 and line<261,'PPU write outside vblank')
end,emu.callbackType.write,0x2007)
emu.addMemoryCallback(function()
 renders=renders+1
 pendingFixture=fixture
 renderFrames[#renderFrames+1]=frames
 qualityFrames[#qualityFrames+1]=string.format('[%d,%d]',rd(sym.eye_quality),frames)
 local pose=bytes(sym.eye_x,2)..bytes(sym.eye_y,2)..bytes(sym.eye_h,1)..bytes(sym.eye_a,1)
 wrfile(string.format('native-%03d.bin',renders),pose..bytes(0x6000,3584)..bytes(0x7000,3584)..bytes(0x400,1024)..bytes(sym.eye_quality,1))
end,emu.callbackType.exec,sym.render_done)
emu.addMemoryCallback(function()
 publishes=publishes+1
 for i=0,1023 do
  local actual=emu.read(0x2000+rd(sym.visible)*0x400+i,emu.memType.nesPpuMemory)
  check(actual==rd(0x400+i),'published nametable is not a complete staging image')
 end
 captureFrame=frames+2
 captureName=pendingFixture>0 and string.format('approach-%02d.png',pendingFixture) or string.format('screen-%03d.png',publishes)
 if frames>=1140 then captureName='quality-'..rd(sym.display_quality)..'.png' end
end,emu.callbackType.exec,sym.publish_done)
emu.addEventCallback(function()
 local input={}
 if frames>=100 and frames<220 then input.up=true end
 if frames>=240 and frames<320 then input.right=true end
 if frames>=340 and frames<420 then input.b=true;input.right=true end
 if frames>=440 and frames<500 then input.down=true end
 if frames>=520 and frames<526 then input.start=true end
 if frames>=540 and frames<610 then input.up=true;input.right=true end
 if frames>=630 and frames<636 then input.start=true end
 if frames>=660 and frames<666 then input.select=true end
 if (frames>=1120 and frames<1126) or (frames>=1520 and frames<1526) or (frames>=1820 and frames<1826) then input.a=true;input.select=true end
 emu.setInput(input,0,0)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frames=frames+1
 local x=rd(sym.cam_x)+rd(sym.cam_x+1)*256
 local y=rd(sym.cam_y)+rd(sym.cam_y+1)*256
 history[#history+1]=string.format('[%d,%d,%d,%d,%d,%d]',frames,x,y,rd(sym.angle),rd(sym.cam_h),rd(sym.paused))
 if frames==captureFrame then wrfile(captureName,emu.takeScreenshot()) end
 if frames==2000 then
  check(renders>=12,'too few native renders')
  check(publishes>=10,'too few published frames')
  wrfile('runtime.json',string.format('{"frames":%d,"renders":%d,"publishes":%d,"failures":%d,"vram_writes":%d,"latest_vram_line":%.4f,"render_frames":[%s],"quality_frames":[%s],"camera":[%s]}',
   frames,renders,publishes,failures,vramWrites,latestVramLine,table.concat(renderFrames,','),table.concat(qualityFrames,','),table.concat(history,',')))
  emu.stop(failures==0 and 0 or 1)
 end
end,emu.eventType.endFrame)
