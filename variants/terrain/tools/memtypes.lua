local f = io.open(os.getenv("SHOT_DIR").."/memtypes.txt","w")
for k,v in pairs(emu.memType) do f:write(k.."="..tostring(v).."\n") end
f:close()
emu.stop(0)
