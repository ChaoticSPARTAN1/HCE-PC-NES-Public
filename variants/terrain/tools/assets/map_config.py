"""Per-map settings for build_maps.py (hand-tuned, see docs/MAPS.md).

cell      : grid cell size in Halo world units (1 unit = 10 ft)
k         : fine lattice samples per cell edge (fine spacing = cell / k)
rot       : 90-degree counter-clockwise turns applied after "north up"
rules     : floor selection rules for flattening (first match wins):
              box=(x0,y0,x1,y1) world, zmin/zmax, pick lowest|highest,
              solid=True forces the box to wall
step      : 3D walk step (max |dz| between neighbouring floor samples)
step2d    : max |dz| between neighbouring chosen floors in the flattened sheet
thr       : fraction of a cell that must be floor for the cell to open
pal       : NES colours: sky, ground, hue A lit/dark, hue B lit/dark
indoor    : structural metal uses hue A (else terrain = A, structures = B)
classes   : material-class -> (hue, pattern) overrides
notes     : flattening notes copied into docs/MAPS.md
"""

MAPS = [
    dict(id=0, cache='beavercreek', name='BATTLE CREEK', desc='TWO BASES SPLIT BY A CREEK',
         cell=0.70, rot=0, scenery=True, pal=(0x21, 0x1A, 0x27, 0x17, 0x22, 0x12),
         notes='Bases keep their ground floor (lowest level); upper decks and roofs are dropped. '
               'The creek bed and the rock arch over it are flattened to the creek level.'),
    dict(id=1, cache='sidewinder', name='SIDEWINDER', desc='FROZEN CANYON, TWIN BASES',
         cell=1.75, rot=0, scenery=True, pal=(0x31, 0x30, 0x1C, 0x0C, 0x27, 0x17),
         notes='Ground level of the horseshoe canyon; base interiors use their lower floor. '
               'Ice caves and the high ledges are merged into the valley floor or dropped.'),
    dict(id=2, cache='damnation', name='DAMNATION', desc='COVENANT HYDRO FACILITY',
         cell=0.55, rot=0, pal=(0x03, 0x01, 0x24, 0x14, 0x2C, 0x1C), indoor=True,
         classes=dict(covenant=(0, 1), strips=(0, 2), panel=(0, 1), tech=(1, 6), grate=(1, 5)),
         notes='Very vertical. Lowest walkable floor per column is kept, so the lower river '
               'channel and ground-floor halls dominate; catwalks/upper ledges are flattened away.'),
    dict(id=3, cache='ratrace', name='RAT RACE', desc='MAZE OF SERVICE TUNNELS',
         cell=0.55, rot=0, pal=(0x00, 0x07, 0x21, 0x11, 0x27, 0x17), indoor=True,
         notes='Mostly single level; lower tunnels win where the upper ramp passes over them.'),
    dict(id=4, cache='prisoner', name='PRISONER', desc='CRATES, CATWALKS, NO MERCY',
         cell=0.45, rot=0, pal=(0x31, 0x10, 0x22, 0x12, 0x2C, 0x1C), indoor=True,
         notes='Two storeys. Ground floor kept; the upper floor and bridges are dropped.'),
    dict(id=5, cache='hangemhigh', name="HANG 'EM HIGH", desc='TOMBSTONES AND HIGH LEDGES',
         cell=0.62, rot=0, pal=(0x21, 0x00, 0x10, 0x00, 0x20, 0x10), indoor=True,
         notes='Pit floor with tombstones kept; the high walkways along the walls are dropped.'),
    dict(id=6, cache='chillout', name='CHILL OUT', desc='COMPACT ARENA, FAST KILLS',
         cell=0.50, rot=0, pal=(0x0C, 0x01, 0x2C, 0x1C, 0x25, 0x15), indoor=True,
         notes='Lower floor kept; the raised rooms and ramps fold onto it.'),
    dict(id=7, cache='carousel', name='DERELICT', desc='ABANDONED ORBITAL PLATFORM',
         cell=0.52, rot=0, pal=(0x02, 0x00, 0x21, 0x11, 0x26, 0x16), indoor=True,
         notes='Ring corridor and central pit; the upper ring deck is dropped.'),
    dict(id=8, cache='boardingaction', name='BOARDING ACTION', desc='TWO SHIPS, ONE VOID',
         cell=0.75, rot=0, pal=(0x01, 0x00, 0x22, 0x12, 0x27, 0x17), indoor=True,
         rules=[dict(pick='nearest', z=0.6)],
         notes='Two hulls joined only by teleporters. Lowest decks kept per column.'),
    dict(id=9, cache='putput', name='CHIRON TL-34', desc='CLONE LAB TELEPORT MAZE',
         cell=0.90, rot=0, pal=(0x10, 0x00, 0x2B, 0x1B, 0x28, 0x18), indoor=True,
         notes='Isolated rooms joined only by teleporters (30 channels).'),
    dict(id=10, cache='bloodgulch', name='BLOOD GULCH', desc='BOX CANYON, TWO BASES',
         cell=2.20, rot=0, scenery=True, pal=(0x21, 0x1A, 0x27, 0x17, 0x11, 0x01),
         notes='Canyon floor; base interiors (lower level) kept, base roofs dropped.'),
    dict(id=11, cache='wizard', name='WIZARD', desc='SYMMETRIC TEMPLE ARENA',
         cell=0.50, rot=0, pal=(0x01, 0x0C, 0x21, 0x11, 0x24, 0x14), indoor=True,
         notes='Ground floor kept; the four raised corner towers fold to walls.'),
    dict(id=12, cache='longest', name='LONGEST', desc='ONE LONG HALL, NO COVER',
         cell=0.55, rot=0, pal=(0x00, 0x07, 0x28, 0x18, 0x21, 0x11), indoor=True,
         notes='Single level.'),
    dict(id=13, cache='dangercanyon', name='DANGER CANYON', desc='TWIN BASES IN A DESERT GORGE',
         cell=2.00, rot=0, scenery=True, pal=(0x21, 0x17, 0x26, 0x16, 0x2C, 0x1C), thr=0.35,
         notes='Gorge floor and base lower levels kept.'),
    dict(id=14, cache='deathisland', name='DEATH ISLAND', desc='BEACHES, CAVES AND CLIFFS',
         cell=2.30, rot=0, scenery=True, pal=(0x21, 0x38, 0x19, 0x09, 0x22, 0x12), no_floor=('underwater',), walk_nz=0.8,
         notes='Beach ring and plateau; caves flattened.'),
    dict(id=15, cache='gephyrophobia', name='GEPHYROPHOBIA', desc='ONE BRIDGE OVER THE ABYSS',
         cell=2.75, rot=0, pal=(0x31, 0x30, 0x1C, 0x0C, 0x26, 0x16),
         notes='Bridge deck kept over the canyon; lower canyon paths dropped.'),
    dict(id=16, cache='icefields', name='ICE FIELDS', desc='BASES ON A FROZEN PLAIN',
         cell=2.25, rot=0, scenery=True, pal=(0x32, 0x30, 0x11, 0x01, 0x27, 0x17),
         notes='Plain level; ice caves flattened.'),
    dict(id=17, cache='infinity', name='INFINITY', desc='VAST VALLEY, TOWERING BASES',
         cell=3.65, rot=0, scenery=True, pal=(0x21, 0x18, 0x23, 0x13, 0x10, 0x00),
         notes='Valley floor; bases reduced to their footprint.'),
    dict(id=18, cache='timberland', name='TIMBERLAND', desc='FOREST VALLEY WITH A STREAM',
         cell=2.10, rot=0, scenery=True, pal=(0x21, 0x19, 0x17, 0x07, 0x11, 0x01),
         notes='Valley floor and stream bed; base lower floors kept.'),
]

DEFAULTS = dict(k=6, rules=(), step=0.3, drop=2.5, step2d=0.3, thr=0.5, walk_nz=0.62, headroom=0.55,
                indoor=False, classes={}, min_comp=0.01, min_part=0.15,
                no_floor=(), style_reach=2.5, scenery=False)

# Flattening notes / known problems (reviewed against build/previews/maps/*.png).
NOTES = {
    'beavercreek': ('Lowest reachable floor per column: both bases keep their sunken ground floor with the '
                    'interior walls; upper decks, ramps to the roofs and the rock arch over the creek are dropped. '
                    'The creek bed has sloped banks and stays open. Boulders come from the BSP; the one pine is a pillar.',
                    'Base interiors are 1-cell corridors at 0.7 u/cell.'),
    'sidewinder': ('Valley floor of the horseshoe canyon; the central rock and the end cliffs read as walls; '
                   'the raised ledges at the two top corners stay as walled terraces reached by ramps. Bases keep '
                   'their lower corridors only. Snow rocks/pines are pillars.',
                   'Base interiors collapse to narrow corridors at 1.75 u/cell.'),
    'damnation': ('Lowest floor: lower river halls, the two base ground floors and the long hall; catwalks and '
                  'upper bridges are dropped; the tall ramp/walkway is kept only where nothing lies below it.', ''),
    'ratrace': ('Mostly one level; where the elevated ramp crosses the lower tunnel the tunnel wins and the ramp '
                'ends in a wall.', ''),
    'prisoner': ('Ground floor of both storeys kept (big hall with crate blocks); the upper floor, bridges and '
                 'the glass-floored walkway are dropped, so the grid is more open than the real map.',
                 'Upper-floor identity (walkways) is lost.'),
    'hangemhigh': ('Pit floor with the tombstones (1-2 cell blocks) and the trench; raised side walkways become '
                   'walled terraces with ramp gaps; high catwalks dropped.', ''),
    'chillout': ('Lower floor kept; the raised rooms and ramps fold onto it as walled areas; teleporters kept.', ''),
    'carousel': ('Central pit, ring corridor and the outer pods on the lowest level; the upper ring deck is dropped.', ''),
    'boardingaction': ('Per column the floor nearest the CTF deck height (z 0.6) is kept: the main interior deck '
                       'of each ship. Top deck and lower holds are used only where that deck is absent. The two '
                       'hulls are joined only by teleporters (8 channels).',
                       'Ships are ~8 cells wide; the open space between hulls is solid.'),
    'putput': ('Isolated rooms joined only by teleporters (30 channels), as in the original; rooms keep their '
               'main floor.', 'Rooms are small at 0.9 u/cell (extent limit 64 cells).'),
    'bloodgulch': ('Canyon floor; each base becomes a ~5x5 walled box with a small interior holding the flag '
                   '(base roofs and ramps dropped). Boulders/rocks are pillars; teleporters kept.',
                   'Base interiors are 2-3 cells at 2.2 u/cell.'),
    'wizard': ('Ground floor of the octagon; the four raised corner platforms and L-walls stay open but are '
               'outlined by walls (their ramps are the gaps).', ''),
    'longest': ('Single level.', ''),
    'dangercanyon': ('Gorge floor and both bases; the narrow bridges over the central chasm are kept with a 35% '
                     'coverage threshold; the chasm itself is solid. Boulders and pines are pillars.', ''),
    'deathisland': ("Sea floor ('underwater' material) removed; slopes steeper than ~37 deg (walk n.z 0.8) count "
                    'as walls so the plateau edges read; beach ring, two plateaus with the bases, central channel '
                    'and caves (cave roofs dropped). Boulders and trees are pillars.', ''),
    'gephyrophobia': ('Bridge deck with its lower ring walkways and the two bases; the two cliff-side paths are '
                      'separate strips joined by teleporters; the canyon is solid.', ''),
    'icefields': ('Snow plain paths, the frozen river channels and the two bases; ice bridges flattened. Snow '
                  'boulders and pines are pillars.', ''),
    'infinity': ('Figure-eight valley floor; the plateaus inside each loop are solid; bases reduced to their '
                 'lower footprint.', 'Bases are only a few cells at 3.65 u/cell.'),
    'timberland': ('Valley floor and stream bed; base lower floors at both ends; steep ridges become wall lines. '
                   'Pines and granite boulders are pillars (forest feel).', ''),
}
for _m in MAPS:
    _m['notes'], _m['problems'] = NOTES[_m['cache']]
