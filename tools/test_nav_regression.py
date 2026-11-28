"""Behavioral checks against the linked 6502 bot/movement code in Mesen.

No map or ROM bytes are printed. This small regression is not the all-map 99%
route gate: it checks false stuck recovery and movement-component bounds.
The Lua fixture is kept here so the owner-configured regression entry point
is self-contained; its generated runner/results stay in build/work.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build

LUA = r'''
local sym,events={},{}
for k,v in os.getenv('NAV_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('NAV_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
local out,start=os.getenv('NAV_OUT'),tonumber(os.getenv('NAV_START'))
local frames,vectors,vectorFailures,watchFailures=0,0,0,0
local pending=nil
local watchIndex,watchPhase,watchActor=1,0,2
-- Cell changes whose XOR aliases, plus stationary positive control. Positions
-- are supplied between planning calls, as a watchdog must tolerate any valid
-- movement/teleport. No knowledge of the watchdog's stored encoding is used.
local watches={{20,20,21,21,false},{20,21,21,20,false},{20,20,20,20,true}}
local watchResults,watchProbe={},nil
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function signed16(a) local v=rd(a)+256*rd(a+1);return v>=32768 and v-65536 or v end
local function trace(s)
 local f=assert(io.open(out..'/trace.txt','ab'));f:write(s..'\n');f:close()
end
local function finish()
 local f=assert(io.open(out..'/result.json','w'))
 f:write(string.format('{"vectors":%d,"vector_failures":%d,"watchdog_failures":%d,"watchdogs":[%s],"frames":%d}',
  vectors,vectorFailures,watchFailures,table.concat(watchResults,','),frames))
 f:close();emu.stop(0)
end
emu.addMemoryCallback(function() wr(sym.map_id,10) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=3 then return end
 wr(sym.gm_over,0);wr(sym.gm_limit,255);wr(sym.gm_time,0);wr(sym.gm_time+1,0)
 wr(sym.gm_type,3);wr(sym.hill_x,30);wr(sym.hill_y,30);wr(sym.gm_teams,1)
 for i=0,7 do
  wr(sym.a_flags+i,0);wr(sym.a_ai+i,0);wr(sym.a_team+i,0)
  wr(sym.a_inp+i,0);wr(sym.a_turn+i,0);wr(sym.a_strafe+i,0)
  wr(sym.a_hp+i,255);wr(sym.a_sh+i,255);wr(sym.a_mag0+i,10)
 end
 if vectors<19*256 then
  for i=2,7 do wr(sym.a_flags+i,0x88) end
 else
  wr(sym.a_flags+watchActor,0x88)
  -- Force a planning call, not an intervening cached-heading call.
  wr(sym.tick_count,watchActor)
  local c=watches[watchIndex]
  wr(sym.a_xh+watchActor,c[watchPhase==0 and 1 or 3]);wr(sym.a_yh+watchActor,c[watchPhase==0 and 2 or 4])
  wr(sym.a_xl+watchActor,128);wr(sym.a_yl+watchActor,128);wr(sym.a_ang+watchActor,32)
  wr(sym.b_home+watchActor,0);wr(sym.b_dir+watchActor,0);wr(sym.b_dtmr+watchActor,0)
  -- Accelerate only the timer, never seed the stored location. The first
  -- real plan records that; the second must distinguish motion from rest.
  -- A third unseeded plan checks the location saved on the recovery path.
  if watchPhase<2 then wr(sym.b_stuck+watchActor,watchPhase==0 and 0 or 44) end
 end
end,emu.callbackType.exec,sym.bots_think)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 local actor=emu.getState()['cpu.x'];if actor<2 then return end
 if vectors<19*256 then
  local angle=vectors%256;local entry=vectors//256
  local speed=rd(sym.map_speed_tab+entry)
  wr(sym.map_speed,speed);wr(sym.map_rad,rd(sym.map_rad_tab+entry))
  wr(sym.a_ang+actor,angle);wr(sym.a_turn+actor,0);wr(sym.a_zoom+actor,0)
  wr(sym.a_inp+actor,2);wr(sym.a_strafe+actor,0)
  pending={angle=angle,speed=speed,entry=entry}
 else
  if actor~=watchActor then return end
  if watchPhase==0 then watchPhase=1
  elseif watchPhase==1 then
   watchProbe={home=rd(sym.b_home+actor)>0,stuck=rd(sym.b_stuck+actor)}
   watchPhase=2
  else
   local c=watches[watchIndex];local nextStuck=rd(sym.b_stuck+actor)
   local ok=watchProbe.home==c[5] and watchProbe.stuck==0
    and nextStuck==1 and rd(sym.b_home+actor)==0
   if not ok then watchFailures=watchFailures+1 end
   watchResults[#watchResults+1]=string.format('{"actor":%d,"start":[%d,%d],"end":[%d,%d],"recovery":%s,"expected":%s,"reset_stuck":%d,"next_stuck":%d,"pass":%s}',
    actor,c[1],c[2],c[3],c[4],tostring(watchProbe.home),tostring(c[5]),watchProbe.stuck,nextStuck,tostring(ok))
   watchIndex=watchIndex+1;watchPhase=0
   if watchIndex>#watches then watchIndex=1;watchActor=watchActor+1 end
   if watchActor>7 then finish() end
  end
  -- Don't let the movement step change the location being sampled above.
  wr(sym.a_inp+actor,0);wr(sym.a_strafe+actor,0)
 end
end,emu.callbackType.exec,sym.do_move)
emu.addMemoryCallback(function()
 if not pending then return end
 local p=pending;pending=nil
 local dx,dy=signed16(sym.mv_dx),signed16(sym.mv_dy)
 local a=p.angle*2*math.pi/256
 -- Independent geometric oracle: a heading's projection must be within
 -- one subcell unit of ideal motion and can never exceed the run speed.
 local ok=math.abs(dx)<=p.speed and math.abs(dy)<=p.speed
  and math.abs(dx-math.cos(a)*127/128*p.speed)<1.2
  and math.abs(dy-math.sin(a)*127/128*p.speed)<1.2
 if not ok then
  vectorFailures=vectorFailures+1
  if vectorFailures<=12 then trace(string.format('entry=%d speed=%d angle=%d dx=%d dy=%d',p.entry,p.speed,p.angle,dx,dy)) end
 end
 vectors=vectors+1
end,emu.callbackType.exec,sym.move_actor)
emu.addEventCallback(function()
 local input={};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then for c in e[3]:gmatch('.') do input[keys[c]]=true end end end
 emu.setInput(input,0,0);emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function() frames=frames+1 end,emu.eventType.endFrame)
'''


ROUTE_LUA = r'''
local sym,events,cases={},{},{}
for k,v in os.getenv('NAV_SYMS'):gmatch('([%w_]+)=(%d+)') do sym[k]=tonumber(v) end
for a,b,s in os.getenv('NAV_SCRIPT'):gmatch('(%d+)%-(%d+):(%a+)') do events[#events+1]={tonumber(a),tonumber(b),s} end
for sx,sy,gx,gy,b,armed in os.getenv('NAV_ROUTES'):gmatch('(%d+),(%d+),(%d+),(%d+),(%d+),(%d+)') do
 cases[#cases+1]={tonumber(sx),tonumber(sy),tonumber(gx),tonumber(gy),tonumber(b),tonumber(armed)}
end
local out,start=os.getenv('NAV_OUT'),tonumber(os.getenv('NAV_START'))
local mid=tonumber(os.getenv('NAV_MAP'))
local frames,nextCase,done=0,1,0
local slots,results={},{}
local function rd(a) return emu.read(a,emu.memType.nesDebug) end
local function wr(a,v) emu.write(a,v&255,emu.memType.nesDebug) end
local function finish()
 local f=assert(io.open(out..'/result.json','w'))
 f:write('{"routes":['..table.concat(results,',')..'],"frames":'..frames..'}');f:close();emu.stop(0)
end
emu.addMemoryCallback(function() wr(sym.map_id,mid) end,emu.callbackType.exec,sym.start_match)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=3 then return end
 wr(sym.gm_over,0);wr(sym.gm_limit,255);wr(sym.gm_time,0);wr(sym.gm_time+1,0)
 wr(sym.gm_type,3);wr(sym.hill_x,30);wr(sym.hill_y,30);wr(sym.gm_teams,1)
 wr(sym.map_speed,rd(sym.map_speed_tab+mid));wr(sym.map_rad,rd(sym.map_rad_tab+mid))
 wr(sym.init_skill,3)
 for i=0,7 do
  wr(sym.a_score+i,0);wr(sym.a_ai+i,0);wr(sym.a_team+i,0)
  wr(sym.a_hp+i,255);wr(sym.a_sh+i,255);wr(sym.a_mag0+i,10)
  if i<2 then wr(sym.a_flags+i,0) else
   local slot=slots[i]
   if slot then
    local c=cases[slot.index];local reached=rd(sym.a_xh+i)==c[3] and rd(sym.a_yh+i)==c[4]
    if reached or slot.steps>=2*c[5] then
     results[#results+1]=string.format('{"case":%d,"start":[%d,%d],"goal":[%d,%d],"budget":%d,"steps":%d,"reached":%s,"within_budget":%s,"end":[%d,%d],"recoveries":%d,"teleports":%d,"stuck":%d}',
      slot.index,c[1],c[2],c[3],c[4],c[5],slot.steps,tostring(reached),tostring(reached and slot.steps<=c[5]),
      rd(sym.a_xh+i),rd(sym.a_yh+i),slot.recoveries,slot.teleports,rd(sym.b_stuck+i))
     slots[i]=nil;slot=nil;done=done+1
    end
   end
   if not slot and nextCase<=#cases then
    local c=cases[nextCase]
    slot={index=nextCase,steps=0,recoveries=0,teleports=0,home=false};slots[i]=slot;nextCase=nextCase+1
    for _,n in ipairs({'b_home','b_stuck','b_dir','b_dtmr','b_want','b_goal','a_turn','a_strafe','a_zoom','a_carry'}) do wr(sym[n]+i,0) end
    wr(sym.a_xh+i,c[1]);wr(sym.a_yh+i,c[2]);wr(sym.a_xl+i,128);wr(sym.a_yl+i,128)
    wr(sym.a_ang+i,0);wr(sym.a_tarm+i,c[6])
   end
   wr(sym.a_flags+i,slot and 0x88 or 0)
   if slot then slot.steps=slot.steps+1 end
  end
 end
 if done==#cases then finish() end
end,emu.callbackType.exec,sym.bots_think)
-- Supply fixed goals at the lookup input, not substituted waypoints/steering.
-- All linked NAV lookups, turns, collisions and teleport/home code stay real.
emu.addMemoryCallback(function()
 if frames<start then return end
 local slot=slots[rd(sym.bi)];if not slot then return end
 local c=cases[slot.index];wr(sym.nav_gx,c[3]);wr(sym.nav_gy,c[4])
end,emu.callbackType.exec,sym.nav_target)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 local actor=emu.getState()['cpu.x'];local slot=slots[actor];if not slot then return end
 local home=rd(sym.b_home+actor)>0
 if home and not slot.home then slot.recoveries=slot.recoveries+1 end
 slot.home=home
end,emu.callbackType.exec,sym.do_move)
emu.addMemoryCallback(function()
 if frames<start or rd(0xF6)~=1 then return end
 local actor=rd(sym.cur);local slot=slots[actor];if not slot then return end
 local x,y=rd(sym.a_xh+actor),rd(sym.a_yh+actor)
 local cell=rd(0x6800+y*64+x)
 if cell>=0xA0 and cell<0xC0 and rd(sym.a_tarm+actor)>0 then slot.teleports=slot.teleports+1 end
end,emu.callbackType.exec,sym.teleport_check)
emu.addEventCallback(function()
 local input={};local keys={T='start',A='a',D='down'}
 for _,e in ipairs(events) do if frames+1>=e[1] and frames+1<=e[2] then for c in e[3]:gmatch('.') do input[keys[c]]=true end end end
 emu.setInput(input,0,0);emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function() frames=frames+1 end,emu.eventType.endFrame)
'''


def route_diagnostics(rom, runtime, out, env):
    sys.path.insert(0, str(ROOT / 'tools/assets'))
    import check_nav as cn
    retained = {5: [((38, 4), (12, 9)), ((38, 4), (8, 33)), ((38, 4), (16, 45))],
                9: [((22, 2), (59, 32)), ((22, 2), (38, 22))],
                18: [((32, 45), (26, 38)), ((32, 45), (45, 30)), ((15, 45), (18, 37))]}
    maps = cn.load_maps()
    summaries = []
    for mid, extra in retained.items():
        m = maps[mid]
        starts, goals, _, skipped = cn.trial_set(m, 20, 7)
        assert not skipped
        pairs = list(zip(starts, goals)) + extra
        # Same per-map speeds used by gen_tables.py/runtime, not BOT_SPEED.
        cells = [0.70, 1.75, 0.55, 0.55, 0.45, 0.62, 0.50, 0.52, 0.75,
                 0.90, 2.20, 0.50, 0.55, 2.00, 2.30, 2.75, 2.25, 3.65, 2.10]
        speed = max(12, min(48, round(2.25 / cells[mid] / 30 * 256)))
        encoded = []
        for s, g in pairs:
            distance = m.walk_dist(s)[g]
            budget = int(3 * distance * 256 / speed) + 120
            encoded.append(','.join(map(str, (*s, *g, budget, int(m.plain(*s))))))
        target = out / f'map-{mid}'
        target.mkdir(parents=True, exist_ok=True)
        (target / 'result.json').unlink(missing_ok=True)
        script = target / 'runner.lua'
        script.write_text(ROUTE_LUA, encoding='utf-8')
        (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
        test_env = dict(env, NAV_OUT=target.as_posix(), NAV_MAP=str(mid), NAV_ROUTES=';'.join(encoded))
        subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner', str(script), str(rom), '--timeout=180'],
                       env=test_env, timeout=210, check=True)
        result = json.loads((target / 'result.json').read_text())
        result['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
        (target / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        routes = sorted(result['routes'], key=lambda r: r['case'])
        assert len(routes) == len(pairs)
        summary = dict(map=mid, routes=len(routes),
                       within_budget=sum(r['within_budget'] for r in routes),
                       extended=sum(r['reached'] for r in routes),
                       recoveries=sum(r['recoveries'] for r in routes),
                       teleports=sum(r['teleports'] for r in routes))
        print('fixed-goal diagnostic (not qualification):', summary, flush=True)
        for r in routes:
            if not r['reached'] or r['case']>20:
                print(r, flush=True)
        summaries.append(summary)
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path,
                        default=ROOT / 'build/base-lod-fit-game/haloce_base_lod_fit.nes')
    parser.add_argument('--routes', action='store_true',
                        help='also measure retained fixed-goal diagnostics (not route qualification)')
    args = parser.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    names = '''start_match bots_think do_move move_actor map_id tick_count
        gm_over gm_limit gm_time gm_type gm_teams hill_x hill_y a_flags a_ai
        a_team a_inp a_turn a_strafe a_hp a_sh a_mag0 a_xh a_yh a_xl a_yl a_ang
        a_zoom b_home b_dir b_dtmr b_stuck map_speed map_rad map_speed_tab
        map_rad_tab mv_dx mv_dy init_skill b_want b_goal a_carry a_tarm
        bi nav_target nav_gx nav_gy cur teleport_check'''.split()
    debug = (rom.parent / 'haloce.dbg').read_text()
    syms = {}
    for name in names:
        match = re.search(r'sym\t[^\n]*name="' + name + r'",[^\n]*val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('Missing navigation regression symbol ' + name)
        syms[name] = int(match[1], 16)
    runtime = ROOT / 'tools-local/mesen-nav-regression'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT / 'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime / path.name).exists():
            shutil.copy2(path, runtime / path.name)
    config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(Port1={'Type': 'NesController'},
        Port2={'Type': 'NesController'}, EnablePpuOamRowCorruption=True,
        EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config))
    (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = game.FRONT + game.JOIN_SOLO + [(10, 'A', None), (game.W, '', None)] * 3 + [(10, 'T', None)]
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    out = ROOT / 'build/work/nav-regression'
    out.mkdir(parents=True, exist_ok=True)
    script = out / 'runner.lua'
    script.write_text(LUA, encoding='utf-8')
    for name in ('result.json', 'trace.txt'):
        (out / name).unlink(missing_ok=True)
    env = dict(os.environ, NAV_OUT=out.as_posix(), NAV_START=str(frame + 300),
               NAV_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()), NAV_SCRIPT=';'.join(events))
    subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner', str(script), str(rom), '--timeout=150'],
                   env=env, timeout=180, check=True)
    result = json.loads((out / 'result.json').read_text())
    result['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2), flush=True)
    if (out / 'trace.txt').exists():
        print((out / 'trace.txt').read_text(), flush=True)
    if args.routes:
        summaries = route_diagnostics(rom, runtime, out, env)
        (out / 'route-summary.json').write_text(json.dumps({
            'rom_sha256': result['rom_sha256'], 'maps': summaries,
        }, indent=2) + '\n')
    assert result['vectors'] == 19 * 256, 'incomplete movement sweep'
    assert len(result['watchdogs']) == 6 * 3, 'incomplete watchdog tests'
    for actor in range(2, 8):
        assert sum(w['actor'] == actor for w in result['watchdogs']) == 3, actor
    assert result['watchdog_failures'] == 0, 'moving bots were incorrectly sent home'
    assert result['vector_failures'] == 0, 'movement component violates speed/heading bounds'


if __name__ == '__main__':
    main()
