"""Explicit >255 ammo fixtures in real Mesen; not an inventory access proof.

Only normal slots/ammo and pose/health/timer edge fixtures are injected. Hidden
ammo/high bits are never injected. Migration, switching, radial grants, pickups,
reload and death/respawn execute game code. Ordinary 57-case tests stay separate.
"""
import argparse
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_weapon_mode_ui import Harness


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--renderer', choices=('main', 'native'), required=True)
    ap.add_argument('--project-root', type=Path, help='Explicit standalone project root')
    ap.add_argument('--build-dir', type=Path, help='Exact build directory under test')
    args = ap.parse_args()
    h = Harness(args.renderer, 'overflow', args.project_root, args.build_dir)
    h.save.unlink(missing_ok=True)
    h.symbols('apply_cfg game_tick cur_bank_a000 cfg_map cfg_allwpn cfg_bots cfg_weapons cfg_time_limit cfg_score_limit cfg_type cfg_humans '
              'a_flags a_hp a_sh a_w0 a_mag0 a_res0 a_w1 a_mag1 a_res1 a_reload a_charge a_cool a_stimer a_btimer a_zoom a_wpose '
              'a_xh a_yh a_xl a_yl a_resp gm_over aw_tot aw_all aw_on rad_on rad_dir sx_tim tick_ext '
              'aw_promote_humans aw_promote_done aw_fill item_n it_id it_x it_y it_tmr take_item taken')
    _, off = h.symbol('apply_cfg')
    h.syms['apply_bank'] = (off-16)//8192 if 0xA000 <= h.syms['apply_cfg'] < 0xC000 else 1
    mag, reserve, startmag, startres = (h.table(n) for n in ('wp_mag', 'wp_resmax', 'wp_startmag', 'wp_startres'))
    assert all(m+r <= 255 or w in (0, 8) for w, (m, r) in enumerate(zip(mag, reserve))), 'Unsupported overflow class'
    assert all(0 <= v <= 255 for v in mag+reserve)
    chosen = None
    for i in range(19):
        _, p = h.symbol(f'map_hdr_{i:02d}')
        p += 21
        p += 1+h.data[p]
        n = h.data[p]
        spawns = [list(h.data[p+1+4*j:p+5+4*j]) for j in range(n)]
        p += 1+4*n
        items = [list(h.data[p+1+4*j:p+5+4*j]) for j in range(h.data[p])]
        physical = ([v for v in items if v[2] < 15 and v[2] not in (10, 11)] + [v for v in items if v[2] in (10, 11)])[:42]
        safe = [v for v in spawns if not any(v[:2] == item[:2] for item in items)]
        if len(safe) >= 2 and {0, 8}.issubset({v[2] for v in physical}):
            far = max(safe[1:], key=lambda v: (v[0]-safe[0][0])**2 + (v[1]-safe[0][1])**2)
            chosen = i, safe[0][:2] + far[:2]
            break
    assert chosen is not None, 'Need actual physical AR/flame pickups and an item-free source spawn'
    h.run('wide-totals', 'test_inventory_overflow.lua', dict(INV_SCRIPT=h.script(split=True),
        INV_MAP=str(chosen[0]), INV_SAFE=','.join(map(str, chosen[1])),
        INV_MAG=','.join(map(str, mag)), INV_RES=','.join(map(str, reserve)),
        INV_PICK=','.join(map(str, h.table('wp_pickres'))), INV_ENERGY=','.join(map(str, h.table('wp_energy'))),
        INV_STARTMAG=','.join(map(str, startmag)), INV_STARTRES=','.join(map(str, startres))))
    print('PASS overflow fixtures: both humans, equipped/hidden, 256/300/capacity, pickups/grants/reload/respawn/restart')


if __name__ == '__main__':
    main()
