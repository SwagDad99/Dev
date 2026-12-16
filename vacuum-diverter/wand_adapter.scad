// ============================================================
//  Hose -> handheld vacuum wand adapter
//  Small end : threaded socket for the 33 mm ribbed hose (same thread as the diverter)
//  Large end : socket the 35.7 mm (OD) wand pushes into
//  Print with the WAND end down. No supports.
// ============================================================
use <diverter_valve.scad>   // socket_bore() and socket_thread(): same 8 mm thread as the diverter

/* wand end */
wand_od        = 35.7;   // measured outside of wand
wand_mouth_d   = 36.1;   // socket ID at the opening
wand_bottom_d  = 35.6;   // socket ID at the bottom: slight taper so the wand wedges snugly
wand_depth     = 20;     // how far the wand goes in
wall           = 3;

/* hose end (must match diverter_valve.scad) */
hose_mouth_d   = 33.6;
hose_depth     = 30;

bore_d         = 28;     // air path between the two sockets
neck_h         = 2;      // solid ring between the sockets

$fn = 120;

stop_h   = (wand_bottom_d - bore_d)/2;        // 45 deg cone: wand stop, prints without support
wand_or  = wand_mouth_d/2 + wall;
hose_or  = hose_mouth_d/2 + wall;
hose_z   = wand_depth + stop_h + neck_h;      // where the hose socket starts
total_h  = hose_z + hose_depth;

module adapter() {
    difference() {
        union() {
            cylinder(h = wand_depth + stop_h, r = wand_or);
            translate([0,0,wand_depth + stop_h - 0.01])
                cylinder(h = wand_or - hose_or + 0.01, r1 = wand_or, r2 = hose_or);
            cylinder(h = total_h, r = hose_or);
        }
        // wand socket (slightly tapered) with lead-in chamfer
        translate([0,0,-0.01]) cylinder(h = wand_depth + 0.02, d1 = wand_mouth_d, d2 = wand_bottom_d);
        translate([0,0,-0.01]) cylinder(h = 1.5, d1 = wand_mouth_d + 2, d2 = wand_mouth_d);
        // 45 deg stop the wand seats against
        translate([0,0,wand_depth]) cylinder(h = stop_h + 0.01, d1 = wand_bottom_d, d2 = bore_d);
        // air path
        cylinder(h = total_h + 1, d = bore_d);
        // threaded hose socket
        translate([0,0,hose_z]) socket_bore();
    }
    translate([0,0,hose_z]) socket_thread();
}

adapter();
