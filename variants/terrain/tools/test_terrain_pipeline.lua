local out=os.getenv('PIPE_OUT');local split=os.getenv('PIPE_SPLIT')=='1'
local sym,events={},{}
for k,v in os.getenv('PIPE_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('PIPE_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local function rd(a)return emu.read(a,emu.memType.nesDebug)end
local function wr(a,v)emu.write(a,v&255,emu.memType.nesDebug)end
local function bytes(a,n)local t={};for i=0,n-1 do t[#t+1]=rd(a+i) end;return t end
local function metadata(chr,sp)local t=bytes(chr,8);t[9]=rd(sp);t[10]=rd(sp+1);return t end
local frames,started,failures,jobs,mutations,checks=0,0,0,0,0,0
local pending,fuzz,save=nil,nil,nil
local function check(ok,why)
 checks=checks+1
 if not ok then failures=failures+1;local f=assert(io.open(out..'/failures.log','ab'));f:write(why..'\n');f:close() end
end
local function equal(a,b,why)for i=1,#a do check(a[i]==b[i],why..' byte '..i) end end
emu.addMemoryCallback(function()
 wr(sym.map_id,tonumber(os.getenv('PIPE_MAP')));wr(sym.init_humans,split and 2 or 1);wr(sym.init_bots,6)
end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if rd(0xF6)~=1 then return end
 if started==0 then started=frames;save=bytes(0x7F00,183) end
 wr(sym.gm_limit,255);wr(sym.gm_over,0);wr(sym.gm_time,0);wr(sym.gm_time+1,0)
end,emu.callbackType.exec,sym.game_tick)
emu.addMemoryCallback(function(_,value)
 if started==0 or value~=1 then return end
 check(pending==nil,'published over a pending graphics job')
 pending=metadata(sym.job_chr,sym.job_sp)
 equal(metadata(sym.queued_chr,sym.queued_sp),pending,'publication changed graphics metadata')
 -- Simulate the next draw changing every graphics page before the queued job
 -- is taken. The pending frame must still consume its original ten bytes.
 fuzz={}
 for i=1,10 do
  fuzz[i]=pending[i]~0x5A
  wr(i<=8 and sym.job_chr+i-1 or sym.job_sp+i-9,fuzz[i]);mutations=mutations+1
 end
end,emu.callbackType.write,sym.job_ready)
emu.addMemoryCallback(function(_,value)
 if started==0 or value~=1 then return end
 check(pending~=nil,'uploader started without a published job')
 if not pending then return end
 equal(metadata(sym.job_chr_latch,sym.job_sp_latch),pending,'uploader mixed graphics from different frames')
 equal(bytes(0x7F00,183),save,'queued graphics changed battery-save payload')
 for i=1,10 do
  local address=i<=8 and sym.job_chr+i-1 or sym.job_sp+i-9
  if rd(address)==fuzz[i] then wr(address,pending[i]) end
 end
 jobs=jobs+1;pending=nil;fuzz=nil
end,emu.callbackType.write,sym.up_active)
emu.addEventCallback(function()
 frames=frames+1
 if started>0 and frames-started>=4000 and jobs>=4 then
  equal(bytes(0x7F00,183),save,'save data changed after the pipeline stress')
  local f=assert(io.open(out..'/result.json','w'))
  f:write(string.format('{"frames":%d,"game_frames":%d,"uploaded_jobs":%d,"mutated_bytes":%d,"checks":%d,"failures":%d}',frames,frames-started,jobs,mutations,checks,failures));f:close();emu.stop(failures==0 and 0 or 1)
 elseif frames>14000 then error('pipeline failed to complete four graphics publications') end
end,emu.eventType.endFrame)
emu.addEventCallback(function()
 local pads={{},{}};local keys={T='start',A='a',D='down'}
 for _,event in ipairs(events) do if frames+1>=event[1] and frames+1<=event[2] then
  local port=1;for c in event[3]:gmatch('.') do if c=='P' then port=2 else pads[port][keys[c]]=true;port=1 end end
 end end
 emu.setInput(pads[1],0,0);emu.setInput(pads[2],0,1)
end,emu.eventType.inputPolled)
