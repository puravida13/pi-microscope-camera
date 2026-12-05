// Bore fit test rings for the camera-adapter collar.
// Print with the SAME slicer settings you'll use for the collar, then slide each
// ring over your 0.5X adapter body. Use the smallest one that slides on with a
// little play, and set adapter_d + clamp_clear in pi_adapter_clamp.scad to match.
//
// Each ring is marked with notches on its outer edge: 1 notch = first bore, etc.
// (Printed text this small is not legible with a 0.4 mm nozzle.)
bores  = [27.9, 28.1, 28.3, 28.5];
height = 6;
wall   = 3;
$fn    = 120;
for (i = [0:len(bores)-1]) {
    b = bores[i];
    translate([i * (b + 2*wall + 6), 0, 0])
        difference() {
            cylinder(d = b + 2*wall, h = height);
            translate([0, 0, -1]) cylinder(d = b, h = height + 2);
            // i+1 vertical notches cut into the outer wall, 12 degrees apart
            for (n = [0:i])
                rotate([0, 0, 90 + (n - i/2) * 12])
                    translate([b/2 + wall - 0.8, -0.6, -1]) cube([2, 1.2, height + 2]);
        }
}
