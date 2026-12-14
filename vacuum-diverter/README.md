# Vacuum 3-way diverter valve (33 mm hose)

One inlet (top) and two outlets (AIR / HAND). Turn the knob underneath to send suction to one outlet or the other.
A drum inside the valve has a 28 mm elbow that lines up with one outlet at a time. A peg in a groove stops it exactly at each outlet.

![assembly](png/assembly.png) ![section](png/section.png)

## Parts (`stl/` or `3mf/`)
| Part  | Print orientation | Notes |
|-------|------------------|-------|
| body  | floor down       | Use supports inside the two side sockets only (or "support on build plate only") |
| rotor | as exported (shaft down, peg down) | Raise it on a brim or rotate 180° and support the shaft; the inner elbow prints without supports |
| lid   | flat face down   | No supports |
| knob  | flat face down   | No supports |

PETG or PLA, 3 walls, 15–20 % infill.

## Hardware
* 4 × M3×12 screws (lid to body). They cut their own thread in 2.7 mm holes.
* 1 × M3×12 screw + washer (knob to rotor shaft)

## Assembly
1. Drop the rotor into the body, with the shaft through the floor hole and the peg in the curved groove.
2. Push the knob onto the D-shaped shaft from below, with the pointer lined up with the arrow on the rotor top, and fix it with the screw.
3. Put the lid on (its recess fits over the ring on the rotor) and screw it down.
4. Screw the hoses into the sockets. Each socket has an internal thread with 8 mm pitch that matches the hose ribs. This was checked with the test ring in `test-fit/`.

## Adjusting (`diverter_valve.scad`, OpenSCAD)
* `socket_mouth_d` / `socket_bottom_d`: the socket taper. Make it smaller for a tighter grip, larger if the hose won't go in.
* `thread_pitch`: the hose rib spacing (8 mm). Set it to 0 for a plain tapered socket.
* `clr`: rotor clearance. Increase it if the rotor binds, decrease it for less leakage.
