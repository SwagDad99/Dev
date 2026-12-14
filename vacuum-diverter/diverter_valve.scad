// ============================================================
//  3-way rotary diverter valve for a 33 mm OD vacuum hose
//  1 inlet (top, from the Cyclone)  ->  2 outlets (Makera Air / hand hose)
//
//  Parts (set PART below, or use the pre-exported STLs):
//    "body"  - valve housing with the two outlet sockets
//    "rotor" - turning drum with an internal 90 deg elbow
//    "lid"   - top cap with the inlet socket (screws onto body)
//    "knob"  - handle that fits the rotor shaft under the body
//    "assembly" / "section" - preview only, do not print
// ============================================================

PART = "assembly";

/* ---------- hose socket ---------- */
hose_od          = 33.0;  // measured OD of hose over the ribs
socket_mouth_d   = 33.6;  // socket ID at the opening (hose slides in)
socket_bottom_d  = 32.4;  // socket ID at the bottom (ribs bite in as you screw)
socket_depth     = 30;    // how far the hose goes in
socket_wall      = 3;

// Optional internal thread to match the hose ribs.
// 0 = plain tapered socket (works with any rib spacing).
// Otherwise: the distance between rib crests on your hose, in mm.
thread_pitch     = 8;
thread_height    = 1.2;   // how far the thread ridge sticks in
thread_width     = 2.5;   // ridge width along the hose axis

/* ---------- airflow ---------- */
bore_d = 28;              // internal air path diameter

/* ---------- rotor / body ---------- */
rotor_r     = 38;         // rotor radius
rotor_h     = 58;         // rotor height (without top ring)
bend_r      = 26;         // elbow centre-line radius
port_z      = 22;         // outlet centre height above rotor bottom
clr         = 0.35;       // radial running clearance rotor <-> body
body_wall   = 4;
floor_t     = 5;
outlet_ang  = 45;         // outlets at +/- this angle (90 deg apart)

shaft_d     = 12;
shaft_flat  = 1.5;        // D-flat depth
shaft_len   = floor_t + 12;

ring_h      = 2.5;        // sealing ring on rotor top (enters lid recess)
ring_w      = 3;

lid_t       = 6;
flange_r    = 50;
flange_t    = 4;
screw_r     = 46.5;       // M3 screw circle
screw_pilot = 2.7;
screw_clear = 3.4;

peg_d       = 5;
peg_r       = 30;
groove_depth= 3;

/* ---------- wall mount plate (on the body, behind the outlets) ---------- */
mount_plate   = true;
plate_t       = 6;      // plate thickness
plate_gap     = 2;      // gap between lid edge and plate
plate_half_w  = 64;     // half width of plate
keyhole_y     = 50;     // keyholes at +/- this from centre
screw_shank   = 4.6;    // fits #8 / 4 mm wood screw
screw_head    = 9.5;
head_depth    = 3.2;

$fn = 96;

/* ---------- derived ---------- */
bore_r   = bore_d/2;
body_ir  = rotor_r + clr;
body_or  = body_ir + body_wall;
body_h   = floor_t + rotor_h + 0.6;           // inner height + floor
sock_or  = socket_mouth_d/2 + socket_wall;
port_zw  = floor_t + port_z;                   // outlet height in body coords
cone_h   = flange_r - body_or;

/* ============================================================ */

module socket_bore() {
    // tapered bore, mouth at z = socket_depth, bottom at z = 0
    cylinder(h = socket_depth + 0.01, d1 = socket_bottom_d, d2 = socket_mouth_d);
    // small lead-in chamfer
    translate([0,0,socket_depth-1.5]) cylinder(h = 1.6, d1 = socket_mouth_d, d2 = socket_mouth_d + 2);
}

module socket_thread() {
    // single-start internal helical ridge with a triangular profile.
    // A 2D polar wedge is twisted: its angular width becomes the ridge's axial width.
    if (thread_pitch > 0) {
        turns = socket_depth / thread_pitch;
        r  = socket_mouth_d/2;
        A  = thread_width / thread_pitch * 360;   // wedge angle = axial width
        n  = 16;
        inner = [for (i = [0:n]) let(a = A*i/n, d = thread_height*(1 - abs(2*i/n - 1)))
                    [(r - 0.2 - d)*cos(a), (r - 0.2 - d)*sin(a)]];
        outer = [for (i = [n:-1:0]) let(a = A*i/n) [(r + 0.5)*cos(a), (r + 0.5)*sin(a)]];
        intersection() {
            cylinder(h = socket_depth - 1.5, d = socket_mouth_d + 1);
            linear_extrude(height = socket_depth, twist = -360*turns, slices = ceil(turns*64), convexity = 6)
                polygon(concat(inner, outer));
        }
    }
}

// short ring for test-fitting the hose before printing the full valve
module test_ring() {
    difference() {
        cylinder(h = socket_depth + 2, r = sock_or);
        translate([0,0,2]) socket_bore();
        translate([0,0,-1]) cylinder(h = 5, r = bore_r);
    }
    translate([0,0,2]) socket_thread();
}

// a socket tube pointing along +Z, base at z = 0, total length L
module socket_tube(L) {
    difference() {
        cylinder(h = L, r = sock_or);
        translate([0,0,L - socket_depth]) socket_bore();
        translate([0,0,-1]) cylinder(h = L, r = bore_r);
    }
    translate([0,0,L - socket_depth]) socket_thread();
}

/* ---------------- BODY ---------------- */
module outlet_dirs() {
    for (a = [outlet_ang, -outlet_ang]) rotate([0,0,a]) children();
}

module groove() {
    step = 5;
    for (a = [180-outlet_ang : step : 180+outlet_ang - step])
        hull() {
            rotate([0,0,a])      translate([peg_r,0,0]) cylinder(h = groove_depth+1, d = peg_d + 0.8, $fn = 24);
            rotate([0,0,a+step]) translate([peg_r,0,0]) cylinder(h = groove_depth+1, d = peg_d + 0.8, $fn = 24);
        }
}

module body() {
    sock_len = socket_depth + 6;
    difference() {
        union() {
            cylinder(h = body_h, r = body_or);
            // flange with 45 deg underside (prints without support)
            translate([0,0,body_h - flange_t - cone_h]) cylinder(h = cone_h, r1 = body_or, r2 = flange_r);
            translate([0,0,body_h - flange_t]) cylinder(h = flange_t, r = flange_r);
            // outlet socket tubes
            outlet_dirs() translate([body_or - 3, 0, port_zw]) rotate([0,90,0])
                difference() {
                    cylinder(h = sock_len + 3, r = sock_or);
                    translate([0,0,-1]) cylinder(h = sock_len + 5, r = bore_r);
                }
        }
        // rotor cavity
        translate([0,0,floor_t]) cylinder(h = body_h, r = body_ir);
        // outlet passages through the wall
        outlet_dirs() translate([0,0,port_zw]) rotate([0,90,0]) cylinder(h = body_or + 5, r = bore_r);
        // socket bores
        outlet_dirs() translate([body_or + sock_len - socket_depth, 0, port_zw]) rotate([0,90,0]) socket_bore();
        // shaft hole
        translate([0,0,-1]) cylinder(h = floor_t + 2, d = shaft_d + 0.6);
        // stop groove in floor
        translate([0,0,floor_t - groove_depth]) groove();
        // outlet labels engraved on the outer side of each outlet tube
        // (text is pre-rotated 180 deg so it reads upright when wall-mounted, lid down)
        for (l = [[-outlet_ang, "AIR", -1], [outlet_ang, "HAND", 1]])
            rotate([0,0,l[0]]) translate([body_or + 16, l[2]*(sock_or - 0.7), port_zw])
                rotate(l[2] > 0 ? [90,0,180] : [90,0,0]) linear_extrude(3)
                    rotate([0,0,180]) text(l[1], size = 6, halign = "center", valign = "center",
                                           font = "Liberation Sans:style=Bold");
        // lid screw pilots
        for (a = [0,90,180,270]) rotate([0,0,a]) translate([screw_r,0,body_h - 8]) cylinder(h = 9, d = screw_pilot, $fn = 24);
    }
    if (mount_plate) mount_plate();
    // thread ridges in outlet sockets
    outlet_dirs() translate([body_or + sock_len - socket_depth, 0, port_zw]) rotate([0,90,0]) socket_thread();
}

/* ---------------- MOUNT PLATE ---------------- */
// Plate sits at -X (opposite the outlets, which point +/-45 deg from +X).
// When hung, the lid/inlet points DOWN, so "up" on the wall is toward body z = 0.
module keyhole(zbig, zsmall) {
    // big hole for the screw head, slot running toward z = 0 (= up on the wall)
    translate([-1,0,zbig]) rotate([0,90,0]) cylinder(h = plate_t + 2, d = screw_head + 0.6, $fn = 32);
    hull() for (z = [zbig, zsmall]) translate([-1,0,z]) rotate([0,90,0]) cylinder(h = plate_t + 2, d = screw_shank, $fn = 24);
    // head channel on the front (room side) of the plate
    hull() for (z = [zbig, zsmall]) translate([plate_t - head_depth, 0, z]) rotate([0,90,0]) cylinder(h = head_depth + 1, d = screw_head + 0.6, $fn = 32);
}
module mount_plate() {
    px = -(flange_r + plate_gap + plate_t);      // back face (against wall)
    difference() {
        union() {
            translate([px, -plate_half_w, 0]) cube([plate_t, 2*plate_half_w, body_h]);
            // web tying plate to the body
            translate([px, -24, 0]) cube([px*-1 - body_ir + 9, 48, body_h - flange_t - cone_h]);
            translate([px, -24, 0]) cube([plate_t + plate_gap + 1, 48, body_h]);
        }
        translate([0,0,floor_t]) cylinder(h = body_h, r = body_ir);   // keep rotor cavity clear
        for (y = [-keyhole_y, keyhole_y]) translate([px, y, 0]) keyhole(body_h - 16, 14);
        translate([0,0,floor_t - groove_depth]) groove();               // keep stop groove clear
        translate([0,0,-1]) cylinder(h = floor_t + 2, d = shaft_d + 0.6);
    }
}

/* ---------------- ROTOR ---------------- */
module elbow_path() {
    // vertical leg: from top down to start of bend
    translate([0,0,port_z + bend_r]) cylinder(h = rotor_h, r = bore_r);
    // 90 deg bend in the XZ plane
    translate([bend_r, 0, port_z + bend_r]) rotate([0,180,0]) rotate([90,0,0])
        rotate_extrude(angle = 90, $fn = 96) translate([bend_r,0]) circle(r = bore_r);
    // horizontal leg out through the side (+X)
    translate([bend_r, 0, port_z]) rotate([0,90,0]) cylinder(h = rotor_r, r = bore_r);
}

module d_shaft(d, flat, h) {
    difference() {
        cylinder(h = h, d = d);
        translate([-d, -d - (d/2 - flat), -1]) cube([2*d, d, h + 2]);
    }
}

module rotor() {
    difference() {
        union() {
            cylinder(h = rotor_h, r = rotor_r);
            // sealing ring on top
            translate([0,0,rotor_h]) difference() {
                cylinder(h = ring_h, r = bore_r + ring_w);
                translate([0,0,-1]) cylinder(h = ring_h + 2, r = bore_r);
            }
            // drive shaft (D-profile) down through the floor
            translate([0,0,-shaft_len]) d_shaft(shaft_d, shaft_flat, shaft_len + 0.01);
            // stop peg, opposite the outlet
            rotate([0,0,180]) translate([peg_r,0,-groove_depth + 0.5]) cylinder(h = groove_depth, d = peg_d, $fn = 24);
        }
        elbow_path();
        // screw pilot for knob retaining screw
        translate([0,0,-shaft_len - 1]) cylinder(h = 13, d = screw_pilot, $fn = 24);
        // arrow on top face showing which way the air goes
        translate([0,0,rotor_h - 0.8]) linear_extrude(1)
            translate([bore_r + ring_w + 3, 0]) polygon([[0,-4],[10,0],[0,4]]);
    }
}

/* ---------------- LID ---------------- */
module lid() {
    sock_len = socket_depth + 4;
    difference() {
        union() {
            cylinder(h = lid_t, r = flange_r);
            translate([0,0,lid_t - 0.01]) socket_tube(sock_len);
        }
        translate([0,0,-1]) cylinder(h = lid_t + 2, r = bore_r);
        // recess for rotor sealing ring
        translate([0,0,-1]) difference() {
            cylinder(h = ring_h + 1 + 0.3, r = bore_r + ring_w + 0.35);
            translate([0,0,-1]) cylinder(h = ring_h + 3, r = bore_r - 0.01);
        }
        for (a = [0,90,180,270]) rotate([0,0,a]) translate([screw_r,0,-1]) {
            cylinder(h = lid_t + 2, d = screw_clear, $fn = 24);
            translate([0,0,lid_t + 1 - 2.2]) cylinder(h = 3, d = 6.2, $fn = 24); // head recess
        }
    }
}

/* ---------------- KNOB ---------------- */
knob_d = 44; knob_h = 16;
module knob() {
    difference() {
        union() {
            cylinder(h = knob_h, d = knob_d);
            // pointer: shows the direction the air is going
            hull() {
                cylinder(h = knob_h, d = 14);
                translate([knob_d/2 + 8, 0, 0]) cylinder(h = knob_h, d = 4, $fn = 24);
            }
        }
        // grip scallops
        for (a = [30:30:330]) rotate([0,0,a]) translate([knob_d/2 + 2.5, 0, -1]) cylinder(h = knob_h + 2, r = 4.5, $fn = 32);
        // D socket for shaft (shaft enters from top, z = knob_h)
        translate([0,0,knob_h - 12]) d_hole();
        // set screw (M3) through the side, pressing on the shaft's flat (-Y side)
        translate([0, 0, knob_h - 6]) rotate([90,0,0]) cylinder(h = knob_d, d = screw_pilot, $fn = 24);
        // screw from below
        translate([0,0,-1]) cylinder(h = knob_h, d = screw_clear, $fn = 24);
        translate([0,0,-1]) cylinder(h = 3, d = 7, $fn = 24);
    }
}
// Knob hole is sized to the shaft AS PRINTED (measured), not the nominal shaft.
knob_shaft_round = 10.6;   // measured across the round part
knob_shaft_flat  = 9.7;    // measured from the flat to the opposite round side
knob_fit         = 0.25;   // total clearance on the diameter
module d_hole() {
    flat_from_centre = knob_shaft_flat - knob_shaft_round/2 + knob_fit/2;
    difference() {
        cylinder(h = 13, d = knob_shaft_round + knob_fit);
        translate([-shaft_d, -shaft_d - flat_from_centre, -1]) cube([2*shaft_d, shaft_d, 15]);
    }
}

/* ---------------- OUTPUT ---------------- */
module assembly(cut = false) {
    difference() {
        union() {
            color("SteelBlue", 0.9) body();
            color("Orange") translate([0,0,floor_t]) rotate([0,0,outlet_ang]) rotor();
            color("LightGray", 0.9) translate([0,0,body_h]) lid();
            color("DimGray") translate([0,0,-knob_h - 0.2]) rotate([0,0,outlet_ang]) knob();
        }
        if (cut) rotate([0,0,outlet_ang]) translate([-200, 0, -100]) cube([400, 200, 400]);
    }
}

// preview as hung on the wall: lid down, wall = translucent panel
module mounted_view() {
    px = -(flange_r + plate_gap + plate_t);
    rotate([0,180,0]) {           // flip: lid down
        assembly();
        %translate([px - 3, -150, -120]) cube([3, 300, 260]);
    }
}
if (PART == "mounted")  mounted_view();
if (PART == "body")     body();
if (PART == "rotor")    rotor();
if (PART == "lid")      lid();
if (PART == "knob")     knob();
if (PART == "test")     test_ring();
if (PART == "assembly") assembly();
if (PART == "section")  assembly(true);
