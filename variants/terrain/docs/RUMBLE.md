# Rumble on the NES (Limited Run SNES rumble controller)

Status: implemented and checked bit for bit in Mesen (the packets below come out
of the ROM exactly as shown). **Not tested on hardware**, and it needs one of the
wiring options below, because an NES controller port has no line the rumble pad
listens on.

## The LRG protocol

From LimitedRunGames-Tech/snes-rumble, `docs/RumbleTech.pdf` (v2.0, Randal
Linden). The pad listens on the SNES port's **IO Bit (pin 6)**. After the
normal pad read, the game sends 16 bits, each followed by a clock pulse:

| bits 1-8 (sentry) | bits 9-12 | bits 13-16 |
| --- | --- | --- |
| `0 1 1 1 0 0 1 0` | right motor (low freq) 0-15 | left motor (high freq) 0-15 |

The pad ignores anything without the sentry. Intensity 0 = off.

## The workaround

The NES has no IO Bit on its controller ports, but it does have three latch
outputs, OUT0-OUT2 (`$4016` bits 0-2). OUT0 is the pad strobe on both ports.
**OUT1 and OUT2 only reach the expansion port.** The NES Hub plugs into the
expansion port, and its CTRL add-on port (the one the SNES add-on uses) breaks
them out next to both pads' clocks and data. Pinout from the NES-Hub repo,
`Addon Ports Pinout.xlsx`, CTRL Addon Port (Mini DP):

| signal | Hub pin | add-on pin |
| --- | --- | --- |
| OUT0 (strobe) | 4 | 4 |
| OUT1 | 18 | 18 |
| OUT2 | 16 | 16 |
| /OE CTRL1 (port 1 clock) | 10 | 5 |
| /OE CTRL2 (port 2 clock) | 5 | 10 |
| CTRL1 D0 | 12 | 3 |
| CTRL2 D0 | 1 | 8 |

So the game sends:

- **Port 1 pad:** data on **OUT1**, clocked by a `$4016` read (/OE CTRL1).
- **Port 2 pad:** data on **OUT2**, clocked by a `$4017` read (/OE CTRL2).

Both ports go out together each frame, right after the pad read in the NMI
(`rumble_out`, src/core/system.s). A clock pulse is just a normal pad read
pulse, so the pad shifts in one bit per pulse exactly as on a Super NES.

### What has to be wired

The SNES pad's IO Bit (SNES connector **pin 6**) must be connected to OUT1
(port 1) or OUT2 (port 2):

1. **NES Hub + SNES add-on.** If the add-on already routes pin 6 of each SNES
   socket to OUT1 / OUT2, nothing else is needed; I couldn't find its
   schematic. If it doesn't, it's a two-wire mod inside the add-on:
   - SNES port 1 pin 6 → add-on side pin 18 (OUT1)
   - SNES port 2 pin 6 → add-on side pin 16 (OUT2)

   Both are 5 V logic: OUT1/OUT2 are outputs of the NES's CPU and the pad's
   IO Bit is an input, so a plain wire is electrically fine.
2. **Without the Hub** (a plain SNES-to-NES controller-port adapter): the
   adapter can't reach OUT1/OUT2. One wire from the NES expansion port's OUT1
   (front-loader underside, see the NESdev wiki "Expansion port" page) to the
   adapter's SNES pin 6 does the same job for port 1.
3. **Bluetooth pads through the Hub** (BlueRetro firmware): BlueRetro already
   has beta support for the LRG rumble packet on the SNES. Rumbling Bluetooth
   pads on the NES would need a BlueRetro firmware change on the Hub that
   samples OUT1/OUT2 on the /OE clocks and decodes the same packet. That's a
   request for darthcloud / time2retro; the game already sends what it would
   need.

LRG's note that rumble doesn't work through multiplayer adapters is about SNES
multitaps, which use the IO Bit to select pads. The Hub's wired SNES add-on
gives each pad its own port, so that limit shouldn't apply there.

## In game

- Setting: SETTINGS > PLAYER SETUP > profile > CONTROLLER SETUP > RUMBLE
  OFF / LOW / MEDIUM / HIGH (default OFF). With it off nothing is sent and
  OUT1/OUT2 are never touched.
- Effects: weapon recoil (stronger for the sniper rifle, rocket launcher,
  shotgun and fuel rod gun) and taking damage.
- Sent every frame while on, motors off between effects, so a pad never keeps
  buzzing after an effect ends.
