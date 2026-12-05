// Microscope screen mount
// Back plate for a Waveshare 7" HDMI LCD (C) that:
//   - bolts to the display's 4 corner tabs, behind a printed front frame
//   - can carry a Raspberry Pi on M2.5 standoffs (off by default: in this build the
//     Pi rides on the camera adapter instead - see pi_adapter_clamp.scad)
//   - has a closed-top socket that drops onto the microscope stand's vertical pole
//     (sized for a 31.85 mm pole; change pole_d for yours)
//
// Coordinates: X = across the screen, Y = up the screen,
//              Z = out the back (display side is Z <= 0).
// Print it front-face-down (flat side on the bed). No supports needed:
// the pole bore is a teardrop so its top bridges cleanly.

/* ===================== DISPLAY / FRAME ===================== */
// Corner-hole spacing of the display's mounting tabs (centre to centre).
hole_dx = 157.0;     // Waveshare 7" HDMI LCD (C) tab holes; slotted, so +/-1 mm is fine
hole_slot = 2.0;     // corner holes are slots this much longer side-to-side,
                     // so +/-1 mm of error in hole_dx still fits
hole_dy = 114.25;   // Waveshare 7" HDMI LCD (C), measured with calipers

// The plate sits inside the back rim of the printed front frame used in this
// build (rim opening 176 x 125 mm), and that frame's centre sits 2 mm to the
// right of the hole pattern. Adjust these for your frame, or make them large
// if you're not using one.
frame_inner_w   = 176;
frame_inner_h   = 125;
frame_offset_x  = 2;
frame_clearance = 1.0;  // gap left to the rim on each side

// Corner screws. The frame's holes are 2.5 mm, so check what you have:
// "M3" or "M2.5" (sets clearance hole and nut pocket)
screw = "M3";
screw_d   = screw == "M3" ? 3.4 : 2.9;
nut_af    = screw == "M3" ? 5.5 : 5.0;
nut_depth = screw == "M3" ? 2.6 : 2.2;
use_nut_traps = true; // false = plain hole to self-tap into the plastic

// Loose spacers that go between the display tabs and the plate so the plate
// clears the parts and ribbon connector on the back of the display board.
// They print as 4 separate rings next to the plate (keeps the plate flat).
boss_h = 3;
print_spacers = true;

/* ===================== POLE SOCKET ===================== */
pole_d        = 31.85; // measured pole OD
pole_clear    = 0.45;  // diametral clearance (raise if too tight)
socket_len    = 40;    // how far the socket slides down the pole
socket_wall   = 3.5;
tilt          = 10;    // screen leans back this many degrees (0 = vertical)
lock_screw_d  = 5.3;   // M5 thumbscrew clearance
lock_nut_af   = 8.0;   // M5 nut across flats
lock_nut_h    = 4.2;

/* ===================== PLATE ===================== */
plate_t   = 4;    // plate thickness
bar_h     = 13;   // height of the top/bottom bars that reach the corner holes
col_w     = 72;   // width of the centre column
corner_r  = 5;    // outline rounding

/* ===================== RASPBERRY PI ===================== */
// The Pi now lives on the camera adapter (pi_adapter_clamp.scad), so the
// standoffs are switched off here. Set true to put them back on this plate.
include_pi_standoffs = false;

// Pi sits landscape on the upper part of the column, USB/Ethernet end to
// the right, micro-HDMI/USB-C edge on top. Camera ribbon exits upward.
pi_hole_dx  = 58;
pi_hole_dy  = 49;
pi_cx       = 0;      // centre of the Pi's 4 holes, X
pi_cy       = hole_dy/2 - 28 - 4;  // centre of the Pi's 4 holes, Y
standoff_h  = 8;      // gap under the Pi board
standoff_d  = 6.5;
pi_screw_d  = 2.3;    // tap size for M2.5 into plastic (use ~3.6 for heat-set inserts)

$fn = 64;
eps = 0.01;

/* ===================== derived ===================== */
bore_r   = (pole_d + pole_clear) / 2;
tube_r   = bore_r + socket_wall;
// socket sits on the lower part of the plate, just under the Pi footprint
socket_top_y = pi_cy - pi_hole_dy/2 - 3.5 - 8;
socket_z     = plate_t + tube_r;   // tube axis distance behind plate front

corners = [[ hole_dx/2,  hole_dy/2], [-hole_dx/2,  hole_dy/2],
           [ hole_dx/2, -hole_dy/2], [-hole_dx/2, -hole_dy/2]];
pi_holes = [for (sx=[-1,1], sy=[-1,1]) [pi_cx + sx*pi_hole_dx/2, pi_cy + sy*pi_hole_dy/2]];

/* ===================== 2D outline ===================== */
module outline2d() {
    intersection() {
        outline_raw();
        // stay inside the frame's back rim
        translate([frame_offset_x, 0])
            square([frame_inner_w - 2*frame_clearance,
                    frame_inner_h - 2*frame_clearance], center=true);
    }
}

module outline_raw() {
    offset(r=corner_r) offset(delta=-corner_r) union() {
        // top and bottom bars
        for (y=[-hole_dy/2, hole_dy/2])
            translate([-(hole_dx/2 + bar_h/2), y - bar_h/2])
                square([hole_dx + bar_h, bar_h]);
        // centre column
        translate([-col_w/2, -hole_dy/2]) square([col_w, hole_dy]);
    }
}

/* ===================== pole socket ===================== */
// Places children in the socket's frame: origin at the top-centre of the bore,
// tube running down -Y, tilted so the pole stays vertical when the screen leans back.
module socket_frame() {
    translate([0, socket_top_y, socket_z]) rotate([-tilt, 0, 0]) children();
}

// teardrop cross-section so the top of the bore prints without supports
// (point clipped flat so it stays inside the tube wall)
module teardrop2d(r) {
    intersection() {
        union() {
            circle(r=r);
            rotate(45) square([r, r]);
        }
        translate([-2*r, -2*r]) square([4*r, 3*r + 1.5]);
    }
}

module tube_solid() {
    socket_frame()
        translate([0, eps, 0]) rotate([90, 0, 0])
            cylinder(r=tube_r, h=socket_len + socket_wall);
}

module bore() {
    socket_frame()
        translate([0, -socket_wall, 0]) rotate([90, 0, 0])
            translate([0, 0, 0])
                linear_extrude(socket_len + 50)
                    teardrop2d(bore_r);
}

lock_boss_h = 7;   // extra material on the tube for the captive M5 nut
lock_nut_z0 = 0.4; // nut pocket starts this far above the tube's outer surface

module lock_boss() {
    socket_frame()
        translate([0, -socket_wall - socket_len/2, 0])
            cylinder(d=lock_nut_af + 8, h=tube_r + lock_boss_h);
}

module lock_screw() {
    // Screw goes straight down through the boss into the bore.
    // The M5 nut slides in from the side (+X) and is trapped under a roof,
    // so tightening the screw against the pole can't pull the nut out.
    socket_frame()
        translate([0, -socket_wall - socket_len/2, 0]) {
            cylinder(d=lock_screw_d, h=tube_r + lock_boss_h + 5);
            translate([0, 0, tube_r + lock_nut_z0])
                hull() {
                    cylinder(d=lock_nut_af / cos(30) + 0.3, h=lock_nut_h + 0.3, $fn=6);
                    translate([20, 0, 0])
                        cylinder(d=lock_nut_af / cos(30) + 0.3, h=lock_nut_h + 0.3, $fn=6);
                }
        }
}

// solid web joining the tube to the plate
module socket_web() {
    hull() {
        intersection() {
            translate([-tube_r, -hole_dy/2 - 20, 0])
                cube([2*tube_r, socket_top_y + hole_dy/2 + 20, plate_t]);
            linear_extrude(plate_t) outline2d();
        }
        tube_solid();
    }
}

/* ===================== assembly ===================== */
module mount() {
    difference() {
        union() {
            linear_extrude(plate_t) outline2d();
            // Pi standoffs on the back
            if (include_pi_standoffs)
                for (p = pi_holes) translate([p[0], p[1], plate_t - eps])
                    cylinder(d=standoff_d, h=standoff_h + eps);
            socket_web();
            lock_boss();
        }
        // corner screw holes + nut pockets on the back face
        for (c = corners) translate([c[0], c[1], 0]) {
            hull() for (sx = [-hole_slot/2, hole_slot/2]) translate([sx, 0, -boss_h - 1])
                cylinder(d=use_nut_traps ? screw_d : screw_d - 0.6, h=plate_t + boss_h + 2);
            if (use_nut_traps)
                hull() for (sx = [-hole_slot/2, hole_slot/2])
                    translate([sx, 0, plate_t - nut_depth])
                        rotate(30) cylinder(d=nut_af / cos(30) + 0.3, h=nut_depth + 1, $fn=6);
        }
        // Pi screw holes
        if (include_pi_standoffs)
            for (p = pi_holes) translate([p[0], p[1], plate_t - 2])
                cylinder(d=pi_screw_d, h=standoff_h + 3);
        bore();
        lock_screw();
        // keep the front face perfectly flat (nothing below Z=0 except bosses)
        translate([-500, -500, -100]) cube([1000, 1000, 100]);
    }
}

module spacers() {
    for (i = [0:3])
        translate([-30 + i*20, -hole_dy/2 - 25, 0])
            difference() {
                cylinder(d=8, h=boss_h);
                translate([0, 0, -1]) cylinder(d=screw_d, h=boss_h + 2);
            }
}

mount();
if (print_spacers && boss_h > 0) spacers();

// Uncomment to check the Pi 4 board footprint (85 x 56 mm) against the plate:
// %translate([pi_cx - pi_hole_dx/2 - 3.5, pi_cy - 28, plate_t + standoff_h])
//     cube([85, 56, 1.6]);
