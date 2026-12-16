// ============================================================
//  Hose coupling: joins two pieces of the 33 mm ribbed hose
//  Two threaded sockets back to back (same 8 mm thread as the diverter)
//  Print standing up. No supports.
// ============================================================
use <diverter_valve.scad>   // socket_bore() and socket_thread()

hose_mouth_d    = 33.6;
socket_bottom_d = 32.4;
hose_depth      = 30;
wall            = 3;
bore_d          = 28;
neck_h          = 3;     // ring between the two hoses (they butt against it)

$fn = 120;

cone_h  = (socket_bottom_d - bore_d)/2;   // 45 deg underside, prints without support
outer_r = hose_mouth_d/2 + wall;
total_h = 2*hose_depth + neck_h;

module coupling() {
    difference() {
        cylinder(h = total_h, r = outer_r);
        cylinder(h = total_h + 1, d = bore_d);
        // lower socket: mouth at the bottom (rotated, not mirrored, so the thread hand stays the same)
        translate([0,0,hose_depth]) rotate([180,0,0]) socket_bore();
        translate([0,0,hose_depth - 0.01]) cylinder(h = cone_h, d1 = socket_bottom_d, d2 = bore_d);
        // upper socket: mouth at the top
        translate([0,0,hose_depth + neck_h]) socket_bore();
    }
    translate([0,0,hose_depth]) rotate([180,0,0]) socket_thread();
    translate([0,0,hose_depth + neck_h]) socket_thread();
}

coupling();
