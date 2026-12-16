-- Automated Mesen verification suite for Battle Creek NES MMC5 cartridge
local out = os.getenv("H_OUT")
local sym = {}
for k, v in string.gmatch(os.getenv("H_SYMS"), "([%w_]+)=(%d+)") do
  sym[k] = tonumber(v)
end
local function rd(name) return emu.read(sym[name], emu.memType.nesDebug) end

local pad = {up=false, down=false, left=false, right=false, a=false, b=false, start=false, ["select"]=false}
local zap = {x=128, y=112, trigger=false}

emu.addEventCallback(function()
  emu.setInput(pad, 0, 0)
  emu.setInput(zap, 0, 1)
end, emu.eventType.inputPolled)

local apu_writes = 0
local dmc_writes = 0
local bank5116_writes = 0
emu.addMemoryCallback(function(addr, val)
  apu_writes = apu_writes + 1
  if addr >= 0x4010 and addr <= 0x4015 then dmc_writes = dmc_writes + 1 end
end, emu.callbackType.write, 0x4000, 0x4015)

emu.addMemoryCallback(function(addr, val)
  bank5116_writes = bank5116_writes + 1
end, emu.callbackType.write, 0x5116, 0x5116)

local nt_flips = 0
local last_nt = nil
local max_spr_scanline = 0
local boot_frames = 0
local seen_angles = {}
local sample_angles = true

local function check_oam_scanlines()
  boot_frames = boot_frames + 1
  if boot_frames <= 10 then return end  -- Ignore initial reset 2-vblank RAM zeroing while PPUMASK=0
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
            if c > 8 then print(string.format("OAM_OVER sy=%d c=%d aim=(%d,%d) bx=%d by=%d lod=%d fl=%d", sy, c, rd("aim_x"), rd("aim_y"), rd("bot_sx"), rd("bot_sy"), rd("bot_lod"), rd("hit_flash_bot"))) end
          end
        end
      end
    end
  end
end

local function step(n)
  for _ = 1, n do coroutine.yield() end
end

local function save_png(fname)
  if (rd("frame_lo") % 2) == 1 then step(1) end
  local f = assert(io.open(out .. "/" .. fname, "wb"))
  f:write(emu.takeScreenshot())
  f:close()
end

local script = coroutine.create(function()
  -- 1. Boot & Classic 3D Halo Ring Menu verification (animated Ring + Halo Theme)
  step(44)
  assert(rd("game_state") == 0, "Expected initial STATE_TITLE")
  assert(rd("bg_chr_quad") == 3, "Expected Quadrant 3 ($5130=3) for 3D Halo Ring Menu")
  assert(rd("menu_screen") == 0, "Expected MENU_PRESS_START")
  assert(rd("zap_present") == 1, "Expected Port 2 NesZapper detected")
  assert(nt_flips >= 3, "Expected 3D Halo Ring animating on loop! nt_flips=" .. nt_flips)
  assert(apu_writes > 30 and dmc_writes > 0, "Expected Title Halo Theme Music + DMC playback")
  save_png("mesen_menu_title.png")
  save_png("mesen_title_check.png")
  print(string.format("BOOT OK: game_state=%d quad=%d nt_flips=%d apu=%d dmc=%d", rd("game_state"), rd("bg_chr_quad"), nt_flips, apu_writes, dmc_writes))

  -- 2. Navigate Classic Xbox Halo Main Menu (Verify greyed CAMPAIGN stays blocked -> MULTIPLAYER -> SPLIT SCREEN -> BATTLE CREEK -> SLAYER)
  local function tap(btn)
    pad[btn] = true; step(4); pad[btn] = false; step(22)
  end
  tap("start")
  assert(rd("menu_screen") == 1 and rd("menu_cursor") == 1, "Expected MENU_MAIN with cursor on MULTIPLAYER")
  save_png("mesen_menu_main.png")

  tap("up")    -- CAMPAIGN (greyed out!)
  tap("a")
  assert(rd("menu_screen") == 1, "Greyed CAMPAIGN must NOT enter gameplay!")

  -- 2a. Verify SETTINGS Submenu -> AUTO BURST Toggle -> Battle Creek 4-Point Zapper Calibration + Range + WRAM Log!
  tap("down")  -- MULTIPLAYER (cursor=1)
  tap("down")  -- SETTINGS (cursor=2)
  tap("a")
  assert(rd("menu_screen") == 5 and rd("menu_cursor") == 0, "Expected MENU_SETTINGS")
  step(12)
  save_png("mesen_menu_settings.png")

  tap("down")  -- AUTO BURST
  assert(rd("zap_burst_en") == 1, "Expected initial zap_burst_en == 1")
  tap("a")
  assert(rd("zap_burst_en") == 0, "Expected AUTO BURST toggle OFF")
  tap("a")
  assert(rd("zap_burst_en") == 1, "Expected AUTO BURST toggle ON")

  tap("down")  -- OPTICAL HIT (ON -> OFF -> AUTO -> ON)
  assert(rd("zap_opt_mode") == 1, "Expected initial zap_opt_mode == 1 (ON)")
  assert(rd("zap_aim_aid") == 0 and rd("zap_window") == 12, "Expected initial zap_aim_aid == 0 (FAST) & zap_window == 12")
  tap("a")
  assert(rd("zap_opt_mode") == 2, "Expected OPTICAL HIT -> OFF (2)")
  tap("a")
  assert(rd("zap_opt_mode") == 0, "Expected OPTICAL HIT -> AUTO (0)")
  tap("a")
  assert(rd("zap_opt_mode") == 1, "Expected OPTICAL HIT -> ON (1)")

  tap("down")  -- AIM AID: FAST(0) -> BEACON(1) -> AUTO-BN(2) -> CLASSIC(3) -> FAST(0)
  for m = 1, 3 do
    tap("a")
    local exp_w = (m == 3) and 18 or 12
    assert(rd("zap_aim_aid") == m and rd("zap_window") == exp_w,
      string.format("Expected AIM AID -> %d & zap_window == %d! got aid=%d w=%d", m, exp_w, rd("zap_aim_aid"), rd("zap_window")))
  end
  tap("a")
  assert(rd("zap_aim_aid") == 0 and rd("zap_window") == 12, "Expected AIM AID -> FAST (0) & zap_window == 12")

  tap("up")    -- OPTICAL HIT
  tap("up")    -- AUTO BURST
  tap("up")    -- back to ZAPPER CALIBRATE
  tap("a")
  step(18)
  assert(rd("game_state") == 3 and rd("cur_node") == 9 and rd("cal_phase") == 0, "Expected STATE_CALIB Pass 1 on Battle Creek Node 9")
  save_png("mesen_calib_4pt.png")

  -- Simulate CRT with (-10, +4) raw bias across all 4 uniform-bright calibration points
  for pt = 0, 3 do
    local tx, ty = rd("cal_tx"), rd("cal_ty")
    zap.x = tx - 10
    zap.y = ty + 4
    step(2)
    for _ = 1, 28 do
      step(1)
      if rd("zap_valid") == 1 and rd("zap_lost") <= 1 then break end
    end
    step(18) -- settle a full 6-frame stagger cycle
    assert(rd("zap_valid") == 1, "Expected bright optical target to yield zap_valid == 1 at cal_pt=" .. pt)
    print(string.format("CAL PT%d target=(%d,%d) zap_in=(%d,%d) raw=(%d,%d) aim=(%d,%d)",
      pt, tx, ty, zap.x, zap.y, rd("zap_raw_x"), rd("zap_raw_y"), rd("aim_x"), rd("aim_y")))
    zap.trigger = true; step(4); zap.trigger = false; step(4)
  end
  assert(rd("cal_phase") == 1, "Expected Pass 1 -> Pass 2 transition after 4th point! got=" .. rd("cal_phase"))
  local cx_raw = rd("zap_cal_x")
  local cy_raw = rd("zap_cal_y")
  local cx_s = (cx_raw >= 128) and (cx_raw - 256) or cx_raw
  local cy_s = (cy_raw >= 128) and (cy_raw - 256) or cy_raw
  assert(cx_s >= 4 and cx_s <= 16, "Expected computed zap_cal_x in [+4..+16], got=" .. cx_s)
  assert(cy_s >= -8 and cy_s <= 0, "Expected computed zap_cal_y in [-8..0], got=" .. cy_s)
  assert(rd("zap_hw_mode") == 0, "Expected linear Mesen input to detect zap_hw_mode == 0")
  assert(rd("cal_crt_thresh") <= 3, "Expected Pass 1 3-swatch CRT threshold probe <= 3! got=" .. rd("cal_crt_thresh"))
  local magic = string.char(
    emu.read(0x7200, emu.memType.nesDebug),
    emu.read(0x7201, emu.memType.nesDebug),
    emu.read(0x7202, emu.memType.nesDebug),
    emu.read(0x7203, emu.memType.nesDebug)
  )
  assert(magic == "BCAL", "Expected BCAL magic in Battery WRAM! got=" .. magic)
  assert(emu.read(0x7211, emu.memType.nesDebug) >= 4, "Expected >= 4 calibration log records")

  zap.x = 128; zap.y = 124
  step(22)     -- Wait for Pass 2 AR + Red Spartan stream/render + centered reticle
  assert(rd("bot_vis") == 1, "Expected visible Red Spartan calibration target in Pass 2")
  save_png("mesen_calib_range.png")

  -- Test D-Pad calibration fine-tune (+1 X)
  local cx_before = rd("zap_cal_x")
  tap("right")
  assert(rd("zap_cal_x") == ((cx_before + 1) % 256), "Expected D-Pad Right to fine-tune zap_cal_x +1")

  -- Test OEM brief-click AR 3-round burst (1 brief click = 3 AR rounds!) & Single-Shot Pistol (1 shot!)
  local mag_sym = assert(sym["wpn_mag"], "Missing wpn_mag")
  local ar_before = emu.read(mag_sym + 0, emu.memType.nesDebug)
  zap.x = 128; zap.y = 124
  step(6)
  zap.trigger = true; step(3); zap.trigger = false; step(28)
  local ar_after = emu.read(mag_sym + 0, emu.memType.nesDebug)
  assert(ar_before - ar_after == 3, string.format("Expected OEM full-click AR burst == 3 shots! delta=%d", ar_before - ar_after))

  pad["select"] = true; step(3); pad["select"] = false; step(20)
  assert(rd("wpn_id") == 1, "Expected Select -> M6D Pistol in Calibration Range")
  local p_before = emu.read(mag_sym + 1, emu.memType.nesDebug)
  zap.trigger = true; step(4); zap.trigger = false; step(18)
  local p_after = emu.read(mag_sym + 1, emu.memType.nesDebug)
  assert(p_before - p_after == 1, string.format("Expected M6D Pistol single shot == 1! delta=%d", p_before - p_after))

  -- Test 2-frame Duck-Hunt Optical White-Box Target Interrogation (HIT & MISS) via OPTICAL HIT: ON
  tap("start") -- Exit Calibration back to MENU_SETTINGS
  assert(rd("game_state") == 0 and rd("menu_screen") == 5, "Expected Start to return from Calibration to MENU_SETTINGS")
  tap("down")  -- AUTO BURST
  tap("down")  -- OPTICAL HIT (already ON=1)
  assert(rd("zap_opt_mode") == 1, "Expected OPTICAL HIT == ON (1)")
  tap("up")
  tap("up")    -- ZAPPER CALIBRATE
  tap("a")
  step(18)
  assert(rd("game_state") == 3 and rd("cal_phase") == 0, "Expected STATE_CALIB Pass 1")
  tap("a")     -- Skip Pass 1 straight to Pass 2 Test Range with saved calibration
  step(24)
  assert(rd("cal_phase") == 1 and rd("bot_vis") == 1, "Expected Pass 2 Range after A skip")

  -- Optical HIT on Red Spartan white box
  zap.x = rd("bot_sx")
  zap.y = rd("bot_sy") - 20
  step(8)
  local hits_pre_opt = rd("cal_hits_sess")
  local saved_wb = false
  zap.trigger = true
  for oi = 1, 20 do
    local fs_pre = rd("opt_flash_state")
    step(1)
    local fs_post = rd("opt_flash_state")
    if fs_pre == 2 and fs_post == 0 and not saved_wb then
      step(1)
      local wbf = assert(io.open(out .. "/mesen_opt_whitebox_check.png", "wb"))
      wbf:write(emu.takeScreenshot())
      wbf:close()
      saved_wb = true
    end
    if oi == 4 then zap.trigger = false end
  end
  assert(saved_wb, "Expected to observe State 2 optical white-box frame!")
  assert(rd("opt_flash_state") == 0, "Expected optical flash state restored cleanly to 0")
  assert(rd("opt_hit_bot") == 0, "Expected Optical White-Box HIT on bot 0! got=" .. rd("opt_hit_bot"))
  assert(rd("opt_last_res") == 2, "Expected opt_last_res == 2 (OPT HIT)! got=" .. rd("opt_last_res"))
  assert(rd("cal_hits_sess") > hits_pre_opt, "Expected optical hit counter to increment!")

  -- Optical MISS far away from Red Spartan white box
  step(8)
  zap.x = 24
  zap.y = 32
  step(8)
  local hits_mid_opt = rd("cal_hits_sess")
  zap.trigger = true; step(4); zap.trigger = false; step(16)
  assert(rd("opt_flash_state") == 0, "Expected optical flash state restored cleanly to 0 after miss")
  assert(rd("opt_hit_bot") == 255, "Expected Optical White-Box MISS (255)! got=" .. rd("opt_hit_bot"))
  assert(rd("opt_last_res") == 1, "Expected opt_last_res == 1 (OPT MISS)! got=" .. rd("opt_last_res"))
  assert(rd("cal_hits_sess") == hits_mid_opt, "Expected off-target optical miss NOT to increment hits!")
  print("OPTICAL WHITE-BOX HIT/MISS OK! hit_bot=0 miss_bot=255")

  -- Dump 8 KB Battery WRAM ($6000-$7FFF) BEFORE Reset Calibration so parse_zapper_log.py can verify it!
  local wram_bytes = {}
  for wi = 0, 8191 do
    wram_bytes[wi + 1] = string.char(emu.read(0x6000 + wi, emu.memType.nesDebug))
  end
  local wf = assert(io.open(out .. "/test_wram.bin", "wb"))
  wf:write(table.concat(wram_bytes))
  wf:close()

  tap("start") -- Exit Calibration back to MENU_SETTINGS
  assert(rd("game_state") == 0 and rd("menu_screen") == 5, "Expected Start to return from Calibration to MENU_SETTINGS")
  tap("down")  -- AUTO BURST
  tap("down")  -- OPTICAL HIT -> test OFF (2)
  tap("a")
  assert(rd("zap_opt_mode") == 2, "Expected OPTICAL HIT toggled to OFF (2)")
  tap("down")  -- AIM AID -> toggle to BEACON (1), then RESET CALIBRATE restores FAST (0)
  tap("a")
  assert(rd("zap_aim_aid") == 1, "Expected AIM AID toggled to BEACON (1)")
  tap("down")  -- RESET CALIBRATE (cursor 4)
  tap("a")
  assert(rd("zap_cal_x") == 0 and rd("zap_cal_y") == 0 and rd("zap_burst_en") == 1 and rd("zap_opt_mode") == 1 and rd("zap_aim_aid") == 0 and rd("zap_window") == 12,
    "Expected RESET CALIBRATE to reset cal_x/y and restore OPTICAL HIT=ON & AIM AID=FAST")
  tap("b")     -- Back to MENU_MAIN (cursor on SETTINGS=2)
  assert(rd("menu_screen") == 1 and rd("menu_cursor") == 2, "Expected B from Settings -> MENU_MAIN cursor=2")
  tap("up")    -- back to MULTIPLAYER (cursor=1)
  print(string.format("CALIBRATION + WRAM LOG + OEM TRIGGER OK! computed_cal=(%+d,%+d) ar_burst=3 pistol=1", cx_s, cy_s))

  tap("a")
  assert(rd("menu_screen") == 2 and rd("menu_cursor") == 0, "Expected MENU_MP_TYPE at 1P VS 3 BOTS")
  save_png("mesen_menu_mp.png")

  tap("down")  -- SPLIT SCREEN (greyed out!)
  tap("a")
  assert(rd("menu_screen") == 2, "Greyed SPLIT SCREEN must NOT enter Map Select!")
  tap("up")    -- back to 1P VS 3 BOTS
  tap("a")
  assert(rd("menu_screen") == 3, "Expected MENU_MAP_SELECT")
  save_png("mesen_menu_map.png")

  tap("a")     -- BATTLE CREEK
  assert(rd("menu_screen") == 4, "Expected MENU_GAMETYPE")
  -- Verify Slayer (0), Capture the Flag (1), and Oddball (2) are all enabled in Xbox Gametype menu!
  local ien_sym = assert(sym["item_en_tbl"], "Missing item_en_tbl")
  assert(emu.read(ien_sym + 14, emu.memType.nesDebug) == 1, "SLAYER must be enabled")
  assert(emu.read(ien_sym + 15, emu.memType.nesDebug) == 1, "CAPTURE THE FLAG must be enabled")
  assert(emu.read(ien_sym + 16, emu.memType.nesDebug) == 1, "ODDBALL must be enabled")
  tap("a")     -- SLAYER
  step(12)
  assert(rd("game_state") == 1 and rd("game_mode") == 0 and rd("bg_chr_quad") == 0, "Expected STATE_PLAYING Slayer & Quadrant 0")
  assert(rd("cur_node") == 6, "Expected start at node 6")
  local bots_sym = assert(sym["bots_node"], "Missing bots_node symbol")
  local bn0 = emu.read(bots_sym + 0, emu.memType.nesDebug)
  local bn1 = emu.read(bots_sym + 1, emu.memType.nesDebug)
  local bn2 = emu.read(bots_sym + 2, emu.memType.nesDebug)
  assert(bn0 == 16 and bn1 == 22 and bn2 == 26, string.format("Expected 3 bots at (16,22,26), got (%d,%d,%d)", bn0, bn1, bn2))
  local dtop_sym = assert(sym["frame_depth_top"], "Missing frame_depth_top symbol")
  local dbot_sym = assert(sym["frame_depth_bot"], "Missing frame_depth_bot symbol")
  local dsum = 0
  for di = 0, 15 do
    dsum = dsum + emu.read(dtop_sym + di, emu.memType.nesDebug) + emu.read(dbot_sym + di, emu.memType.nesDebug)
  end
  assert(dsum >= 64, "Expected populated 32-byte 2D depth grid! dsum=" .. dsum)
  print(string.format("XBOX HALO MENU + 3-BOT + 32B DEPTH OK! bots=(%d,%d,%d) dsum=%d", bn0, bn1, bn2, dsum))

  -- 3. Port 1 D-pad Navigation (Walk forward + Turn Right + Turn Left)
  local flips_before = nt_flips
  pad.up = true
  for i = 1, 100 do
    step(1)
    if rd("cur_node") ~= 6 then break end
  end
  pad.up = false
  step(14)
  local node_after_walk = rd("cur_node")
  assert(node_after_walk ~= 6, "Expected D-pad Up to walk to next Battle Creek node! got=" .. node_after_walk)
  local walk_flips = nt_flips - flips_before
  print(string.format("NAV WALK OK: node 6 -> %d, nt_flips=%d", node_after_walk, walk_flips))
  assert(walk_flips >= 4, "Expected multiple nametable flips during walk! got=" .. walk_flips)

  pad.right = true
  for i = 1, 80 do
    step(1)
    if rd("cur_dir") == 3 then break end
  end
  pad.right = false
  step(14)
  assert(rd("cur_dir") == 3, "Expected D-pad Right 90 deg turn Right to dir=3! got=" .. rd("cur_dir"))

  pad.left = true
  for i = 1, 80 do
    step(1)
    if rd("cur_dir") == 0 then break end
  end
  pad.left = false
  step(14)
  assert(rd("cur_dir") == 0, "Expected D-pad Left turn Left back to dir=0! got=" .. rd("cur_dir"))

  -- 4. Port 2 Zapper 9x5 Perspective Aiming & Weapon Bank Switching
  local aim_tests = {
    {x=84,  y=36,  gx=2, gy=0},
    {x=216, y=38,  gx=8, gy=0},
    {x=53,  y=184, gx=1, gy=4},
    {x=148, y=136, gx=5, gy=3},
  }
  local seen_banks = {}
  local cur_zx, cur_zy = 128, 112
  for i, t in ipairs(aim_tests) do
    -- Smooth Zapper sweep synced to active non-streaming Zapper scan frames so reticle stays locked over dark rock
    local steps_n = 72
    for k = 1, steps_n do
      for _ = 1, 12 do if rd("stream_state") == 0 then break end; step(1) end
      zap.x = math.floor(cur_zx + (t.x - cur_zx) * k / steps_n + 0.5)
      zap.y = math.floor(cur_zy + (t.y - cur_zy) * k / steps_n + 0.5)
      step(1)
    end
    cur_zx, cur_zy = t.x, t.y
    step(28)
    local zv = rd("zap_valid")
    local gx, gy = rd("wpn_gx"), rd("wpn_gy")
    local b1 = rd("spr_bank1")
    seen_banks[b1] = true
    print(string.format("AIM%d target=(%d,%d) zap=(%d,%d) raw=(%d,%d) k=(%d,%d,%d,%d) valid=%d grid=(%d,%d) bank1=%d",
      i, t.x, t.y, rd("zap_x"), rd("zap_y"), rd("zap_raw_x"), rd("zap_raw_y"),
      rd("zap_k_band"), rd("zap_k_phase"), rd("zap_k_rem"), rd("zap_k_idx"), zv, gx, gy, b1))
    assert(zv == 1, "Expected zap_valid == 1")
    assert(math.abs(gx - t.gx) <= 1 and math.abs(gy - t.gy) <= 1, "Expected 9x5 aim grid tracking")
  end
  local uniq_b = 0
  for _ in pairs(seen_banks) do uniq_b = uniq_b + 1 end
  assert(uniq_b >= 3, "Expected >= 3 distinct $5123 weapon angle banks across 9x5 sweep")

  -- 5. Cycle through all 7 Battle Creek weapons via Select + test Dynamic Palettes + Behind-Weapon Muzzle Flash Z-sort & Action animations!
  -- Point Zapper cleanly into open sky so Section 5 tests all 7 weapons & Option 1 optical flash without killing bots before Section 6!
  zap.x = 32; zap.y = 28
  step(8)
  local wpn_banks = {}
  local wpn_pals = {}
  local saw_flash_zsort = false
  for w = 1, 7 do
    pad["select"] = true
    step(3)
    pad["select"] = false
    step(16)
    local wid = rd("wpn_id")
    wpn_banks[wid] = rd("spr_bank1")
    local p1_c1 = emu.read(sym["spr_pal_a"] + 5, emu.memType.nesDebug)
    local p3_c2 = emu.read(sym["spr_pal_a"] + 14, emu.memType.nesDebug)
    wpn_pals[p1_c1 .. ":" .. p3_c2] = true
    -- Test Sniper 2X -> 10X -> off zoom when cycled onto WPN_SNIPER (wid == 5)
    if wid == 5 then
      pad.b = true; step(4); pad.b = false; step(8)
      assert(rd("sniper_zoom") == 1, "Expected Sniper 2X zoom (1) on B press! got=" .. rd("sniper_zoom"))
      assert(rd("ppu_mask_val") == 0x5E, "Expected emerald scope tint $5E when zoomed!")
      pad.b = true; step(4); pad.b = false; step(8)
      assert(rd("sniper_zoom") == 2, "Expected Sniper 10X zoom (2) on 2nd B press! got=" .. rd("sniper_zoom"))
      pad.b = true; step(4); pad.b = false; step(12)
      assert(rd("sniper_zoom") == 0, "Expected Sniper zoom off (0) on 3rd B press! got=" .. rd("sniper_zoom"))
      assert(rd("ppu_mask_val") == 0x1E, "Expected normal PPU mask $1E after zoom exit!")
    end
    -- Test trigger (and Plasma Pistol Overcharge + Overheat on wid == 3) + behind-weapon muzzle flash Z-sort!
    local trig_frames = (wid == 3) and 48 or 18
    zap.trigger = true
    for k = 1, trig_frames do
      step(1)
      if rd("flash_timer") > 0 then
        local oam_base = sym["oam_buf"]
        local last_gun_idx = -1
        local first_fl_idx = 999
        for si = 0, 63 do
          local yy = emu.read(oam_base + si * 4, emu.memType.nesDebug)
          local tl = emu.read(oam_base + si * 4 + 1, emu.memType.nesDebug)
          if yy < 224 then
            if (tl % 2 == 0) and tl >= 0x80 then last_gun_idx = si end
            if (tl % 2 == 1) and tl >= 0x81 and tl <= 0xBD and si < first_fl_idx then first_fl_idx = si end
          end
        end
        if last_gun_idx >= 0 and first_fl_idx < 999 then
          if first_fl_idx <= last_gun_idx then
            local dump = {}
            for dj = 0, 63 do
              local dy = emu.read(oam_base + dj * 4, emu.memType.nesDebug)
              local dt = emu.read(oam_base + dj * 4 + 1, emu.memType.nesDebug)
              local da = emu.read(oam_base + dj * 4 + 2, emu.memType.nesDebug)
              if dy < 224 and dj >= math.max(0, first_fl_idx - 2) and dj <= math.min(63, last_gun_idx + 2) then
                dump[#dump + 1] = string.format("%d:(y=%d,t=$%02X,a=$%02X)", dj, dy, dt, da)
              end
            end
            assert(false, string.format("Muzzle flash z-sort fail on wid=%d! flash=%d <= gun=%d [%s]", wid, first_fl_idx, last_gun_idx, table.concat(dump, " ")))
          end
          saw_flash_zsort = true
        end
      end
    end
    if wid == 3 then
      assert(rd("pp_charge") >= 6, "Expected Plasma Pistol hold-to-charge pp_charge >= 6! got=" .. rd("pp_charge"))
    end
    zap.trigger = false
    step(18)
    if wid == 3 then
      assert(rd("pp_overheat") > 0, "Expected Plasma Pistol overcharge release to trigger overheat! got=" .. rd("pp_overheat"))
      for _ = 1, 140 do
        step(1)
        if rd("wpn_reload_timer") == 0 and rd("pp_overheat") == 0 then break end
      end
      step(4) -- Wait out overheat vent completely before cycling Select to Needler!
    end
  end
  assert(rd("wpn_id") == 0, "Expected 7 Select presses to wrap back to MA5B AR! got=" .. rd("wpn_id"))
  assert(saw_flash_zsort, "Expected behind-weapon muzzle flash OAM order verification!")
  local uniq_pals = 0
  for _ in pairs(wpn_pals) do uniq_pals = uniq_pals + 1 end
  print("DYNAMIC WEAPON PALETTES SEEN:", uniq_pals)
  assert(uniq_pals >= 5, "Expected >= 5 distinct dynamic per-weapon sprite palettes! got=" .. uniq_pals)

  -- Test Jump (A), Melee (B), Grenade (Start), & Reload (Down+B)
  pad.a = true
  for _ = 1, 10 do step(1); if rd("wpn_jump_timer") > 0 then break end end
  pad.a = false
  assert(rd("wpn_jump_timer") > 0, "Expected Jump timer triggered on A")
  step(26)
  pad.b = true
  for _ = 1, 10 do step(1); if rd("wpn_melee_timer") > 0 then break end end
  pad.b = false
  assert(rd("wpn_melee_timer") > 0, "Expected Melee timer triggered on B")
  step(28)
  pad.up = true
  pad.b = true
  for _ = 1, 10 do step(1); if rd("wpn_gren_timer") > 0 then break end end
  pad.b = false
  pad.up = false
  assert(rd("wpn_gren_timer") > 0, "Expected Frag Grenade throw timer triggered on Up+B")
  step(28)
  pad.down = true; pad.b = true; step(6); pad.b = false; pad.down = false; step(4)
  print("ALL 7 WEAPONS + BEHIND FLASH Z-SORT + ACTIONS OK!")

  -- 6. Track & fight 3 Red Spartans using BFS nav across 30 Battle Creek nodes + Zapper aim until kill!
  local NAV_EDGES = {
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
  local function bfs_dir(src, dst)
    if src == dst or not NAV_EDGES[src] then return nil end
    local q, seen, qi = {{n=src, d=nil}}, {[src]=true}, 1
    while qi <= #q do
      local c = q[qi]; qi = qi + 1
      for dir, nxt in pairs(NAV_EDGES[c.n] or {}) do
        local fd = c.d or dir
        if nxt == dst then return fd end
        if not seen[nxt] then seen[nxt] = true; q[#q+1] = {n=nxt, d=fd} end
      end
    end
    return nil
  end
  local function go_node(dst)
    local guard = 0
    while rd("cur_node") ~= dst and guard < 24 do
      guard = guard + 1
      local wd = bfs_dir(rd("cur_node"), dst)
      assert(wd ~= nil, "No BFS path from " .. rd("cur_node") .. " to " .. dst)
      if rd("cur_dir") ~= wd then
        local diff = (wd - rd("cur_dir")) % 4
        local btn = (diff == 3) and "right" or "left"
        pad[btn] = true
        for _ = 1, 60 do step(1); if rd("cur_dir") == wd then break end end
        pad[btn] = false; step(6)
      else
        local sn = rd("cur_node")
        pad.up = true
        for _ = 1, 80 do step(1); if rd("cur_node") ~= sn then break end end
        pad.up = false; step(8)
      end
    end
    assert(rd("cur_node") == dst, "Failed to reach node " .. dst)
  end

  -- Settle any Section 5 in-flight grenade/projectile and re-center in mid-canyon before Section 6 duel
  step(95)
  go_node(9)
  local saw_bot = false
  local got_hit = false
  local got_kill = false
  local saw_interp = false
  local bot_hist = {{[bn0]=true}, {[bn1]=true}, {[bn2]=true}}
  sample_angles = true
  local move_t_sym = assert(sym["bots_move_t"], "Missing bots_move_t symbol")
  local base_score = rd("score_p")
  local tick = 0
  while tick < 3400 do
    for bi = 0, 2 do
      bot_hist[bi + 1][emu.read(bots_sym + bi, emu.memType.nesDebug)] = true
      local mt = emu.read(move_t_sym + bi, emu.memType.nesDebug)
      if mt >= 1 and mt <= 15 then saw_interp = true end
    end
    if got_hit and rd("score_p") > base_score then
      got_kill = true
      print(string.format("SPARTAN KILLED! score_p=%d tick=%d bank5116_writes=%d", rd("score_p"), tick, bank5116_writes))
      break
    end
    local bvis = rd("bot_vis")
    if bvis == 1 and rd("bot_ai_state") ~= 3 then
      pad.up = false; pad.right = false; pad.left = false
      saw_bot = true
      local bx = rd("bot_sx")
      local by = rd("bot_sy")
      local lod = rd("bot_lod")
      local ty = by - (6 + lod * 4)
      local tx = math.max(16, math.min(240, bx))
      local tyy = math.max(20, math.min(205, ty))
      if rd("zap_valid") == 0 then
        zap.trigger = false
        zap.x = math.max(40, math.min(216, bx))
        zap.y = math.min(108, tyy)
      else
        zap.x = zap.x + math.max(-6, math.min(6, tx - zap.x))
        zap.y = zap.y + math.max(-6, math.min(6, tyy - zap.y))
        local on_tgt = (math.abs(zap.x - bx) <= 10 and math.abs(zap.y - tyy) <= 12)
        if rd("opt_flash_state") ~= 0 then
          zap.trigger = zap.trigger
        elseif on_tgt and (tick % 12) < 6 then
          zap.trigger = true
        elseif rd("target_locked") == 1 and (tick % 12) < 8 then
          zap.trigger = true
        else
          zap.trigger = false
        end
      end
      if rd("hit_flash_bot") > 0 and rd("opt_flash_state") == 0 and not got_hit then
        got_hit = true
        print(string.format("HIT SPARTAN @ tick=%d bx=%d by=%d lod=%d sh=%d hp=%d",
          tick, bx, by, lod, rd("bot_shield"), rd("bot_hp")))
        step(2); tick = tick + 2
        save_png("mesen_gameplay_check.png")
      end
      step(1); tick = tick + 1
    else
      zap.trigger = false
      zap.x = zap.x + math.max(-2, math.min(2, 128 - zap.x))
      zap.y = zap.y + math.max(-2, math.min(2, 108 - zap.y))
      local cn, bn = rd("cur_node"), rd("bot_node")
      local start_bi = math.floor(tick / 240) % 3
      local open_bn, any_bn = nil, nil
      for off = 0, 2 do
        local bi = (start_bi + off) % 3
        if emu.read(sym["bots_ai_state"] + bi, emu.memType.nesDebug) ~= 3 then
          local cbn = emu.read(bots_sym + bi, emu.memType.nesDebug)
          if any_bn == nil then any_bn = cbn end
          if cbn >= 6 and cbn <= 20 and open_bn == nil then open_bn = cbn end
        end
      end
      if open_bn ~= nil then
        bn = open_bn
      elseif rd("bot_ai_state") == 3 and any_bn ~= nil then
        bn = any_bn
      end
      if cn == bn then bn = (cn == 13) and 9 or 13 end
      local wd = bfs_dir(cn, bn)
      if wd ~= nil and rd("cur_dir") ~= wd then
        local diff = (wd - rd("cur_dir")) % 4
        local btn = (diff == 3) and "right" or "left"
        pad[btn] = true
        for _ = 1, 60 do
          step(1); tick = tick + 1
          if rd("cur_dir") == wd or rd("bot_vis") == 1 or rd("score_p") > base_score then break end
        end
        pad[btn] = false; step(12); tick = tick + 12
      elseif wd ~= nil then
        local sn = cn
        pad.up = true
        for _ = 1, 80 do
          step(1); tick = tick + 1
          if rd("cur_node") ~= sn or rd("bot_vis") == 1 or rd("score_p") > base_score then break end
        end
        pad.up = false; step(12); tick = tick + 12
      else
        pad.right = true
        for _ = 1, 60 do
          step(1); tick = tick + 1
          if rd("bot_vis") == 1 or rd("score_p") > base_score then break end
        end
        pad.right = false; step(12); tick = tick + 12
      end
    end
  end
  pad.up = false; pad.right = false; pad.left = false; zap.trigger = false

  if not got_hit then save_png("mesen_gameplay_check.png") end
  assert(saw_bot, "Expected to spot Red Spartan on Battle Creek")
  assert(got_hit, "Expected Zapper gunfire to hit Red Spartan")
  assert(got_kill, "Expected Red Spartan elimination & score_p == 1")
  assert(max_spr_scanline <= 8, "OAM scanline overflow! max=" .. max_spr_scanline)
  assert(bank5116_writes >= 2, "Expected active DMC PRG bank switching ($5116)")

  -- 6b. Test Back-Melee Assassination Insta-Kill (Even Through 80 HP Full 2X Overshield!)
  local assassin_cb_active = false
  local killed_slot = nil
  emu.addMemoryCallback(function()
    if not assassin_cb_active then return end
    killed_slot = rd("active_bot_idx")
    emu.write(sym["bot_vis"], 1, emu.memType.nesDebug)
    emu.write(sym["bot_ai_state"], 0, emu.memType.nesDebug)
    emu.write(sym["bot_lod"], 6, emu.memType.nesDebug)
    emu.write(sym["bot_angle"], 4, emu.memType.nesDebug)  -- straight rear
    emu.write(sym["bot_shield"], 80, emu.memType.nesDebug) -- full 2X Overshield!
    emu.write(sym["bot_hp"], 32, emu.memType.nesDebug)
  end, emu.callbackType.exec, sym["combat_melee_player"])
  local pre_assass_score = rd("score_p")
  -- Ensure current weapon is UNSC Assault Rifle (select back to 0 if needed) and tap B (melee)
  while rd("wpn_id") ~= 0 do tap("select") end
  sample_angles = false
  assassin_cb_active = true
  pad.b = true; step(4); pad.b = false; step(6)
  assassin_cb_active = false
  sample_angles = true
  assert(killed_slot ~= nil, "Expected combat_melee_player assassination callback to trigger!")
  local k_state = emu.read(sym["bots_ai_state"] + killed_slot, emu.memType.nesDebug)
  local k_sh = emu.read(sym["bots_shield"] + killed_slot, emu.memType.nesDebug)
  local k_hp = emu.read(sym["bots_hp"] + killed_slot, emu.memType.nesDebug)
  assert(k_state == 3 and k_sh == 0 and k_hp == 0,
    string.format("Expected Back-Melee Assassination insta-kill through 80-shield! slot=%d state=%d sh=%d hp=%d",
      killed_slot, k_state, k_sh, k_hp))
  assert(rd("score_p") == pre_assass_score + 1, "Expected Back-Melee Assassination to score kill!")
  print("BACK-MELEE OVERSHIELD ASSASSINATION INSTA-KILL OK! score_p=" .. rd("score_p"))

  -- 7. Walk Red/Blue Base Interiors + Flag Stands + Roofs + Strict Upper Traversal + Depth Clip Checks!
  local function turn_to(wd)
    while rd("cur_dir") ~= wd do
      local diff = (wd - rd("cur_dir")) % 4
      local btn = (diff == 3) and "right" or "left"
      pad[btn] = true
      for _ = 1, 60 do step(1); if rd("cur_dir") == wd then break end end
      pad[btn] = false; step(6)
    end
  end

  -- 7a. Red Base Interior (2) -> Back Flag Stand (0) -> Red Roof (4) -> Jump Down (6)
  go_node(2)
  assert(rd("cur_node") == 2, "Expected Red Base interior node 2")
  go_node(0)
  assert(rd("cur_node") == 0, "Expected Red Flag Stand node 0")
  go_node(4)
  assert(rd("cur_node") == 4, "Expected Red Base Roof node 4")
  turn_to(0)
  step(8)
  save_png("mesen_base_roof_check.png")
  go_node(6)
  assert(rd("cur_node") == 6, "Expected jump down from Red Base Roof to node 6")

  -- 7b. Blue Base Interior (22) -> Back Flag Stand (24) -> Blue Roof (25) -> Jump Down (18)
  go_node(22)
  assert(rd("cur_node") == 22, "Expected Blue Base interior node 22")
  go_node(24)
  assert(rd("cur_node") == 24, "Expected Blue Flag Stand node 24")
  go_node(25)
  assert(rd("cur_node") == 25, "Expected Blue Base Roof node 25")
  go_node(18)
  assert(rd("cur_node") == 18, "Expected jump down from Blue Base Roof to node 18")

  -- 7c. Strict Upper Traversal Rules:
  -- Creek North (11) facing North (1) must NOT climb cliff straight up to North Sniper (26)!
  go_node(11)
  turn_to(1)
  pad.up = true; step(28); pad.up = false; step(4)
  assert(rd("cur_node") == 11, "Expected N11 facing North NOT to reach N26 directly! got=" .. rd("cur_node"))

  -- West Ridge S (10) -> Plasma Pistol pickup check (WPN=3), then Ridge N (8) Ladder Air Lift -> N26 Sniper (WPN=5) -> N28 Rocket (WPN=6) -> One-Way Jump Down (12)
  go_node(10)
  assert(rd("cur_node") == 10 and rd("wpn_id") == 3, "Expected Plasma Pistol auto-pickup at N10! got wpn=" .. rd("wpn_id"))
  go_node(8)
  turn_to(1)
  go_node(26)
  assert(rd("cur_node") == 26 and rd("wpn_id") == 5, "Expected Air Lift to N26 Sniper auto-pickup! got wpn=" .. rd("wpn_id"))
  go_node(28)
  assert(rd("cur_node") == 28 and rd("wpn_id") == 6, "Expected Balcony Jump-Across to N28 Rocket auto-pickup! got wpn=" .. rd("wpn_id"))
  turn_to(0)
  pad.down = true; step(28); pad.down = false; step(4)
  assert(rd("cur_node") == 28, "Must NOT backpedal across jump-link N28->N26! got=" .. rd("cur_node"))
  turn_to(3)
  step(8)
  save_png("mesen_airlift_rocket_check.png")
  go_node(12)
  assert(rd("cur_node") == 12, "Expected One-Way Jump Down to Creek Mid N (12)")
  pad.down = true; step(28); pad.down = false; step(4)
  assert(rd("cur_node") ~= 28, "Must NOT backpedal up one-way drop from N12 to N28!")

  -- East Rock Jump-Up (15 -> 27 -> 28) & South Ladder Air Lift (17 -> 29 -> 14)
  go_node(15)
  go_node(27)
  go_node(28)
  assert(rd("cur_node") == 28, "Expected East Rock Jump-Up 15->27->28 to reach Rocket Arch Top")
  go_node(17)
  go_node(29)
  assert(rd("cur_node") == 29 and rd("wpn_id") == 5, "Expected South Ladder Air Lift 17->29 Sniper! got wpn=" .. rd("wpn_id"))
  go_node(14)
  assert(rd("cur_node") == 14, "Expected One-Way Jump Down 29->14 to Creek South")

  local moved_bots = 0
  for bi = 1, 3 do
    local cnt = 0
    for _ in pairs(bot_hist[bi]) do cnt = cnt + 1 end
    if cnt >= 2 then moved_bots = moved_bots + 1 end
  end
  local n_angles = 0
  for _ in pairs(seen_angles) do n_angles = n_angles + 1 end
  assert(moved_bots >= 2, "Expected independent multi-bot movement across Battle Creek! moved=" .. moved_bots)
  assert(n_angles >= 2, "Expected opponents to exhibit multiple 3D facing angles! n_angles=" .. n_angles)
  assert(saw_interp, "Expected smooth 3D bots_move_t interpolation (1..15) without teleporting!")
  assert(max_spr_scanline <= 8, "OAM scanline overflow after 30-node traversal! max=" .. max_spr_scanline)

  local fin_sp, fin_se, fin_node, fin_wpn = rd("score_p"), rd("score_e"), rd("cur_node"), rd("wpn_id")

  -- Pause / Resume / Quit verification (START toggles pause with $FE tint; B quits to MAIN MENU)
  tap("start")
  assert(rd("game_state") == 1 and rd("game_paused") == 1 and rd("ppu_mask_val") == 0xFE,
    "Expected START to pause gameplay with $FE dim tint! paused=" .. rd("game_paused"))
  tap("start")
  assert(rd("game_state") == 1 and rd("game_paused") == 0 and rd("ppu_mask_val") == 0x1E,
    "Expected START to unpause gameplay!")
  tap("start")
  assert(rd("game_paused") == 1, "Expected second START pause")
  tap("b")
  step(12)
  assert(rd("game_state") == 0 and rd("menu_screen") == 1 and rd("game_paused") == 0,
    "Expected B while paused to quit cleanly to MENU_MAIN! state=" .. rd("game_state") .. " scr=" .. rd("menu_screen"))

  -- Game Over VICTORY! / DEFEAT! + Final Score verification
  local function rd_str(sym_name, maxlen)
    local b = {}
    local a = sym[sym_name]
    for i = 0, maxlen - 1 do
      local c = emu.read(a + i, emu.memType.nesDebug)
      if c == 0 then break end
      b[#b + 1] = string.char(c)
    end
    return table.concat(b)
  end
  emu.write(sym["score_p"], 5, emu.memType.nesDebug)
  emu.write(sym["score_e"], 2, emu.memType.nesDebug)
  emu.write(sym["end_timer"], 2, emu.memType.nesDebug)
  emu.write(sym["game_state"], 2, emu.memType.nesDebug)
  step(24)
  assert(rd("game_state") == 0 and rd("menu_screen") == 6 and rd("menu_cursor") == 2,
    "Expected MENU_GAMEOVER cursor=2 on Victory! got gs=" .. rd("game_state") .. " scr=" .. rd("menu_screen"))
  local res_v = rd_str("go_res_str", 16)
  local sc_v  = rd_str("go_score_str", 16)
  assert(res_v:sub(1, 7) == "VICTORY" and sc_v:find("5 - 2", 1, true),
    "Bad VICTORY strings: " .. res_v .. " / " .. sc_v)
  save_png("mesen_gameover_victory.png")

  emu.write(sym["score_p"], 1, emu.memType.nesDebug)
  emu.write(sym["score_e"], 5, emu.memType.nesDebug)
  emu.write(sym["end_timer"], 2, emu.memType.nesDebug)
  emu.write(sym["game_state"], 2, emu.memType.nesDebug)
  step(24)
  assert(rd("game_state") == 0 and rd("menu_screen") == 6 and rd("menu_cursor") == 2,
    "Expected MENU_GAMEOVER cursor=2 on Defeat!")
  local res_d = rd_str("go_res_str", 16)
  local sc_d  = rd_str("go_score_str", 16)
  assert(res_d:sub(1, 6) == "DEFEAT" and sc_d:find("1 - 5", 1, true),
    "Bad DEFEAT strings: " .. res_d .. " / " .. sc_d)
  save_png("mesen_gameover_defeat.png")
  tap("b")
  step(12)
  assert(rd("menu_screen") == 1, "Expected B from MENU_GAMEOVER -> MENU_MAIN! got=" .. rd("menu_screen"))

  print(string.format("ALL ROM TESTS PASSED! max_spr_scanline=%d pistol_bank=%d score=%d-%d node=%d wpn=%d moved_bots=%d angles=%d",
    max_spr_scanline, wpn_banks[1] or 0, fin_sp, fin_se, fin_node, fin_wpn, moved_bots, n_angles))
end)

emu.addEventCallback(function()
  if coroutine.status(script) == "dead" then return end
  local cur_nt = rd("nt_show_bit")
  if last_nt ~= nil and cur_nt ~= last_nt then
    nt_flips = nt_flips + 1
  end
  last_nt = cur_nt
  check_oam_scanlines()
  if sample_angles and rd("game_state") == 1 then
    for bi = 0, 2 do
      if emu.read(sym["bots_vis"] + bi, emu.memType.nesDebug) == 1 and
         emu.read(sym["bots_ai_state"] + bi, emu.memType.nesDebug) ~= 3 then
        seen_angles[emu.read(sym["bots_angle"] + bi, emu.memType.nesDebug)] = true
      end
    end
  end

  local ok, err = coroutine.resume(script)
  if not ok then
    print("TEST FAIL:", err)
    emu.stop(1)
  elseif coroutine.status(script) == "dead" then
    emu.stop(0)
  end
end, emu.eventType.endFrame)
