#!/bin/sh
# usage: tools/prof.sh <end-frame> "<script>"  -> build/prof/profile.txt
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
names="frame bots_think game_tick do_move do_weapons do_pickups do_timers mode_tick human_input proj_update play_announcer buffer_free view_one cast_rays mark_edges finalize_rays compose view_hues draw_tracker oam_view collect sort_ents tracker_dots oam_end build_attrs fp_page hud_update update_weapon_pals submit_frame"
P=$(python "$ROOT/tools/sym.py" --bank $names)
PROF=""; i=1
for n in $names; do a=$(echo "$P" | cut -d, -f$i); PROF="$PROF$n=$a,"; i=$((i+1)); done
mkdir -p "$ROOT/build/prof"; rm -f "$ROOT/build/prof/profile.txt"
D="$(cygpath -m "$ROOT/build/prof")"
PROF="$PROF" SHOT_DIR="$D" END="$1" SCRIPT="$2" timeout 600 "$ROOT/tools-local/mesen/Mesen.exe" --testRunner "$(cygpath -m "$ROOT/tools/profile.lua")" "$(cygpath -m "$ROOT/build/${PROF_ROM:-haloce_quick.nes}")" --timeout=550 >/dev/null 2>&1
cat "$ROOT/build/prof/profile.txt"
