-- Multi-Mode Action Montage Recorder for Battle Creek NES MMC5
-- M_CLIP values: clip_01_slayer | clip_02_sniper_rocket | clip_03_ctf | clip_04_oddball
local out = os.getenv("M_OUT")
local clip_name = os.getenv("M_CLIP") or "clip_01_slayer"
local sym = {}
for k, v in string.gmatch(os.getenv("M_SYMS"), "([%w_]+)=(%d+)") do
  sym[k] = tonumber(v)
end
local function rd(name) return emu.read(sym[name], emu.memType.nesDebug) end

-- Exact 30-node Battle Creek graph (dir: 0=E, 1=N, 2=W, 3=S)
local EDGES = {
  [0]={[0]=4,[1]=5,[3]=7},
  [1]={[0]=6,[3]=2},
  [2]={[1]=1,[3]=3},
  [3]={[0]=6,[1]=2},
  [4]={[0]=6,[2]=0},
  [5]={[0]=8,[2]=0,[3]=6},
  [6]={[0]=9,[1]=5,[2]=1},
  [7]={[0]=10,[2]=0},
  [8]={[0]=11,[1]=26,[2]=5,[3]=9},
  [9]={[0]=13,[1]=8,[2]=6,[3]=10},
  [10]={[0]=14,[1]=9,[2]=7},
  [11]={[0]=16,[2]=8,[3]=12},
  [12]={[0]=18,[1]=11,[2]=9,[3]=13},
  [13]={[0]=16,[1]=12,[2]=9,[3]=14},
  [14]={[0]=17,[1]=13,[2]=10},
  [15]={[0]=19,[1]=27,[2]=13,[3]=18},
  [16]={[0]=18,[1]=15,[2]=13,[3]=17},
  [17]={[0]=20,[1]=16,[2]=14,[3]=29},
  [18]={[0]=21,[1]=15,[2]=16},
  [19]={[0]=24,[2]=15},
  [20]={[0]=24,[1]=17,[2]=14},
  [21]={[2]=18,[3]=22},
  [22]={[1]=21,[3]=23},
  [23]={[1]=22,[2]=18},
  [24]={[1]=19,[2]=25,[3]=20},
  [25]={[0]=24,[2]=18},
  [26]={[0]=28,[3]=11},
  [27]={[2]=28,[3]=15},
  [28]={[0]=27,[2]=26,[3]=12},
  [29]={[1]=14},
}

local LOD_H = {16, 22, 28, 36, 42, 48, 56, 64}

local function bfs_next_dir(src, dst)
  if src == dst or not EDGES[src] then return nil end
  local q = {{n=src, d=nil}}
  local seen = {[src]=true}
  local qi = 1
  while qi <= #q do
    local cur = q[qi]; qi = qi + 1
    for dir, nxt in pairs(EDGES[cur.n] or {}) do
      local fd = cur.d or dir
      if nxt == dst then return fd end
      if not seen[nxt] then
        seen[nxt] = true
        q[#q + 1] = {n=nxt, d=fd}
      end
    end
  end
  return nil
end

local raw_frames = 0
local rec_frames = 0
local START_REC_FRAME = 14
local max_spr_scanline = 0
local apu = assert(io.open(out .. "/apu.txt", "w"))
local segments = {}
local stills = {}

local function add_seg(name, s_f, e_f)
  if s_f and e_f and e_f > s_f then
    segments[#segments + 1] = {name=name, s=s_f, e=e_f}
  end
end

local function mark_still(label, f)
  if not stills[label] then
    stills[label] = f or rec_frames
  end
end

emu.addMemoryCallback(function(addr, val)
  local rf = (raw_frames < START_REC_FRAME) and 1 or (rec_frames + 1)
  apu:write(string.format("%d %d %d\n", rf, addr, val))
end, emu.callbackType.write, 0x4000, 0x4015)

emu.addMemoryCallback(function(addr, val)
  local rf = (raw_frames < START_REC_FRAME) and 1 or (rec_frames + 1)
  apu:write(string.format("%d %d %d\n", rf, addr, val))
end, emu.callbackType.write, 0x5116, 0x5116)

local function check_oam_scanlines()
  if raw_frames <= START_REC_FRAME then return end
  local counts = {}
  local oam_base = sym["oam_buf"]
  for i = 0, 63 do
    local y = emu.read(oam_base + i * 4, emu.memType.nesDebug)
    if y < 224 then
      for dy = 0, 15 do
        local sy = y + 1 + dy
        if sy < 240 then
          local c = (counts[sy] or 0) + 1
          counts[sy] = c
          if c > max_spr_scanline then
            max_spr_scanline = c
            if c > 8 then
              print(string.format("OAM_OVER clip=%s f=%d sy=%d c=%d wpn=%d zoom=%d",
                clip_name, rec_frames, sy, c, rd("wpn_id"), rd("sniper_zoom")))
            end
          end
        end
      end
    end
  end
end

local pad = {up=false, down=false, left=false, right=false, a=false, b=false, start=false, ["select"]=false}
local zap = {x=128, y=104, trigger=false}
local hand = {x=128.0, y=104.0}

emu.addEventCallback(function()
  emu.setInput(pad, 0, 0)
  emu.setInput({x=zap.x, y=zap.y, trigger=zap.trigger}, 0, 1)
end, emu.eventType.inputPolled)

local function point(x, y)
  hand.x = math.max(18.0, math.min(238.0, x))
  hand.y = math.max(18.0, math.min(200.0, y))
  zap.x = math.floor(hand.x + 0.5)
  zap.y = math.floor(hand.y + 0.5)
end

local function step(n)
  for _ = 1, n do coroutine.yield() end
end

local function sweep(tx, ty, n)
  local x0, y0 = hand.x, hand.y
  local dist = math.sqrt((tx - x0)^2 + (ty - y0)^2)
  local steps_n = math.max(n or 20, math.ceil(dist / 2.5))
  for i = 1, steps_n do
    local t = i / steps_n
    t = t * t * (3.0 - 2.0 * t)
    point(x0 + (tx - x0) * t, y0 + (ty - y0) * t)
    step(1)
  end
end

local function press_btn(name, n)
  pad[name] = true
  step(n or 4)
  pad[name] = false
  step(6)
end

local function clear_pad()
  pad.up = false; pad.down = false; pad.left = false; pad.right = false
end

local function turn_to(want_dir)
  local cd = rd("cur_dir")
  if cd == want_dir then return end
  local diff = (want_dir - cd) % 4
  local btn = (diff == 3) and "left" or "right"
  pad[btn] = true
  for _ = 1, 70 do
    step(1)
    if rd("cur_dir") == want_dir then break end
  end
  pad[btn] = false
  step(8)
end

local function go_node(dst, max_hops, abort_on_vis)
  clear_pad(); zap.trigger = false
  local hops = 0
  while rd("cur_node") ~= dst and hops < (max_hops or 22) do
    if rd("game_state") ~= 1 then break end
    if abort_on_vis and rd("bot_vis") == 1 and rd("bot_vis_spr_cnt") > 0 and rd("bot_ai_state") ~= 3 then
      break
    end
    hops = hops + 1
    local cn = rd("cur_node")
    local wd = bfs_next_dir(cn, dst)
    if wd == nil then break end
    point(128 + math.sin(hops * 0.7) * 18, 70)
    turn_to(wd)
    local sn = rd("cur_node")
    pad.up = true
    for _ = 1, 90 do
      step(1)
      if rd("cur_node") ~= sn then break end
      if abort_on_vis and rd("bot_vis") == 1 and rd("bot_vis_spr_cnt") > 0 and rd("bot_ai_state") ~= 3 then
        break
      end
    end
    pad.up = false
    step(6)
  end
  clear_pad()
end

local function live_bot_visible()
  return rd("bot_vis") == 1 and rd("bot_vis_spr_cnt") > 0 and rd("bot_ai_state") ~= 3
end

local function aim_bot_target(headshot_only)
  local bx = rd("bot_sx")
  local by = rd("bot_sy")
  local lod = math.max(0, math.min(7, rd("bot_lod")))
  local h = LOD_H[lod + 1]
  local y_off = headshot_only and math.floor(h * 0.82) or math.floor(h * 0.55)
  local tx = math.max(18, math.min(238, bx))
  local ty = math.max(20, math.min(200, by - y_off))
  if rd("zap_valid") == 0 then
    zap.trigger = false
    point(math.max(40, math.min(216, bx)), math.min(108, ty))
  else
    local dx = math.max(-6.0, math.min(6.0, tx - hand.x))
    local dy = math.max(-6.0, math.min(6.0, ty - hand.y))
    point(hand.x + dx, hand.y + dy)
  end
  return tx, ty, h
end

local function ensure_reload()
  local cur_mag = emu.read(sym["wpn_mag"] + rd("wpn_id"), emu.memType.nesDebug)
  if cur_mag == 0 and rd("wpn_reload_timer") == 0 then
    zap.trigger = false
    pad.down = true; pad.b = true; step(4)
    pad.b = false; pad.down = false
    for _ = 1, 40 do
      step(1)
      if rd("wpn_reload_timer") == 0 then break end
    end
  end
end

local function duel_until(mode, max_ticks, kill_goal, do_recharge, headshots)
  local ticks = 0
  local did_rech = false
  local got_hit_fres = false
  local supercombined = false
  while ticks < max_ticks do
    if rd("game_state") ~= 1 then break end
    if kill_goal and rd("score_p") >= kill_goal then break end
    if mode == "needler" and supercombined and rd("blast_timer") == 0 then break end
    if live_bot_visible() then
      clear_pad()
      ensure_reload()
      local tx, ty, _ = aim_bot_target(headshots)
      local ax, ay = rd("aim_x"), rd("aim_y")
      if rd("zap_valid") == 1 and (rd("target_locked") == 1 or (math.abs(ax - tx) <= 22 and math.abs(ay - ty) <= 24)) then
        if mode == "pistol" then
          zap.trigger = (ticks % 10 < 3)
        elseif mode == "sniper" or mode == "rocket" then
          zap.trigger = (ticks % 18 < 4)
        else
          zap.trigger = true
        end
        if rd("dmg_dir_timer") >= 6 then
          mark_still("directional_dmg_edge", rec_frames)
        end
        if rd("flash_timer") >= 2 and mode == "ar" then
          mark_still("ar_aim", rec_frames)
        end
        if rd("hit_flash_bot") > 0 and rd("bot_shield") > 0 and rd("bot_vis_spr_cnt") >= 2 then
          got_hit_fres = true
          mark_still("shield_fresnel", rec_frames)
        end
        if mode == "plasma" and rd("proj_active") > 0 then
          mark_still("plasma_rifle", rec_frames)
        end
        if mode == "needler" then
          if rd("proj_active") > 0 and rd("proj_type") == 2 then
            mark_still("needler_fire", rec_frames)
          end
          if rd("blast_timer") >= 8 and rd("blast_pal") == 0 then
            supercombined = true
            mark_still("needler_supercombine", rec_frames)
          end
        end
      else
        zap.trigger = false
      end

      if do_recharge and (not did_rech) and got_hit_fres and rd("bot_shield") > 0 and rd("bot_shield") < 28 then
        did_rech = true
        zap.trigger = false
        for rt = 1, 90 do
          if not live_bot_visible() then break end
          aim_bot_target(false)
          if rd("bot_sh_delay") == 0 and rt > 45 and rd("bot_vis_spr_cnt") >= 2 then
            mark_still("shield_recharge", rec_frames)
          end
          step(1); ticks = ticks + 1
        end
      end

      step(1); ticks = ticks + 1
    else
      zap.trigger = false
      point(hand.x + math.max(-2.0, math.min(2.0, 128.0 - hand.x)),
            hand.y + math.max(-2.0, math.min(2.0, 88.0 - hand.y)))
      local cn, bn = rd("cur_node"), rd("bot_node")
      if rd("bot_ai_state") == 3 then
        for bi = 0, 2 do
          if emu.read(sym["bots_ai_state"] + bi, emu.memType.nesDebug) ~= 3 then
            bn = emu.read(sym["bots_node"] + bi, emu.memType.nesDebug)
            break
          end
        end
      end
      if cn == bn then bn = (cn == 13) and 9 or 13 end
      local wd = bfs_next_dir(cn, bn)
      if wd ~= nil and rd("cur_dir") ~= wd then
        local diff = (wd - rd("cur_dir")) % 4
        local btn = (diff == 3) and "left" or "right"
        pad[btn] = true
        for _ = 1, 60 do
          step(1); ticks = ticks + 1
          if rd("cur_dir") == wd or live_bot_visible() or (kill_goal and rd("score_p") >= kill_goal) or ticks >= max_ticks then break end
        end
        pad[btn] = false; step(8); ticks = ticks + 8
      elseif wd ~= nil and ticks < max_ticks then
        pad.up = true
        local sn = cn
        for _ = 1, 75 do
          step(1); ticks = ticks + 1
          if rd("cur_node") ~= sn or live_bot_visible() or (kill_goal and rd("score_p") >= kill_goal) or ticks >= max_ticks then break end
        end
        pad.up = false; step(8); ticks = ticks + 8
      else
        pad.right = true; step(35); ticks = ticks + 35; pad.right = false; step(6); ticks = ticks + 6
      end
    end
  end
  clear_pad(); zap.trigger = false
end

local function enter_gametype(mode_idx, pause_menu)
  point(128, 96)
  if pause_menu then step(140) else step(18) end
  mark_still("title_ring", rec_frames)
  press_btn("start", 4); step(pause_menu and 22 or 10)
  if pause_menu then
    press_btn("down", 4); step(16)
    press_btn("up", 4); step(16)
  end
  mark_still("menu_main", rec_frames)
  press_btn("a", 4); step(pause_menu and 18 or 8)   -- 1P VS 3 BOTS
  press_btn("a", 4); step(pause_menu and 18 or 8)   -- BATTLE CREEK
  if pause_menu then mark_still("menu_map", rec_frames) end
  press_btn("a", 4); step(pause_menu and 18 or 8)   -- GAMETYPE
  for _ = 1, mode_idx do
    press_btn("down", 4); step(pause_menu and 14 or 6)
  end
  step(pause_menu and 14 or 4)
  mark_still("menu_gametype", rec_frames)
  press_btn("a", 4); step(18)
  assert(rd("game_state") == 1 and rd("game_mode") == mode_idx,
    string.format("Failed launching mode=%d! state=%d mode=%d", mode_idx, rd("game_state"), rd("game_mode")))
  emu.write(sym["zap_opt_mode"], 2, emu.memType.nesDebug) -- disable optical white flash during visual showcase recording
end

local function seek_bot(max_hops)
  local hops = 0
  while (not live_bot_visible()) and hops < (max_hops or 14) do
    hops = hops + 1
    local cn, bn = rd("cur_node"), rd("bot_node")
    if rd("bot_ai_state") == 3 then
      for bi = 0, 2 do
        if emu.read(sym["bots_ai_state"] + bi, emu.memType.nesDebug) ~= 3 then
          bn = emu.read(sym["bots_node"] + bi, emu.memType.nesDebug)
          break
        end
      end
    end
    if cn == bn then bn = (cn == 13) and 9 or 13 end
    local wd = bfs_next_dir(cn, bn)
    if wd ~= nil then
      turn_to(wd)
      local sn = cn
      pad.up = true
      for _ = 1, 75 do
        step(1)
        if rd("cur_node") ~= sn or live_bot_visible() then break end
      end
      pad.up = false; step(6)
    else
      press_btn("right", 14)
    end
  end
  clear_pad()
end

local function mark_dropped_loot_view()
  if rd("drop_timer") == 0 then return end
  local dn = rd("drop_node")
  local cn = rd("cur_node")
  if dn == cn then
    local edges = EDGES[cn] or {}
    for d, nxt in pairs(edges) do
      turn_to(d)
      local sn = cn
      pad.up = true
      for _ = 1, 70 do
        step(1)
        if rd("cur_node") ~= sn then break end
      end
      pad.up = false; step(6)
      turn_to((d + 2) % 4)
      break
    end
  else
    local wd = bfs_next_dir(cn, dn)
    if wd ~= nil then turn_to(wd) end
  end
  for _ = 1, 24 do
    if rd("blast_timer") == 0 then break end
    step(1)
  end
  step(12)
  mark_still("dropped_loot", rec_frames)
end

local function has_pickup_sprite()
  local ob = sym["oam_buf"]
  for si = 0, 63 do
    local yy = emu.read(ob + si * 4, emu.memType.nesDebug)
    local tl = emu.read(ob + si * 4 + 1, emu.memType.nesDebug)
    if yy < 224 and ((tl >= 0x4A and tl <= 0x60) or tl == 0x18 or tl == 0x42) then
      if yy > 32 then return true end
    end
  end
  return false
end

local function wait_ctf_banner_on(max_f)
  local ob = sym["oam_buf"]
  for _ = 1, (max_f or 10) do
    for si = 0, 63 do
      local yy = emu.read(ob + si * 4, emu.memType.nesDebug)
      local xx = emu.read(ob + si * 4 + 3, emu.memType.nesDebug)
      if yy >= 38 and yy <= 41 and xx >= 70 and xx <= 74 then
        return
      end
    end
    step(1)
  end
end

local function scan_for_bot(max_steps, keep_wpn)
  local steps = 0
  while (not live_bot_visible()) and steps < (max_steps or 320) do
    for _, d in ipairs({0, 3, 2, 1}) do
      turn_to(d)
      step(10); steps = steps + 10
      if live_bot_visible() then break end
    end
    if not live_bot_visible() then
      local cn = rd("cur_node")
      local tgt = (cn == 9) and 13 or 9
      local wd = bfs_next_dir(cn, tgt)
      if wd ~= nil then
        turn_to(wd)
        local sn = cn
        pad.up = true
        for _ = 1, 70 do
          step(1); steps = steps + 1
          if rd("cur_node") ~= sn or live_bot_visible() then break end
        end
        pad.up = false; step(6); steps = steps + 6
      end
    end
  end
  if keep_wpn and rd("wpn_id") ~= keep_wpn then
    for _ = 1, 7 do
      if rd("wpn_id") == keep_wpn then break end
      press_btn("select", 4); step(6)
    end
  end
  clear_pad()
end

local function run_clip_01_slayer()
  -- 1) Halo Ring Menu (uninterrupted Halo Theme + Pulse 1 menu nav)
  local s0 = rec_frames + 1
  enter_gametype(0, true)
  -- Frame world weapon & grenade pickups cleanly at Node 6 facing East (Node 9 Frag + Node 10/7)!
  go_node(6, 6)
  for _, d in ipairs({0, 1, 3}) do
    turn_to(d); sweep(156, 72, 8); step(10)
    if has_pickup_sprite() then
      mark_still("world_pickups", rec_frames)
      break
    end
  end
  -- Frag Grenade toss (Open CE left arm + 3D grenade) + HUGE 40x48 blast over creek
  turn_to(0); sweep(128, 118, 10)
  press_btn("start", 4)
  for gf = 1, 68 do
    step(1)
    if gf == 10 and not stills.grenade_throw then
      mark_still("grenade_throw", rec_frames)
    end
    if rd("blast_timer") >= 8 and rd("blast_timer") <= 13 then
      mark_still("action_grenade", rec_frames)
    end
  end
  add_seg("slayer_intro_pickups_frag", s0, rec_frames)

  -- 2) Directional Red Damage Edge + AR Shield Fresnel + Dead Spartan Dropped Loot!
  go_node(9, 6)
  scan_for_bot(320, 0)
  local pre_ar = rec_frames + 1
  local s_ar = pre_ar
  for _ = 1, 240 do
    if live_bot_visible() then
      aim_bot_target(false)
      if rd("dmg_dir_timer") >= 6 then
        mark_still("directional_dmg_edge", rec_frames)
        s_ar = math.max(pre_ar, rec_frames - 4)
        break
      end
    else
      scan_for_bot(100, 0)
    end
    step(1)
  end
  duel_until("ar", 640, rd("score_p") + 1, true, false)
  mark_dropped_loot_view()
  add_seg("slayer_ar_drop", s_ar, rec_frames)

  -- 3) Sticky Plasma Grenade (Down+Start) sticking onto Red Spartan -> HUGE Cyan Blast!
  scan_for_bot(320, 0)
  local s_stk = rec_frames + 1
  for t = 1, 55 do
    if live_bot_visible() then
      aim_bot_target(false)
      if rd("zap_valid") == 1 and (rd("target_locked") == 1 or math.abs(rd("aim_x") - rd("bot_sx")) <= 16) and t >= 6 then
        break
      end
    end
    step(1)
  end
  pad.down = true; pad.start = true; step(4); pad.start = false; pad.down = false
  for _ = 1, 96 do
    step(1)
    if live_bot_visible() then aim_bot_target(false) end
    if rd("gren_stuck") == 1 then mark_still("sticky_plasma_stick", rec_frames) end
    if rd("blast_timer") >= 8 and rd("blast_timer") <= 14 and rd("blast_pal") == 2 then
      mark_still("sticky_plasma_blast", rec_frames)
    end
  end
  if not stills.dropped_loot then mark_dropped_loot_view() end
  add_seg("slayer_sticky_plasma", s_stk, rec_frames)

  -- 4) M6D Pistol Kill (headshot) + 1P Weapon Melee swing
  press_btn("select", 4); step(8)
  scan_for_bot(280, 1)
  local s_ps = rec_frames + 1
  duel_until("pistol", 480, rd("score_p") + 1, false, true)
  mark_still("pistol_kill", rec_frames - 4)
  press_btn("b", 4); step(10)
  mark_still("melee_bash", rec_frames)
  step(16)
  add_seg("slayer_pistol", s_ps, rec_frames)

  -- 5) Plasma Rifle (Node 7 -> Node 0 -> Node 4 -> Node 6/9 avoids other weapon pads!)
  go_node(7, 20)
  go_node(9, 10)
  scan_for_bot(260, 2)
  local s_pr = rec_frames + 1
  duel_until("plasma", 360, rd("score_p") + 1, false, false)
  if not stills.plasma_rifle then
    zap.trigger = true; step(18); mark_still("plasma_rifle", rec_frames - 4); zap.trigger = false
  end
  add_seg("slayer_plasma_rifle", s_pr, rec_frames)

  -- 6) Fixed Plasma Pistol Hold + HUGE 32x32 Green Overcharge Vortex + 24x32 Overcharge Bolt (Node 10 -> 14 -> 13)
  go_node(10, 20)
  go_node(13, 6)
  scan_for_bot(260, 3)
  local s_pp = rec_frames + 1
  if live_bot_visible() then
    for _ = 1, 18 do aim_bot_target(false); step(1) end
  else
    sweep(132, 92, 12)
  end
  zap.trigger = true
  for hf = 1, 28 do
    if live_bot_visible() then aim_bot_target(false) end
    step(1)
    if hf == 22 then mark_still("plasma_pistol_charge", rec_frames) end
  end
  zap.trigger = false
  for _ = 1, 28 do
    step(1)
    if rd("proj_active") == 1 and rd("proj_type") == 5 and rd("proj_timer") <= 9 then
      mark_still("plasma_pistol_overcharge", rec_frames)
    end
  end
  if not stills.plasma_pistol_overcharge then mark_still("plasma_pistol_overcharge", rec_frames - 10) end
  for _ = 1, 44 do
    step(1)
    if rd("pp_overheat") == 0 then break end
  end
  add_seg("slayer_plasma_pistol", s_pp, rec_frames)

  -- 7) Fixed Type-33 Needler (Blue Cuff + Hot-Pink Needles + Supercombine, Node 5 -> 13 Creek Center)
  go_node(5, 18)
  go_node(13, 8)
  scan_for_bot(320, 4)
  local s_nd = rec_frames + 1
  duel_until("needler", 680, rd("score_p") + 1, false, false)
  add_seg("slayer_needler", s_nd, rec_frames)
end

local function sniper_headshot_with_zoom(want_zoom, still_label)
  assert(rd("wpn_id") == 5, "Must hold Sniper Rifle! wpn=" .. rd("wpn_id"))
  while rd("sniper_zoom") ~= want_zoom do
    press_btn("b", 4); step(10)
  end
  ensure_reload()
  local pre_score = rd("score_p")
  local got_kill = false
  local shot_frame = nil
  local ticks = 0
  local patrol_dirs = {3, 0, 2, 1}
  local p_idx = 1

  while ticks < 650 do
    if rd("game_state") ~= 1 then break end
    if live_bot_visible() then
      local tx, ty, h = aim_bot_target(true)
      local ax, ay = rd("aim_x"), rd("aim_y")
      local by = rd("bot_sy")
      local h75 = math.floor(h * 0.75)
      if rd("target_locked") == 1 and rd("zap_valid") == 1 and ay <= (by - h75) and math.abs(ax - tx) <= 10 and rd("wpn_fire_timer") == 0 then
        ensure_reload()
        local f_start = rec_frames
        zap.trigger = true; step(4); zap.trigger = false
        for dt = 1, 22 do
          step(1); ticks = ticks + 1
          if rd("wpn_id") == 5 and rd("tracer_timer") >= 5 and dt <= 6 then
            mark_still(still_label, rec_frames)
          end
          if rd("score_p") > pre_score then
            got_kill = true
            shot_frame = shot_frame or f_start
          end
        end
        if got_kill then break end
      end
      step(1); ticks = ticks + 1
    else
      zap.trigger = false
      point(128, 72)
      -- Wait/scan overlooking canyon from high ground before walking
      if ticks % 45 == 0 then
        p_idx = (p_idx % 4) + 1
        turn_to(patrol_dirs[p_idx])
      end
      -- If bots aren't in line of sight after 180 ticks, hop between Sniper Ledge (26) and Arch (28) while keeping Sniper!
      if ticks > 180 and ticks % 140 == 0 then
        local alt = (rd("cur_node") == 26) and 11 or 26
        go_node(alt, 4, true)
      end
      step(1); ticks = ticks + 1
    end
  end
  if not stills[still_label] then
    -- Fallback trigger so contrail still exists even if moving target barely sidestepped
    point(128, 88); step(8)
    zap.trigger = true; step(4); zap.trigger = false
    step(4); mark_still(still_label, rec_frames)
  end
  return got_kill, shot_frame
end

local function run_clip_02_sniper_rocket()
  enter_gametype(0, false)
  -- Ladder Air Lift 8 -> 26 (North Sniper Ledge)
  go_node(8, 12)
  local s_lift = rec_frames + 1
  go_node(26, 4) -- Air lift up -> auto equips WPN_SNIPER (5)!
  turn_to(3)
  sweep(128, 124, 8); step(14)
  mark_still("sniper_ledge_down", rec_frames)
  add_seg("sniper_lift", s_lift, rec_frames)

  -- No-Scope, 2X, and 10X Headshots (each sliced tightly around shot window!)
  local s_k0 = rec_frames + 1
  local k0, f0 = sniper_headshot_with_zoom(0, "sniper_noscope")
  add_seg("sniper_k0", math.max(s_k0, (f0 or rec_frames) - 35), rec_frames)

  local s_k1 = rec_frames + 1
  local k1, f1 = sniper_headshot_with_zoom(1, "sniper_2x")
  add_seg("sniper_k1", math.max(s_k1, (f1 or rec_frames) - 35), rec_frames)

  local s_k2 = rec_frames + 1
  local k2, f2 = sniper_headshot_with_zoom(2, "sniper_10x")
  while rd("sniper_zoom") ~= 0 do
    press_btn("b", 4); step(8)
  end
  add_seg("sniper_k2", math.max(s_k2, (f2 or rec_frames) - 35), rec_frames)
  print(string.format("SNIPER_CLIP kills: noscope=%s 2x=%s 10x=%s score=%d",
    tostring(k0), tostring(k1), tostring(k2), rd("score_p")))

  -- Jump across 26 -> 28 (Rocket Arch Top -> equips SPNKr Rocket Launcher WPN 6)
  local s_rk = rec_frames + 1
  go_node(28, 6)
  if rd("wpn_id") ~= 6 then
    for _ = 1, 7 do
      if rd("wpn_id") == 6 then break end
      press_btn("select", 4); step(10)
    end
  end
  assert(rd("wpn_id") == 6, "Expected SPNKr Rocket Launcher (6) on Node 28! wpn=" .. rd("wpn_id"))
  turn_to(2)
  sweep(128, 128, 8); step(14)
  mark_still("rocket_arch_down", rec_frames)
  turn_to(0); step(14)
  turn_to(3); step(12)
  -- Aim downward at visible bot if any, else down over central creek bridge
  local aimed = false
  for t_rk = 1, 80 do
    if live_bot_visible() then
      aim_bot_target(false)
      if rd("target_locked") == 1 and rd("bot_sx") < 120 then aimed = true; break end
    else
      point(92, 114)
      if t_rk == 40 then turn_to(2) end
    end
    step(1)
  end
  if not aimed then sweep(92, 114, 16) end
  local pre_mag = emu.read(sym["wpn_mag"] + 6, emu.memType.nesDebug)
  zap.trigger = true; step(5); zap.trigger = false
  for _ = 1, 46 do
    step(1)
    if rd("blast_timer") >= 8 and rd("blast_timer") <= 14 then
      mark_still("rocket_arch", rec_frames)
    end
  end
  local post_mag = emu.read(sym["wpn_mag"] + 6, emu.memType.nesDebug)
  assert(post_mag < pre_mag or rd("wpn_reload_timer") > 0, "Expected Rocket Launcher to fire!")
  if not stills.rocket_arch then mark_still("rocket_arch", rec_frames - 14) end
  add_seg("rocket_arch", s_rk, rec_frames)
end

local GROUND_SKIP = {[26]=true, [27]=true, [28]=true, [29]=true}

local function bfs_next_dir_ground(src, dst)
  if src == dst or not EDGES[src] then return nil end
  local q = {{n=src, d=nil}}
  local seen = {[src]=true}
  local qi = 1
  while qi <= #q do
    local cur = q[qi]; qi = qi + 1
    for dir, nxt in pairs(EDGES[cur.n] or {}) do
      local fd = cur.d or dir
      if nxt == dst then return fd end
      if (not seen[nxt]) and (not GROUND_SKIP[nxt]) then
        seen[nxt] = true
        q[#q + 1] = {n=nxt, d=fd}
      end
    end
  end
  return bfs_next_dir(src, dst)
end

local function bfs_dist(src, dst)
  if src == dst then return 0 end
  if not EDGES[src] then return 99 end
  local q = {{n=src, d=0}}
  local seen = {[src]=true}
  local qi = 1
  while qi <= #q do
    local cur = q[qi]; qi = qi + 1
    for _, nxt in pairs(EDGES[cur.n] or {}) do
      if nxt == dst then return cur.d + 1 end
      if (not seen[nxt]) and (not GROUND_SKIP[nxt]) then
        seen[nxt] = true
        q[#q + 1] = {n=nxt, d=cur.d + 1}
      end
    end
  end
  return 99
end

local function closest_live_bot_slot()
  local cn = rd("cur_node")
  local best_bi = 0
  local best_bn = rd("bot_node")
  local best_d = 999
  for bi = 0, 2 do
    if emu.read(sym["bots_ai_state"] + bi, emu.memType.nesDebug) ~= 3 then
      local bn = emu.read(sym["bots_node"] + bi, emu.memType.nesDebug)
      local dd = bfs_dist(cn, bn)
      if bn == 0 or bn == 24 or GROUND_SKIP[bn] then
        dd = dd + 20
      end
      if dd < best_d then
        best_d = dd
        best_bi = bi
        best_bn = bn
      end
    end
  end
  return best_bi, best_bn
end

local function step_one_hop(wd)
  if wd == nil then step(1); return 1 end
  local f0 = rec_frames
  turn_to(wd)
  local sn = rd("cur_node")
  pad.up = true
  for _ = 1, 75 do
    step(1)
    if rd("cur_node") ~= sn then break end
  end
  pad.up = false
  step(6)
  return rec_frames - f0
end

local function settle_for_melee(n_frames)
  for _ = 1, (n_frames or 10) do
    step(1)
    if live_bot_visible() and rd("bot_lod") >= 4 and rd("wpn_melee_timer") == 0 then
      return true
    end
  end
  return false
end

local function hunt_and_melee_kill(still_label, max_frames)
  local ticks = 0
  local limit = max_frames or 1400
  local lock_bi = nil
  while ticks < limit and rd("game_state") == 1 do
    if rd("game_mode") == 1 and rd("ctf_flag_carrier") ~= 1 then
      local tgt = (rd("ctf_flag_carrier") == 2) and rd("ctf_flag_node") or 24
      go_node(tgt, 18); step(4)
      ticks = ticks + 60
      lock_bi = nil
    elseif rd("game_mode") == 2 and rd("ball_carrier") ~= 1 then
      go_node(rd("ball_node"), 18); step(4)
      ticks = ticks + 60
      lock_bi = nil
    elseif live_bot_visible() and rd("bot_lod") >= 4 and rd("wpn_melee_timer") == 0 then
      clear_pad()
      aim_bot_target(false); step(2)
      pad.b = true; step(3); pad.b = false; step(1)
      mark_still(still_label, rec_frames)
      step(26)
      return true
    else
      local bn
      if live_bot_visible() then
        bn = rd("bot_node")
      else
        if lock_bi == nil or emu.read(sym["bots_ai_state"] + lock_bi, emu.memType.nesDebug) == 3 then
          lock_bi, bn = closest_live_bot_slot()
        else
          bn = emu.read(sym["bots_node"] + lock_bi, emu.memType.nesDebug)
          local _, c_bn = closest_live_bot_slot()
          if bfs_dist(rd("cur_node"), c_bn) <= 1 then
            lock_bi, bn = closest_live_bot_slot()
          end
        end
      end
      local cn = rd("cur_node")
      local ready_melee = false
      if (not live_bot_visible()) and bfs_dist(cn, bn) <= 2 then
        for _, sd in ipairs({2, 0, 3, 1}) do
          local f_s = rec_frames
          turn_to(sd)
          ready_melee = settle_for_melee(10)
          ticks = ticks + (rec_frames - f_s)
          if ready_melee or live_bot_visible() then
            bn = rd("bot_node")
            break
          end
        end
      end
      if ready_melee or (live_bot_visible() and rd("bot_lod") >= 4 and rd("wpn_melee_timer") == 0) then
        -- Next iteration melees immediately
      elseif bn == 0 or bn == 24 or GROUND_SKIP[bn] then
        local f0 = rec_frames
        if cn ~= 8 then
          go_node(8, 12, true)
          settle_for_melee(10)
        else
          for _, sd in ipairs({2, 0, 3}) do
            turn_to(sd)
            if settle_for_melee(12) or live_bot_visible() then break end
          end
          if not live_bot_visible() then
            go_node(9, 6, true)
            settle_for_melee(10)
          end
          lock_bi = nil
        end
        ticks = ticks + (rec_frames - f0)
      elseif cn == bn then
        local took = false
        for d, dst in pairs(EDGES[cn] or {}) do
          if (not GROUND_SKIP[dst]) and dst ~= 0 then
            ticks = ticks + step_one_hop(d)
            local f_t = rec_frames
            turn_to((d + 2) % 4)
            settle_for_melee(10)
            ticks = ticks + (rec_frames - f_t)
            took = true
            break
          end
        end
        if not took then step(1); ticks = ticks + 1 end
      else
        local wd = bfs_next_dir_ground(cn, bn)
        if wd ~= nil then
          local f0 = rec_frames
          turn_to(wd)
          local melee_now = settle_for_melee(10)
          ticks = ticks + (rec_frames - f0)
          if not melee_now then
            local sn = rd("cur_node")
            local f1 = rec_frames
            local hit_melee = false
            pad.up = true
            for _ = 1, 75 do
              step(1)
              if live_bot_visible() and rd("bot_lod") >= 4 then
                hit_melee = true
                break
              end
              if rd("cur_node") ~= sn then break end
            end
            pad.up = false
            if not hit_melee then settle_for_melee(10) end
            ticks = ticks + (rec_frames - f1)
          end
        else
          step(1); ticks = ticks + 1
        end
      end
    end
  end
  return false
end

local function run_clip_03_ctf()
  local s_menu = rec_frames + 1
  enter_gametype(1, false)
  -- Frame 32px 3D Red Flag Stand from Red Base Roof (Node 4 dir=2 -> Node 0)
  go_node(4, 18)
  turn_to(2); sweep(156, 72, 8); step(10)
  mark_still("ctf_flag_stand", rec_frames)
  add_seg("ctf_menu", s_menu, rec_frames)

  -- Wait inside Red Base North (Node 1, zero LOS to 26->11->8->5->0) for Red Spartan to steal our Red Flag!
  go_node(1, 6)
  for _ = 1, 7 do
    if rd("wpn_id") == 6 then break end
    press_btn("select", 4); step(8)
  end
  local w_ticks = 0
  while rd("ctf_bot_carrier") == 0 and w_ticks < 800 do
    step(1); w_ticks = w_ticks + 1
  end
  assert(rd("ctf_bot_carrier") >= 1 and rd("ctf_bot_carrier") <= 3,
    "Expected Red Spartan to steal Red Flag within 800 frames! carrier=" .. rd("ctf_bot_carrier"))

  -- Move to West Mid Canyon (Node 9, facing West) so enemy carrier is unblocked exiting 0->4->6 into Node 9's LOS!
  go_node(9, 8)
  turn_to(2)
  point(128, 36)
  step(4)
  local s_ret = rec_frames + 1
  local h_ticks = 0
  while rd("ctf_bot_carrier") >= 1 and rd("ctf_bot_carrier") <= 3 and h_ticks < 1100 do
    local bc = rd("ctf_bot_carrier")
    local c_idx = bc - 1
    local c_node = emu.read(sym["bots_node"] + c_idx, emu.memType.nesDebug)
    local c_vis = emu.read(sym["bots_vis"] + c_idx, emu.memType.nesDebug)
    local c_lod = math.max(0, math.min(7, emu.read(sym["bots_lod"] + c_idx, emu.memType.nesDebug)))
    if c_vis == 1 then
      clear_pad()
      local c_sx = emu.read(sym["bots_sx"] + c_idx, emu.memType.nesDebug)
      local c_sy = emu.read(sym["bots_sy"] + c_idx, emu.memType.nesDebug)
      local ty = math.max(20, math.min(72, c_sy - 20))
      local tx = math.max(18, math.min(238, c_sx))
      if rd("zap_valid") == 0 then
        zap.trigger = false
        point(128 + math.sin(h_ticks * 0.3) * 20, 36)
        step(1); h_ticks = h_ticks + 1
      else
        local dx = math.max(-6.0, math.min(6.0, tx - hand.x))
        local dy = math.max(-6.0, math.min(6.0, ty - hand.y))
        point(hand.x + dx, hand.y + dy)
        local want_fire = (c_node ~= 0) and (rd("wpn_fire_timer") == 0) and (rd("wpn_reload_timer") == 0) and (rd("proj_active") == 0)
          and (math.abs(rd("aim_x") - c_sx) < 40) and (math.abs(rd("aim_y") - c_sy) < 50)
        if rd("active_bot_idx") == c_idx and want_fire then
          zap.trigger = (h_ticks % 4 < 2)
        elseif want_fire and math.abs(rd("aim_x") - c_sx) < 24 then
          zap.trigger = (h_ticks % 4 < 2)
        else
          zap.trigger = false
        end
        step(1); h_ticks = h_ticks + 1
      end
    else
      zap.trigger = false
      local cn = rd("cur_node")
      if c_node == 0 then
        clear_pad()
        if cn ~= 9 then go_node(9, 8) end
        turn_to(2)
        point(128, 36)
        step(4)
        h_ticks = h_ticks + 4
      elseif cn == 9 and (c_node == 4 or c_node == 6) then
        turn_to(2)
        step(4)
        h_ticks = h_ticks + 4
      elseif cn == c_node then
        local chosen_d = nil
        local fallback_d = nil
        for d, dst in pairs(EDGES[cn] or {}) do
          if fallback_d == nil then fallback_d = d end
          if dst ~= 0 then
            chosen_d = d
            break
          end
        end
        local d = chosen_d or fallback_d
        if d ~= nil then
          h_ticks = h_ticks + step_one_hop(d)
          turn_to((d + 2) % 4)
        else
          step(4); h_ticks = h_ticks + 4
        end
      else
        local wd = bfs_next_dir(cn, c_node)
        if wd ~= nil then
          h_ticks = h_ticks + step_one_hop(wd)
        else
          step(4); h_ticks = h_ticks + 4
        end
      end
    end
  end
  zap.trigger = false; clear_pad()
  assert(rd("ctf_bot_carrier") == 255, "Expected Red Flag dropped (255)! carrier=" .. rd("ctf_bot_carrier"))

  local rn = rd("ctf_red_node")
  if rd("cur_node") == rn then
    go_node(5, 4)
    rn = rd("ctf_red_node")
  end
  local wd_r = bfs_next_dir(rd("cur_node"), rn)
  if wd_r ~= nil then turn_to(wd_r) end
  step(6)
  mark_still("ctf_flag_dropped", rec_frames)
  for _ = 1, 3 do
    if rd("ctf_bot_carrier") ~= 255 then break end
    go_node(rd("ctf_red_node"), 20)
    step(6)
  end
  assert(rd("ctf_bot_carrier") == 0,
    string.format("Expected FLAG RETURNED (carrier=0)! carrier=%d cur=%d red_node=%d",
      rd("ctf_bot_carrier"), rd("cur_node"), rd("ctf_red_node")))
  step(4); wait_ctf_banner_on(10)
  mark_still("ctf_flag_returned", rec_frames)
  step(28)
  add_seg("ctf_return", math.max(s_ret, rec_frames - 280), rec_frames)

  -- Push to Blue Base (Node 24) & steal Blue Flag -> score 1-hit Flagpole Melee Kill!
  go_node(19, 18)
  for _ = 1, 4 do
    if rd("ctf_flag_carrier") == 1 then break end
    go_node(24, 16)
    step(6)
  end
  assert(rd("ctf_flag_carrier") == 1, "Failed to pick up Blue Flag at Node 24! node=" .. rd("cur_node"))
  local s_melee = rec_frames
  step(14)
  mark_still("ctf_flag_carry", rec_frames)
  go_node(8, 14, true)
  settle_for_melee(10)

  local ok_f = hunt_and_melee_kill("ctf_flag_melee_kill", 1400)
  assert(ok_f, "Expected real Flagpole Melee Kill on live Red Spartan!")
  clear_pad(); zap.trigger = false
  add_seg("ctf_melee_kill", math.max(s_melee, rec_frames - 260), rec_frames)

  -- Carry Blue Flag home to Red Base Flag Stand (Node 0) & capture!
  local s_cap = rec_frames + 1
  local ticks = 0
  while rd("game_state") == 1 and rd("score_p") == 0 and ticks < 1600 do
    if rd("ctf_flag_carrier") == 1 then
      local cn = rd("cur_node")
      if cn == 0 then
        if rd("ctf_bot_carrier") == 255 then
          go_node(rd("ctf_red_node"), 10)
        elseif rd("ctf_bot_carrier") >= 1 and rd("ctf_bot_carrier") <= 3 then
          local bc = rd("ctf_bot_carrier")
          local c_node = emu.read(sym["bots_node"] + (bc - 1), emu.memType.nesDebug)
          if c_node == 0 then
            go_node(9, 8); turn_to(2); step(8)
          else
            go_node(c_node, 6, true)
            if live_bot_visible() and rd("bot_lod") >= 4 and rd("wpn_melee_timer") == 0 then
              aim_bot_target(false); press_btn("b", 4); step(10)
            end
          end
        end
        step(4); ticks = ticks + 4
      else
        local wd = bfs_next_dir(cn, 0)
        if wd ~= nil then
          ticks = ticks + step_one_hop(wd)
        else
          step(1); ticks = ticks + 1
        end
      end
    else
      go_node(24, 20)
    end
  end
  assert(rd("score_p") >= 1, "Expected CTF Flag Capture score_p >= 1!")
  step(4); wait_ctf_banner_on(10)
  mark_still("ctf_flag_capture", rec_frames)
  step(34)
  clear_pad(); zap.trigger = false
  add_seg("ctf_capture", math.max(s_cap, rec_frames - 200), rec_frames)
end

local function run_clip_04_oddball()
  local s_menu = rec_frames + 1
  enter_gametype(2, false)
  local menu_end = rec_frames
  add_seg("oddball_menu", math.max(s_menu, menu_end - 80), menu_end)

  -- Frame 3D Oddball Skull on creek floor from Node 11 South -> Node 13 (4.5m ahead)
  go_node(8, 16)
  go_node(11, 12)
  local s_ball = rec_frames + 1
  turn_to(3); sweep(156, 72, 8); step(12)
  mark_still("oddball_stand", rec_frames)
  local bn = rd("ball_node")
  go_node(bn, 18)
  for _ = 1, 90 do
    if rd("ball_carrier") == 1 then break end
    go_node(rd("ball_node"), 6)
    step(4)
  end
  step(14)
  mark_still("oddball_hold", rec_frames)

  -- Hunt a live Red Spartan & score a 1-hit Oddball Skull Melee Kill!
  local s_bm = rec_frames
  local ok_b = hunt_and_melee_kill("oddball_melee_kill", 1400)
  assert(ok_b, "Expected real Oddball Skull Melee Kill on live Red Spartan!")
  zap.trigger = false; clear_pad()
  add_seg("oddball_action", math.max(s_ball, s_bm - 140), rec_frames)
end

local script = coroutine.create(function()
  step(START_REC_FRAME + 2)
  if clip_name == "clip_01_slayer" then
    run_clip_01_slayer()
  elseif clip_name == "clip_02_sniper_rocket" then
    run_clip_02_sniper_rocket()
  elseif clip_name == "clip_03_ctf" then
    run_clip_03_ctf()
  elseif clip_name == "clip_04_oddball" then
    run_clip_04_oddball()
  else
    error("Unknown M_CLIP: " .. tostring(clip_name))
  end

  local seg_parts = {}
  for _, sg in ipairs(segments) do
    seg_parts[#seg_parts + 1] = string.format('{"name":"%s","s":%d,"e":%d}', sg.name, sg.s, sg.e)
  end
  local st_parts = {}
  for k, v in pairs(stills) do
    st_parts[#st_parts + 1] = string.format('"%s":%d', k, v)
  end

  local mf = assert(io.open(out .. "/events.json", "w"))
  mf:write(string.format(
    '{"clip":"%s","total_frames":%d,"max_spr_scanline":%d,"score_p":%d,"score_e":%d,"segments":[%s],"stills":{%s}}\n',
    clip_name, rec_frames, max_spr_scanline, rd("score_p"), rd("score_e"),
    table.concat(seg_parts, ","), table.concat(st_parts, ",")
  ))
  mf:close()
  apu:close()
  assert(max_spr_scanline <= 8, string.format("%s exceeded 8 sprites/scanline! max=%d", clip_name, max_spr_scanline))
  print(string.format("CLIP %s COMPLETE: frames=%d max_spr=%d score=%d-%d",
    clip_name, rec_frames, max_spr_scanline, rd("score_p"), rd("score_e")))
end)

emu.addEventCallback(function()
  raw_frames = raw_frames + 1
  check_oam_scanlines()
  if raw_frames >= START_REC_FRAME then
    rec_frames = rec_frames + 1
    local f = assert(io.open(string.format("%s/f%05d.png", out, rec_frames), "wb"))
    f:write(emu.takeScreenshot())
    f:close()
  end

  if coroutine.status(script) == "dead" then return end
  local ok, err = coroutine.resume(script)
  if not ok then
    print("MONTAGE ERR:", err)
    apu:close()
    emu.stop(1)
  elseif coroutine.status(script) == "dead" then
    emu.stop(0)
  end
end, emu.eventType.endFrame)
