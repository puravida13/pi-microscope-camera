// Raspberry Pi 5 holder that clamps onto the 0.5X C-mount camera adapter
// (Walfront 0.5X adapter: 27 mm body, 25 mm C-mount thread, 23.2 mm barrel).
//
// The clamp ring grips the 27 mm body of the adapter, just below the HQ camera.
// An arm carries a vertical plate beside the camera; the Pi bolts to the outside
// of that plate on M2.5 standoffs, components facing out (room for the Active Cooler).
// The 200 mm camera cable that comes with the HQ camera reaches easily.
//
// Print standing up exactly as modelled (clamp ring flat on the bed). No supports.
// Coordinates: Z = up the adapter axis, the Pi plate sits on the +X side.

/* ===================== STYLE ===================== */
// "collar": solid ring that slides over the adapter body (fit it BEFORE the
//           camera goes on) and is locked by two M3 screws in captive nuts.
//           Nothing flexes, so it's safe in PLA.  <-- default
// "clamp":  original split clamp with a pinch screw (better in PETG).
style = "collar";

/* ===================== ADAPTER ===================== */
// From the Walfront drawing: body 27 mm, thread 25 mm, barrel 23.1 mm,
// overall 76.28 mm. Body is roughly 47 mm long, so a 16 mm collar has room.
adapter_d   = 27.4;   // body diameter, measured with calipers
clamp_clear = style == "collar" ? 0.9 : 0.3;  // 28.3 mm bore: the test ring that fit
clamp_h     = style == "collar" ? 16 : 14;    // height of the ring
clamp_wall  = style == "collar" ? 6 : 4;      // collar wall holds the captive nuts
slit_w      = 2.0;    // (clamp style) gap the pinch screw closes

// Collar lock screws: two M3 screws on the side away from the Pi, 45 deg either
// side of centre. They push the adapter against the far wall, so it can't wobble
// even with clearance in the bore.
lock_angles  = [135, 225];
lock_screw_d = 3.4;
lock_nut_af  = 5.5;
lock_nut_h   = 2.6;

// Pinch screw: M3
pinch_screw_d = 3.4;
pinch_head_d  = 6.2;
pinch_nut_af  = 5.5;
pinch_nut_h   = 2.6;

/* ===================== PI PLATE ===================== */
plate_x   = 32;    // distance from adapter centre to the plate (clears the 38 mm camera board)
plate_t   = 5;
arm_w     = 22;    // width of the arm joining ring and plate

// Raspberry Pi 5 / 4 hole pattern (same on both): 58 x 49 mm, M2.5
pi_hole_long  = 58;   // along Y (horizontal)
pi_hole_short = 49;   // along Z (vertical)
pi_edge       = 3.5;  // hole centre to board edge
pi_board_z0   = 0;    // Pi board bottom edge height (0 = level with clamp bottom)
standoff_h    = 6;
standoff_d    = 6.5;
pi_screw_d    = 2.3;  // tap size for M2.5 into plastic (~3.6 for heat-set inserts)
plate_margin  = 5;    // plate material around the outer holes

$fn = 72;
eps = 0.01;

/* ===================== derived ===================== */
bore_r  = (adapter_d + clamp_clear) / 2;
ring_r  = bore_r + clamp_wall;
hole_z1 = pi_board_z0 + pi_edge;
hole_z2 = hole_z1 + pi_hole_short;
plate_w = pi_hole_long + 2*plate_margin;
plate_h = pi_hole_short + 2*pi_edge + 0;  // full board height (56 mm)
pi_holes = [for (y=[-pi_hole_long/2, pi_hole_long/2], z=[hole_z1, hole_z2]) [y, z]];

/* ===================== parts ===================== */
module ring() {
    cylinder(r=ring_r, h=clamp_h);
}

module pinch_ears() {
    if (style == "clamp")
    // block on the -X side, split by the slit
    translate([-(ring_r + 9), -(slit_w/2 + 6), 0])
        cube([10 + clamp_wall, slit_w + 12, clamp_h]);
}

module arm() {
    hull() {
        translate([bore_r, -arm_w/2, 0]) cube([eps, arm_w, clamp_h]);
        translate([plate_x, -arm_w/2, 0]) cube([plate_t, arm_w, clamp_h + 10]);
    }
}

module plate() {
    translate([plate_x, -plate_w/2, pi_board_z0])
        difference() {
            cube([plate_t, plate_w, plate_h]);
            // lightening / airflow window between the standoffs
            translate([-1, plate_margin + 8, pi_edge + 8])
                cube([plate_t + 2, pi_hole_long - 16, pi_hole_short - 16]);
        }
}

module standoffs() {
    for (h = pi_holes)
        translate([plate_x + plate_t - eps, h[0], h[1]])
            rotate([0, 90, 0]) cylinder(d=standoff_d, h=standoff_h + eps);
}

module collar_lock_cuts() {
    for (a = lock_angles) rotate([0, 0, a]) {
        // radial screw hole along +X (rotated into place)
        translate([0, 0, clamp_h/2]) rotate([0, 90, 0])
            cylinder(d=lock_screw_d, h=ring_r + 2);
        // drop-in nut slot from the top face, captured in the radial direction
        translate([bore_r + (clamp_wall - lock_nut_h - 0.3)/2,
                   -(lock_nut_af + 0.3)/2,
                   clamp_h/2 - (lock_nut_af / cos(30)) / 2 - 0.2])
            cube([lock_nut_h + 0.3, lock_nut_af + 0.3, clamp_h]);
    }
}

module cuts() {
    // adapter bore
    translate([0, 0, -1]) cylinder(r=bore_r, h=clamp_h + 2);
    if (style == "collar") collar_lock_cuts();
    if (style == "clamp") clamp_cuts();
    pi_hole_cuts();
}

module clamp_cuts() {
    // slit through the -X wall and the ears
    translate([-(ring_r + 10), -slit_w/2, -1]) cube([ring_r + 10 - bore_r + 1, slit_w, clamp_h + 2]);
    // pinch screw across the slit (along Y), head counterbore on -Y, nut pocket on +Y
    translate([-(ring_r + 4), 0, clamp_h/2]) rotate([90, 0, 0]) {
        translate([0, 0, -20]) cylinder(d=pinch_screw_d, h=40);
        translate([0, 0, slit_w/2 + 6 - 2.5]) cylinder(d=pinch_head_d, h=10);           // -Y side
        translate([0, 0, -(slit_w/2 + 6) - 10 + pinch_nut_h])
            rotate(30) cylinder(d=pinch_nut_af / cos(30) + 0.3, h=10, $fn=6);           // +Y side
    }
}

module pi_hole_cuts() {
    // Pi screw holes
    for (h = pi_holes)
        translate([plate_x - 1, h[0], h[1]])
            rotate([0, 90, 0]) cylinder(d=pi_screw_d, h=plate_t + standoff_h + 2);
}

module holder() {
    difference() {
        union() {
            ring();
            pinch_ears();
            arm();
            plate();
            standoffs();
        }
        cuts();
    }
}

holder();

// Ghosts for checking clearances (not printed):
// %translate([0, 0, -30]) cylinder(d=adapter_d, h=76);                     // adapter body
// %translate([-19, -19, clamp_h + 20]) cube([38, 38, 12]);                  // HQ camera board
// %translate([plate_x + plate_t + standoff_h, -pi_hole_long/2 - pi_edge, pi_board_z0])
//     cube([1.6, 85, 56]);                                                  // Pi board
