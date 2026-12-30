# Graphite mold generator (Carvera Air)

Turns a part model (STL or 3MF) into a **two-half split pour mold** and the **G-code to cut it** on a
Makera Carvera Air. It was first built for a test pour mold cut from 7.9 mm laminate flooring, as a
dry run before cutting the same molds in graphite.

What it makes from one model:

- `Mold_Half_A.stl`, `Mold_Half_B.stl`: the two halves, each a 100 x 100 x 7.9 mm board, parting face up
- `Mold_Half_A_complete.nc`, `Mold_Half_B_complete.nc`: **one NC file per half**, with every cut and one tool change
- `toolpath_preview.png`: the toolpaths, the simulated cut, and where material is left behind

![toolpath preview](docs/toolpath_preview.png)

*Preview made from the built-in sample part (`sample_part.py`). The bright bands on the right are deep,
narrow slots that the 1 mm ball cannot finish with only 3 mm of reach (see [Limits](#limits)).*

## Mold layout

- **Split:** the part is split through the middle of its model **Y** extent. Model **X** runs across the
  mold and model **Z = 0** (the part's base) faces the pour edge. Undercuts along Y are filled in, so each
  half pulls straight off.
- **Scale:** `--scale auto` (default) picks the largest 0.05 step that leaves `--min-floor` (1.8 mm) of
  board under the cavity. The original anvil (53.6 x 17.9 x 15.7 mm) comes out at **0.65**.
- **Pour edge:** the back edge (Y = 100), an end face of the clamped 15.8 mm block.
- **Gating:** a tapered sprue (13 mm across at the edge down to 6 mm), a 4 x 5 mm runner, and one
  4 x 2.5 mm gate into each foot the part stands on. Feet are found automatically from the model's base.
  The gating is cut half into each half.
- **Vents (half A only):** 1.2 mm wide, 0.4 mm deep. From each tip of the part out to the side edge,
  and from each outer foot corner back to the pour edge.
- **Alignment pins:** four 4 mm holes, 5 mm deep, at (10,10), (90,10), (10,90), (90,80). The last one is
  off the square, so the halves only go together one way. Half B is already mirrored: cut both halves
  face-up, then flip B onto A.

## Each NC file

1. Header comments listing both tools and the work zero.
2. **Operation 1, `M6 T1`, rack #101**, 3.175 mm (1/8") 2-flute flat end mill: roughing in 0.6 mm steps, leaving
   0.15 mm, then the four pin holes as helical (spiral) cuts.
3. **Tool change:** a `TOOL CHANGE` comment, spindle off (`M5`), vacuum off (`M852`), then `M6 T2`.
4. **Operation 2, `M6 T2`, rack #206**, 1.0 mm ball end mill: two finishing passes (along X, then along Y) over
   the cavity, sprue, runner and gates. On half A the vents are traced last, each starting off the
   board edge.
5. **Only when the half has a logo** (from `texture.py --logo`): another tool change, then
   **Operation 3, `M6 T3`, rack #304**, the 0.1 mm 60 degree V-bit (#304): rests the logo area the ball could not
   form, in layers no deeper than 0.2 mm (wood) below what the ball left.
6. Lift straight up to Z10, spindle off, vacuum off, and a single `M30`. There is no move back to X0 Y0, so nothing can
   run into a clamp on the way.

`check_nc.py` confirms each file has one to six `M6` calls numbered in order with the rack number on each, and one `M30` as the last command,
that the spindle and vacuum are off for every tool change and on for every cut, and that no comment has nested
parentheses. `make_mold.sh` runs it automatically and stops on a failure.

## Usage

```bash
pip install -r requirements.txt

# whole pipeline: heightfield -> mold STLs -> NC files -> check -> preview
./make_mold.sh Anvil_Combined_Flat.3mf out

# try it without a model of your own
python3 sample_part.py sample.stl && ./make_mold.sh sample.stl out
```

Takes about a minute. Extra arguments after the output folder go to `build_mold.py`:

```bash
./make_mold.sh part.stl out --scale 0.6 --thickness 10 --pin-d 4.05
```

Steps one at a time:

| Script | Does |
|---|---|
| `heights.py MODEL OUT.npz` | Ray-casts the model into a two-sided heightfield (`--res`, default 0.077 mm) |
| `channel.py OUT.nc A\|B SPEC.json` | Widens and deepens thin channels in a mold that is already cut, and adds vents. `channel_1911_1oz.json` is the 1911 trigger guard, trigger and hammer. `--only NAME` cuts just the named channels |
| `label.py OUT.nc A\|B --x X --y Y` | Engraves an A or B on the flat face with #304, 8 mm high and 0.3 mm deep, to tell the halves apart |
| `build_mold.py HEIGHTS.npz OUTDIR` | Builds both halves and writes `layout.json`. Options: `--scale`, `--board`, `--thickness`, `--min-floor`, `--ybase`, `--pin-d`, `--pin-depth`, `--vent-w`, `--vent-d` |
| `cam.py OUTDIR A\|B` | Toolpaths for one half, simulates the cut, and reports run time, gouges and material left. Option: `--reach` |
| `check_nc.py FILE.nc ...` | Checks the tool calls and program end (exit code 1 on a problem) |
| `preview.py OUTDIR` | Writes `OUTDIR/toolpath_preview.png` |
| `stack_halves.py OUTDIR STOCK_X STOCK_Y` | Puts both halves on one piece of stock (see below) |
| `texture.py HEIGHTS.npz OUT.npz --panel ... --logo IMG CX CZ HEIGHT` | Adds checkering to a panel (e.g. double-diamond grips) and/or a raised logo before `build_mold.py` |
| `turn.py HEIGHTS.npz OUT.npz --deg 9` | Turns the part in the mold plane (after texture.py) to fit a smaller block |
| `pin_test.py OUT.nc --layout layout.json --pin 2` | One pin hole only, to test the pin fit in graphite before the full cut |
| `place_halves.py OUTDIR STOCK_X STOCK_Y SLOT...` | Places any number of halves on the stock, turned in 90 degree steps |

Cutting speeds and step sizes are the `T1` / `T2` dictionaries at the top of `cam.py`.

### Both halves from one piece of stock

Make each half for half the stock, then place them with `stack_halves.py`. Example: a full-size
2 oz 1911 (54.7 x 11 x 48.7 mm, poured through the grip) on a 115 x 140 x 13 mm block:

```bash
python3 heights.py "1911 - 2oz.3mf" out/heights.npz
python3 build_mold.py out/heights.npz out --scale 1 --board-x 115 --board-y 70 --thickness 13 --ybase 58
python3 cam.py out A && python3 cam.py out B
python3 stack_halves.py out 115 140
python3 check_nc.py out/Stock_Half_A.nc out/Stock_Half_B.nc
```

`Stock_Half_A.nc` cuts half A in the back 70 mm with its pour edge on the back of the stock;
`Stock_Half_B.nc` cuts half B in the front 70 mm, turned 180 degrees, with its pour edge on the
front. Both use X0 Y0 at the stock's front-left corner and Z0 on top, so run them one after the other
without moving the stock, then cut the stock in two along Y = 70. `stock_layout.png` shows the layout.
To fit more on a block, lay the part level, shrink each half to the part, let the pins find free
space around it, and place the halves with `place_halves.py` (any position, turned in 90 degree steps).
Two full 1911 sets on a 4.5 x 5.5 x 0.5 in block (the slicer had the gun tilted 14 degrees):

```bash
python3 heights.py "1911 - 2oz.3mf" out/heights.npz --rotate-y 14
# remove the model's grip medallions, double-diamond checkering on both grip panels (0.9 mm pitch,
# 0.25 mm deep: what the 1 mm ball can form), SwagDad gnome on side A
python3 texture.py out/heights.npz out/heights.npz --erase-circle 117.7 -13.75 2.0 A \
        --erase-circle 118.1 -13.8 2.0 B --panel 117.9 -12.7 12.9 4.7 13.6 \
        --keep-diamond 0 10.95 4.6 6.6 --keep-diamond 0 -10.6 4.6 6.6 \
        --logo gnome.jpg 118.6 -13.6 6.5 --logo-angle 12.9 --logo-clear 0 --logo-side AB   # gnome, both grips
python3 build_mold.py out/heights.npz out --scale 1 --board-x 66 --board-y 55 --thickness 12.7 \
        --ybase 43.5 --pins auto --base-band 3
python3 cam.py out A && python3 cam.py out B
python3 place_halves.py out 114.3 139.7 Set1_A:A:0:0:90 Set1_B:B:58:0:270 Set2_A:A:0:69:90 Set2_B:B:58:69:270
python3 check_nc.py out/Set*.nc
```

On a non-square board the pins stay 10 mm in from each corner, with the back-right one 10 mm lower.

## Machine rules (shared with the challenge-coin jobs)

- **No straight plunges into material.** Every entry ramps in along the cut at 2 degrees or less
  (back and forth on short stretches), then comes back along the ramp at full depth to clear the wedge.
  Pin holes are cut as helixes at the same angle. `cam.py` reports any tool-sized pocket where a slow
  straight entry was unavoidable.
- **Material profiles:** `cam.py --material wood|graphite` picks the depth of cut and feeds (graphite is
  more cautious until a test cut says otherwise) and writes the material into the header. Name files with
  the part, set, half and material, e.g. `1911_set1_A_Wood.nc`.
- **T numbers run 1, 2, 3 ... in order, for the light strip.** In the Air's firmware source (Makera 1.0.9 and the community
  build) a tool change lights segments only for T1 to T6: one, two or three segments, then 3 + 1, 3 + 2 and 3 + 3 for
  T4 to T6. Any other number blinks the whole strip. The lights and the on-screen prompt use the same number, so the prompt
  cannot show the rack number at the same time.
- **Rack numbers** are in the comment on the `M6` line, `M6 T2 (RACK 407 = 2.0mm HOZLY corn, 10mm flute)`, and in the
  header. Put them in the file name too, in order (`1911_1oz_B_101-407-406-207-202-304_Graphite.nc`): Makera's
  controller app shows the file name while the job runs.
- **`M493.2 T-1` before every `M6`** clears the loaded tool. Without it `M6` does nothing when that number is still loaded
  from an earlier job, so the bit would be neither changed nor measured.
- **Vacuum on the external output:** `M851 S100` right after each spindle start, `M852` after each `M5`, so it is off while a
  bit is changed and measured and at the end. After an abort or E-stop it may stay on with the Makera firmware: send `M852`.
- Each tool starts with `G0 Z10`, crosses to its first cut at Z10, and only then comes down.
- **Clamps:** the header lists the area each bit covers below Z10 and every edge it passes or comes within 1 mm of. Keep
  clamps out of those areas: hops between cuts are only at Z1 to Z3. The areas include the 1/8" shank;
  the collet and spindle nose above it are wider.

## Conservative graphite files (`--conservative`)

The normal two-tool file sends the 1 mm ball straight into anything the 1/8" flat could not enter. On the 1911 that
was a bite of up to 2.6 mm deep, and it broke a 1 mm bit 11 seconds into its first graphite cut. `--conservative` avoids that:

```bash
python3 cam.py out B --material graphite --conservative            # whole half: 6 tools
python3 cam.py out B --material graphite --conservative --trim     # less finishing: 4 tools
python3 cam.py out A --material graphite --conservative --resume   # #101 work already cut: 5 tools
```

- Two cheap corn bits (#407 2 mm, #406 1 mm) clear the narrow spots, #207 (2 mm ball) does most of the finishing,
  #202 (1 mm ball) cuts only the fine detail and vents, and #304 cuts the logo.
- Every layer is measured from the simulated material, so no pass is deeper than the tool's `stepdown` (square to the
  surface) and none reaches more than about `drop` down a steep wall. The shank is kept clear of standing graphite too.
- `--trim` is for testing how much finishing a silver pour needs. It leaves out both corn bits, spaces #207's passes 0.5 mm
  apart and sends #202 only where #207 cannot reach. Bites, feeds, pin holes and the flat face are unchanged. Smooth areas
  keep light tool lines and shallow grooves such as the slide serrations come out softer. The 1 ozt 1911 drops from 5 h 07 to 3 h 24.
- Feeds are set low on purpose, close to the ones used on metal jobs. Expect 5 to 6 hours per half for the 1 ozt 1911.

## Carvera Air setup

- **Auto Leveling off** unless you want it, and probe Z0 on the top face of the stock.
- **Paper-test pause (off by default, `cam.py --paper-pause`):** after each `M6` but the first the file pauses
  with `M600` (spindle off, after the bit is measured). Jog to an uncut spot, step down until paper drags (work Z about 0.1), do not re-zero,
  raise to Z10 or higher, then Resume. Checked against the community firmware; confirm on stock firmware.

- **Work zero:** X0 Y0 at the board's **front-left corner**, Z0 on the **top face**. The pour edge goes at the back.
- **Holding the board:** double-sided tape plus edge stops works best. The pin holes are 10 mm in from
  the corners, and on half A the vents run 0.8 mm (2.4 mm with the bit's shank) off the side edges and the back edge. If you
  use clamps, keep them out of the areas listed at the top of the file.
- **Tools:** #101 is a 1/8" (3.175 mm) 2-flute flat end mill; #206 is a 1.0 mm ball end mill on a 1/8" shank.
  Each `M6` stops for the bit and then measures its length.
- **Order:** half A, then half B, each face-up, one file each.
- **Dry run first:** set Z0 about 10 mm above the board and run the file in the air to check the clamps,
  the travel and the tool change.
- **Laminate:** about 10,000 RPM, 800 mm/min cutting, 200-250 mm/min plunging. The aluminium-oxide wear
  layer dulls bits quickly, so use an old bit for roughing. Turn the feed down if it sounds rough.
- **Graphite:** graphite dust conducts electricity and gets everywhere. Use a vacuum or dust collection,
  keep the dust off the electronics, and clean the machine afterward. Graphite cuts dry; leave out coolant.

## Limits

- **Deep, narrow slots:** the toolpaths assume the 1 mm ball reaches only 3 mm below its 1/8" shank, so
  they stop about 3 mm down in slots narrower than the shank instead of rubbing the shank on the wall.
  The material-left panel of the preview shows where. With a long-reach or tapered-neck ball, run
  `cam.py OUTDIR A --reach 6` (and the same for B) to finish them to full depth.
- **Thin parts:** a part of the model narrower than the smallest ball bit (1 mm) comes out only a shallow groove, and silver will not
  fill it. The 1911's trigger guard is 0.75 mm wide at 1 ozt: the mold was 0.3 mm thick there against 2.3 mm in the model.
  Thicken such parts to about 1.4 x 2 mm in the model first, or repair the cut mold with `channel.py`.
- **Vent width:** the 1 mm ball cuts vents 1.0 mm wide, not the 1.2 mm in the STL.
- **Pin fit:** 4.0 mm holes may be tight on real 4 mm dowels. Test one hole first, or use `--pin-d 4.05`.
- **Not machine-verified:** the toolpaths come from this simulation, not from Makera CAM. Dry-run them first.

### 1 ozt 1911 on a 50 x 50 x 20 mm graphite block (one block per half)

```bash
S=0.7937   # 1 ozt; checkering pitch/depth divided by S so the mold still gets 0.9 / 0.25 mm
python3 texture.py out/heights.npz out/tex.npz --erase-circle 117.7 -13.75 2.0 A --erase-circle 118.1 -13.8 2.0 B \
        --panel 117.9 -12.7 12.9 4.7 13.6 --keep-diamond 0 10.95 4.6 6.6 --keep-diamond 0 -10.6 4.6 6.6 --sides AB \
        --pitch 1.134 --depth 0.315 --logo gnome.jpg 118.6 -13.6 6.5 --logo-angle 12.9 --logo-clear 0 --logo-side AB
python3 turn.py out/tex.npz out/turn.npz --deg 9
echo '{"halves":{"A":{"pins":[[4.2,4.2],[45.8,43.8]]}}}' > out/pins2.json     # 2 pins, opposite corners, offset
python3 build_mold.py out/turn.npz out --scale $S --board-x 50 --board-y 50 --thickness 20 --ybase 39.7 \
        --base-band 3 --pins-from out/pins2.json --pin-d 4.1 --pin-depth 10.2 --feeder-d 8.8 13.8
python3 cam.py out A --material graphite && python3 cam.py out B --material graphite
python3 pin_test.py out/pin_test.nc --layout out/layout.json --half A --pin 0
```
The feeder (8.8 mm at the butt, 13.8 mm at the edge, 13 mm long) holds about 45% of the gun's volume, to feed shrinkage.
