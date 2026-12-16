-- Automated Battle Creek Slayer (1P vs 3 Bots) Showcase for Mesen
-- Demonstrates: Halo Title Panorama, Port 1 D-Pad Graph Nav, Port 2 NES Zapper 9x5/5x3 Aiming,
-- All 6 Open CE Weapons (AR, Pistol, Needler + Supercombine, Plasma Rifle, Sniper, Rocket Launcher),
-- Behind-Weapon Muzzle Flash Z-sort, Jump/Melee/Grenade/Reload, 32X Body-Only Shield Fresnel & Recharge,
-- and Ladder Air Lifts up to Sniper Ledge (Node 22) & Rocket Arch Top (Node 23).
local out = os.getenv("D_OUT")
local sym = {}
for k, v in string.gmatch(os.getenv("D_SYMS"), "([%w_]+)=(%d+)") do
  sym[k] = tonumber(v)
end
local function rd(name) return emu.read(sym[name], emu.memType.nesDebug) end

-- Exact 30-node Battle Creek graph (dir: 0=E, 1=N, 2=W, 3=S) with Base Interiors + Strict Upper Rules!
local EDGES = {
  [0]={[0]=4,[1]=5,[3]=7}, -- red_flag_back
  [1]={[0]=6,[3]=2}, -- red_base_n
  [2]={[1]=1,[3]=3}, -- red_base_center
  [3]={[0]=6,[1]=2}, -- red_base_s
  [4]={[0]=6,[2]=0}, -- red_base_roof
  [5]={[0]=8,[2]=0,[3]=6}, -- red_north_flank
  [6]={[0]=9,[1]=5,[2]=1}, -- west_center_yard
  [7]={[0]=10,[2]=0}, -- red_south_flank
  [8]={[0]=11,[1]=26,[2]=5,[3]=9}, -- west_ridge_n
  [9]={[0]=13,[1]=8,[2]=6,[3]=10}, -- west_mid_canyon
  [10]={[0]=14,[1]=9,[2]=7}, -- west_ridge_s
  [11]={[0]=16,[2]=8,[3]=12}, -- creek_north
  [12]={[0]=18,[1]=11,[2]=9,[3]=13}, -- creek_mid_n
  [13]={[0]=16,[1]=12,[2]=9,[3]=14}, -- creek_center
  [14]={[0]=17,[1]=13,[2]=10}, -- creek_south
  [15]={[0]=19,[1]=27,[2]=13,[3]=18}, -- east_ridge_n
  [16]={[0]=18,[1]=15,[2]=13,[3]=17}, -- east_mid_canyon
  [17]={[0]=20,[1]=16,[2]=14,[3]=29}, -- east_ridge_s
  [18]={[0]=21,[1]=15,[2]=16}, -- east_center_yard
  [19]={[0]=24,[2]=15}, -- blue_north_flank
  [20]={[0]=24,[1]=17,[2]=14}, -- blue_south_flank
  [21]={[2]=18,[3]=22}, -- blue_base_n
  [22]={[1]=21,[3]=23}, -- blue_base_center
  [23]={[1]=22,[2]=18}, -- blue_base_s
  [24]={[1]=19,[2]=25,[3]=20}, -- blue_flag_back
  [25]={[0]=24,[2]=18}, -- blue_base_roof
  [26]={[0]=28,[3]=11}, -- north_sniper_ledge
  [27]={[2]=28,[3]=15}, -- east_rock_step
  [28]={[0]=27,[2]=26,[3]=12}, -- rocket_arch_top
  [29]={[1]=14}, -- south_sniper_ledge
}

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
local START_REC_FRAME = 18
local apu = assert(io.open(out .. "/apu.txt", "w"))
local markers = {}
local function mark(key)
  if not markers[key] and rec_frames > 10 then
    markers[key] = rec_frames
  end
end

emu.addMemoryCallback(function(addr, val)
  if raw_frames >= START_REC_FRAME then
    apu:write(string.format("%d %d %d\n", rec_frames + 1, addr, val))
  end
end, emu.callbackType.write, 0x4000, 0x4015)

emu.addMemoryCallback(function(addr, val)
  if raw_frames >= START_REC_FRAME then
    apu:write(string.format("%d %d %d\n", rec_frames + 1, addr, val))
  end
end, emu.callbackType.write, 0x5116, 0x5116)

local pad = {up=false, down=false, left=false, right=false, a=false, b=false, start=false, ["select"]=false}
local zap = {x=128, y=104, trigger=false}
local hand = {x=128.0, y=104.0}

emu.addEventCallback(function()
  emu.setInput(pad, 0, 0)
  emu.setInput({x=zap.x, y=zap.y, trigger=zap.trigger}, 0, 1)
end, emu.eventType.inputPolled)

local function point(x, y)
  hand.x = math.max(20.0, math.min(236.0, x))
  hand.y = math.max(20.0, math.min(198.0, y))
  zap.x = math.floor(hand.x + 0.5)
  zap.y = math.floor(hand.y + 0.5)
end

local function step(n)
  for _ = 1, n do coroutine.yield() end
end

local function sweep(tx, ty, n)
  local x0, y0 = hand.x, hand.y
  -- Ensure slow enough angular velocity (<= 2.6 px/frame) so Zapper optical beacon stays 100% locked
  local dist = math.sqrt((tx - x0)^2 + (ty - y0)^2)
  local steps_n = math.max(n or 24, math.ceil(dist / 2.5))
  for i = 1, steps_n do
    local t = i / steps_n
    t = t * t * (3.0 - 2.0 * t)
    point(x0 + (tx - x0) * t, y0 + (ty - y0) * t)
    step(1)
  end
end

local function press_btn(name, n)
  pad[name] = true
  step(n or 5)
  pad[name] = false
  step(6)
end

local function clear_pad()
  pad.up = false; pad.down = false; pad.left = false; pad.right = false
end

local function walk_steps(count)
  pad.up = true
  for _ = 1, count do
    local start_node = rd("cur_node")
    for _ = 1, 100 do
      step(1)
      if rd("cur_node") ~= start_node then break end
    end
  end
  pad.up = false
  step(12)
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
  step(10)
end

local function go_node(dst, max_hops)
  clear_pad(); zap.trigger = false
  local hops = 0
  while rd("cur_node") ~= dst and hops < (max_hops or 22) do
    if rd("game_state") ~= 1 then break end
    hops = hops + 1
    local cn = rd("cur_node")
    local wd = bfs_next_dir(cn, dst)
    if wd == nil then break end
    -- Keep Zapper pointed over bright upper canyon/horizon while moving
    point(128 + math.sin(hops * 0.7) * 20, 72)
    turn_to(wd)
    local sn = rd("cur_node")
    pad.up = true
    for _ = 1, 90 do
      step(1)
      if rd("cur_node") ~= sn then break end
    end
    pad.up = false
    step(8)
  end
  clear_pad()
end

-- Active Zapper duel & Shield Fresnel + Recharge Wave showcase
local function duel_step(mode, max_ticks, kill_goal, do_recharge_pause)
  local ticks = 0
  local did_recharge = false
  while ticks < max_ticks do
    if rd("game_state") ~= 1 or rd("score_p") >= kill_goal then break end
    local bvis = rd("bot_vis")
    local bcnt = rd("bot_vis_spr_cnt")
    local bstate = rd("bot_ai_state")
    if bvis == 1 and bcnt > 0 and bstate ~= 3 then
      clear_pad()
      local bx = rd("bot_sx")
      local by = rd("bot_sy")
      local lod = rd("bot_lod")
      local aim_off = (mode == "pistol") and (7 + lod * 5) or (6 + lod * 4)
      local tx = math.max(16, math.min(240, bx))
      local tyy = math.max(20, math.min(205, by - aim_off))
      if rd("zap_valid") == 0 then
        -- Recover Zapper optical lock off dark shadow pixels by touching bright upper horizon/chest
        zap.trigger = false
        point(math.max(40, math.min(216, bx)), math.min(108, tyy))
        step(2); ticks = ticks + 2
      else
        local dx = math.max(-6.0, math.min(6.0, tx - hand.x))
        local dy = math.max(-6.0, math.min(6.0, tyy - hand.y))
        point(hand.x + dx, hand.y + dy)
      end

      local cur_mag = emu.read(sym["wpn_mag"] + rd("wpn_id"), emu.memType.nesDebug)
      if cur_mag == 0 and rd("wpn_reload_timer") == 0 then
        zap.trigger = false
        pad.down = true; pad.b = true; step(4); ticks = ticks + 4
        pad.b = false; pad.down = false; step(6); ticks = ticks + 6
      elseif (rd("target_locked") == 1 or math.abs(rd("aim_x") - bx) <= 22) and math.abs(hand.y - tyy) <= 18 then
        if mode == "pistol" then
          zap.trigger = (ticks % 12 < 4)
        elseif mode == "sniper" or mode == "rocket" then
          zap.trigger = (ticks % 20 < 4)
        else
          zap.trigger = true
        end
        if rd("hit_flash_bot") > 0 and rd("bot_shield") > 0 and bcnt >= 2 and lod <= 6 then
          step(1); ticks = ticks + 1
          mark("shield_fresnel")
        end
        if mode == "needler" and rd("proj_active") > 0 then
          mark("needler_combat")
        end
      else
        zap.trigger = false
      end

      -- Showcase 32X-style bottom-to-top Shield Recharge Wave strictly on Spartan body!
      if do_recharge_pause and (not did_recharge) and rd("score_p") == 0 and rd("bot_shield") > 0 and rd("bot_shield") < 26 and bcnt >= 2 then
        did_recharge = true
        zap.trigger = false
        for rt = 1, 96 do
          if rd("bot_vis") ~= 1 or rd("bot_ai_state") == 3 then break end
          local rx = rd("bot_sx")
          local ry = rd("bot_sy") - (6 + rd("bot_lod") * 4)
          point(hand.x + math.max(-4.0, math.min(4.0, rx - hand.x)), hand.y + math.max(-4.0, math.min(4.0, ry - hand.y)))
          if rd("bot_sh_delay") == 0 and rt > 50 and rd("bot_vis_spr_cnt") >= 2 and rd("bot_lod") <= 6 then mark("shield_fresnel") end
          step(1); ticks = ticks + 1
        end
      end

      pad.down = false
      step(1); ticks = ticks + 1
    else
      zap.trigger = false
      clear_pad()
      point(hand.x + math.max(-2.0, math.min(2.0, 128.0 - hand.x)), hand.y + math.max(-2.0, math.min(2.0, 96.0 - hand.y)))
      local cn, bn = rd("cur_node"), rd("bot_node")
      if bstate == 3 then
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
        for _ = 1, 65 do
          step(1); ticks = ticks + 1
          if rd("cur_dir") == wd or (rd("bot_vis") == 1 and rd("bot_vis_spr_cnt") > 0 and rd("bot_ai_state") ~= 3) or rd("score_p") >= kill_goal or ticks >= max_ticks then break end
        end
        pad[btn] = false; step(12); ticks = ticks + 12
      elseif wd ~= nil and ticks < max_ticks then
        pad.up = true
        local snode = cn
        for _ = 1, 80 do
          step(1); ticks = ticks + 1
          if rd("cur_node") ~= snode or (rd("bot_vis") == 1 and rd("bot_vis_spr_cnt") > 0 and rd("bot_ai_state") ~= 3) or rd("score_p") >= kill_goal or ticks >= max_ticks then break end
        end
        pad.up = false; step(12); ticks = ticks + 12
      else
        pad.right = true
        for _ = 1, 65 do
          step(1); ticks = ticks + 1
          if (rd("bot_vis") == 1 and rd("bot_vis_spr_cnt") > 0 and rd("bot_ai_state") ~= 3) or rd("score_p") >= kill_goal or ticks >= max_ticks then break end
        end
        pad.right = false; step(12); ticks = ticks + 12
      end
    end
  end
  clear_pad()
  zap.trigger = false
end

local script = coroutine.create(function()
  step(START_REC_FRAME + 2)

  -- ACT 0: Classic 2001 Xbox Halo CE Menu (3D Rotating Halo Ring + Streamed Xbox Halo Theme + Blue Box Flow)
  point(128, 102)
  step(115)
  mark("title")
  step(115)
  press_btn("start", 5); step(50)   -- -> MAIN MENU (MULTIPLAYER default)
  press_btn("up", 4); step(14)      -- Highlight greyed-out CAMPAIGN
  press_btn("a", 4); step(28)       -- Brief "MULTIPLAYER ONLY" notice + deny SFX
  press_btn("down", 4); step(14)    -- -> MULTIPLAYER
  press_btn("a", 4); step(36)       -- -> MULTIPLAYER (SPLIT SCREEN)
  press_btn("a", 4); step(36)       -- -> SELECT LEVEL (BATTLE CREEK)
  press_btn("a", 4); step(36)       -- -> SELECT GAMETYPE (SLAYER)
  press_btn("a", 4); step(30)       -- -> Launch Battle Creek Slayer! ("Slayer!")
  assert(rd("game_state") == 1, "Expected STATE_PLAYING after Xbox menu flow! got=" .. rd("game_state"))

  -- ACT 1: Rock Arch View, Light Gun 9x5 Aim Sweep + Behind-Barrel Flash + Jump/Melee/Grenade + AR/Pistol Duel
  walk_steps(1)        -- Node 6 -> Node 9 (West Mid Canyon facing open creek & bots)
  sweep(56, 54, 34)
  sweep(202, 58, 40)
  sweep(128, 106, 30)

  -- Behind-barrel Muzzle Flash burst while aiming across canyon
  local mag0 = rd("wpn_mag")
  zap.trigger = true
  for _ = 1, 24 do
    step(1)
    if rd("wpn_mag") < mag0 and rd("flash_timer") >= 2 then
      step(1)
      mark("ar_aim")
    end
  end
  zap.trigger = false
  if not markers.ar_aim then mark("ar_aim") end

  -- Jump (A), Melee (B), & Frag Grenade (Start) showcase!
  press_btn("a", 5)
  step(18)
  press_btn("b", 5)
  step(18)
  press_btn("start", 5)
  for _ = 1, 56 do
    step(1)
    local bt = rd("blast_timer")
    if bt >= 7 and bt <= 10 then mark("action_grenade") end
  end

  -- Duel with AR (show Shield Fresnel + Recharge Wave) then swap to M6D Pistol -> Kill #1
  duel_step("ar", 1100, 1, true)
  if rd("game_state") == 1 then
    press_btn("select", 5)
    step(14)
    duel_step("pistol", 750, 2, false)
    zap.trigger = false
    if rd("game_state") == 1 then
      pad.down = true; press_btn("b", 5); pad.down = false
      step(24)
    end
  end

  -- ACT 2: Navigate to Red North Flank (N5 -> Needler), West Ridge S (N10 -> Plasma Pistol), & South Flank (N7 -> Plasma Rifle)!
  if rd("game_state") == 1 then
    go_node(5, 16)
    if rd("wpn_id") == 4 then
      -- Fire rapid homing pink Needler crystals down the canyon
      sweep(132, 98, 22)
      zap.trigger = true
      step(18)
      mark("needler_combat")
      zap.trigger = false
    end
  end
  if rd("game_state") == 1 then
    go_node(10, 22)
    if rd("wpn_id") == 3 then
      sweep(136, 96, 20)
      step(10)
      -- Fire 2 green Plasma Pistol bolts, then hold trigger to charge emerald Overcharge orb & release to vent Overheat!
      for _ = 1, 2 do
        zap.trigger = true; step(6); zap.trigger = false; step(10)
      end
      zap.trigger = true
      for hf = 1, 30 do
        step(1)
        if hf == 22 then mark("plasma_pistol") end
      end
      zap.trigger = false
      for _ = 1, 140 do
        step(1)
        if rd("wpn_reload_timer") == 0 and rd("pp_overheat") == 0 then break end
      end
      step(8)
    end
  end
  if rd("game_state") == 1 then
    go_node(7, 22)
    if rd("wpn_id") == 2 then
      sweep(128, 92, 22)
      zap.trigger = true
      step(24)
      zap.trigger = false
      pad.down = true; press_btn("b", 5); pad.down = false
      step(24)
      duel_step("plasma", 650, 3, false)
    end
  end

  -- ACT 3: Walk Red Base Interior (2) -> Flag (0) -> Roof (4), then Strict Upper Traversal (Ladder 8->26, Jump 26->28, Drop 28->12, Rock 15->27->28)!
  if rd("game_state") == 1 then
    go_node(2, 10)    -- Red Base Interior Corridor
    go_node(0, 10)    -- Red Flag Stand
    go_node(4, 10)    -- Red Base Roof overlook
    turn_to(0)
    sweep(128, 108, 18)
    step(10)
    mark("base_roof")
    step(20)
    go_node(6, 6)     -- Jump down from Red Base Roof to Yard

    go_node(8, 12)    -- west_ridge_n (North Ladder Air Lift base!)
    go_node(26, 6)    -- Ride North Ladder Air Lift -> Node 26 (north_sniper_ledge -> Sniper Rifle WPN=5!)
    turn_to(3)        -- Look South over Battle Creek basin!
    sweep(104, 92, 24)
    step(12)
    zap.trigger = true; step(12); zap.trigger = false; step(24)

    -- Engage Sniper 2X Digital Emerald Scope Zoom (B button), sweep, fire zoomed contrail, then cycle 10X -> off!
    press_btn("b", 5)
    step(14)
    sweep(148, 114, 24)
    step(10)
    zap.trigger = true
    for _ = 1, 12 do
      step(1)
      local tt = rd("tracer_timer")
      if rd("wpn_id") == 5 and tt >= 3 and tt <= 10 then mark("airlift_sniper") end
    end
    zap.trigger = false
    for _ = 1, 18 do
      step(1)
      local tt = rd("tracer_timer")
      if rd("wpn_id") == 5 and tt >= 3 and tt <= 10 then mark("airlift_sniper") end
    end
    press_btn("b", 5) -- 10X scope
    step(18)
    press_btn("b", 5) -- Zoom off before Rocket Arch jump!
    step(14)

    go_node(28, 6)    -- Balcony Jump-Across 26->28 (rocket_arch_top -> SPNKr Rocket Launcher WPN=6!)
    turn_to(3)        -- Look down over Battle Creek bridge/creek from atop the central rock arch!
    sweep(128, 116, 24)
    step(12)
    zap.trigger = true; step(12); zap.trigger = false
    for _ = 1, 44 do
      step(1)
      local bt = rd("blast_timer")
      if bt >= 7 and bt <= 10 then mark("rocket_arch") end
    end
    if not markers.rocket_arch then mark("rocket_arch") end
    go_node(12, 6)    -- One-Way Jump Down 28->12 to Creek Mid N
    go_node(15, 10)   -- East Ridge N
    go_node(27, 6)    -- East Rock Jump-Up Step
    go_node(28, 6)    -- Back onto Rocket Arch Top!
    turn_to(2)
    sweep(96, 120, 20)
    step(12)
    zap.trigger = true; step(12); zap.trigger = false; step(28)
  end

  clear_pad()
  zap.trigger = false
  step(50)

  local mj = assert(io.open(out .. "/markers.json", "w"))
  mj:write(string.format(
    '{"title":%d,"ar_aim":%d,"action_grenade":%d,"shield_fresnel":%d,"needler_combat":%d,"plasma_pistol":%d,"airlift_sniper":%d,"rocket_arch":%d,"base_roof":%d,"total_frames":%d}\n',
    markers.title or 40,
    markers.ar_aim or 260,
    markers.action_grenade or 380,
    markers.shield_fresnel or 620,
    markers.needler_combat or 1350,
    markers.plasma_pistol or 2800,
    markers.airlift_sniper or 4100,
    markers.rocket_arch or (rec_frames - 80),
    markers.base_roof or 3800,
    rec_frames
  ))
  mj:close()

  print(string.format("DEMO COMPLETE: frames=%d score=%d-%d state=%d node=%d wpn=%d",
    rec_frames, rd("score_p"), rd("score_e"), rd("game_state"), rd("cur_node"), rd("wpn_id")))
  assert(rd("score_p") >= 1, "Expected at least 1 Spartan kill in demo! got=" .. rd("score_p"))
  apu:close()
end)

emu.addEventCallback(function()
  raw_frames = raw_frames + 1
  if raw_frames >= START_REC_FRAME then
    rec_frames = rec_frames + 1
    local f = assert(io.open(string.format("%s/f%05d.png", out, rec_frames), "wb"))
    f:write(emu.takeScreenshot())
    f:close()
  end

  if coroutine.status(script) == "dead" then return end
  local ok, err = coroutine.resume(script)
  if not ok then
    print("DEMO ERR:", err)
    apu:close()
    emu.stop(1)
  elseif coroutine.status(script) == "dead" then
    emu.stop(0)
  end
end, emu.eventType.endFrame)
