// Skycar dash dock — parametric OpenSCAD source
// Units: millimetres. Designed for FDM in PETG or ASA.
//
// Default phone class: iPhone 18 Pro, bare (no case), landscape.
// Overall envelope from Apple public tech specs: 150.0 × 71.9 × 8.75 mm.
// Camera window is deliberately oversized; do not treat it as a copy of
// Apple's accessory drawing.
//
// Print one part at a time:
//   openscad -D 'part="cradle"' -o cradle.stl skycar_mount.scad
//   openscad -D 'part="latch"'  -o latch.stl  skycar_mount.scad
//   openscad -D 'part="arm"'    -o arm.stl    skycar_mount.scad
//   openscad -D 'part="base"'   -o base.stl   skycar_mount.scad
//   openscad -D 'part="gauge"'   -o gauge.stl   skycar_mount.scad
//   openscad -D 'part="latches"' -o latches.stl skycar_mount.scad

part = "assembly"; // cradle | latch | latches | arm | base | gauge | assembly

/* [Phone class — iPhone 18 Pro bare] */
phone_w = 71.85;          // portrait width → landscape height
phone_h = 150.01;         // portrait height → landscape width
phone_t = 8.75;
corner_r = 8.46;
camera_stack = 4.89;      // plateau + lens glass above back glass
xy_clearance = 0.55;      // per side; raise toward 1.2 for a thin case
z_clearance = 0.45;

/* [Cradle] */
wall = 3.2;
back_wall = 3.2;
bottom_lip = 1.8;
cable_slot_w = 16.5;
cable_slot_h = 11.0;
camera_win_w = 48.0;
camera_win_h = 32.0;
camera_win_from_end = 5.5;
vent_w = 3.0;
vent_h = 12.0;

/* [17 mm ball joint] */
ball_d = 16.8;            // sand to fit a commodity 17 mm socket if needed
stem_d = 9.5;
stem_h = 11.0;
socket_clear = 0.45;
pinch_d = 4.3;            // M4
nut_af = 7.2;

/* [Dash base] */
base_w = 64;
base_d = 50;
base_t = 4.2;
adhesive_recess = 1.1;

$fn = 48;
eps = 0.06;

inner_x = phone_h + 2 * xy_clearance;
inner_y = phone_w + 2 * xy_clearance;
inner_z = phone_t + camera_stack + z_clearance;
outer_x = inner_x + 2 * wall;
outer_y = inner_y + 2 * wall;
outer_z = back_wall + inner_z;

module rounded_box(x, y, z, r) {
    hull() {
        for (dx = [r, x - r], dy = [r, y - r])
            translate([dx, dy, 0])
                cylinder(h = z, r = r);
    }
}

module ball_on_stem() {
    cylinder(h = stem_h + eps, d = stem_d);
    translate([0, 0, stem_h])
        sphere(d = ball_d);
}

module pinch_hardware(length, z) {
    rotate([0, 90, 0])
        cylinder(h = length, d = pinch_d, center = true);
    translate([length / 2 - 3.2, 0, z])
        rotate([0, 90, 0])
            cylinder(h = 3.4, d = nut_af / cos(30), $fn = 6, center = true);
}

module socket_cup(axis = "z") {
    // Split cup that snaps over a 17 mm-class ball and locks with M4.
    cup_od = ball_d + 2 * 4.0;
    cup_h = ball_d * 0.78;
    sock = ball_d + socket_clear;
    module cup() {
        difference() {
            cylinder(h = cup_h, d = cup_od);
            translate([0, 0, cup_h - sock / 2 + 0.6])
                sphere(d = sock);
            // Entry throat, slightly under ball diameter so the ball snaps in.
            translate([0, 0, cup_h - 2.2])
                cylinder(h = 3.0, d = ball_d - 1.1);
            // Split only the front half so the cup stays one printable piece.
            translate([-0.7, -cup_od / 2 - eps, -eps])
                cube([1.4, cup_od / 2 + 1.2, cup_h + 2 * eps]);
            translate([0, 0, cup_h * 0.42])
                pinch_hardware(cup_od + 2, 0);
        }
    }
    if (axis == "z") cup();
    else if (axis == "-z") rotate([180, 0, 0]) cup();
    else if (axis == "x") rotate([0, 90, 0]) cup();
}

module cradle() {
    difference() {
        union() {
            rounded_box(outer_x, outer_y, outer_z, corner_r + 1.4);
            // Ball stem on the back, biased to the cable end so the
            // camera window stays clear.
            translate([outer_x * 0.64, outer_y * 0.50, 0]) {
                translate([0, 0, -stem_h])
                    cylinder(h = stem_h + eps, d = stem_d);
                translate([0, 0, -stem_h])
                    sphere(d = ball_d);
            }
        }
        // Phone pocket, open toward the driver (+Z).
        translate([wall, wall, back_wall])
            rounded_box(inner_x, inner_y, inner_z + 12, max(corner_r - 1.0, 2));
        // Rear camera window, camera-end is −X.
        translate([
            wall + xy_clearance + camera_win_from_end,
            (outer_y - camera_win_h) / 2,
            -eps
        ])
            cube([camera_win_w, camera_win_h, back_wall + 2 * eps]);
        // USB-C slot through the +X short edge and the front lip line.
        translate([
            outer_x - wall - 1.0,
            (outer_y - cable_slot_w) / 2,
            back_wall + 0.8
        ])
            cube([wall + 3.0, cable_slot_w, cable_slot_h + 1.5]);
        // Side vents so the phone is not enclosed.
        for (i = [0 : 4]) {
            x = wall + 18 + i * 24;
            translate([x, -eps, back_wall + 3])
                cube([vent_w, wall + 2 * eps, vent_h]);
            translate([x, outer_y - wall - eps, back_wall + 3])
                cube([vent_w, wall + 2 * eps, vent_h]);
        }
        // Latch pockets on the top long edge.
        for (x = [outer_x * 0.30, outer_x * 0.62])
            translate([x, outer_y - wall - eps, outer_z - 7.5])
                cube([18, wall + 2 * eps, 8]);
        // Front lead-in chamfer.
        translate([wall - 0.8, wall - 0.8, outer_z - 1.1])
            rounded_box(inner_x + 1.6, inner_y + 1.6, 2.0, corner_r);
    }

    // Bottom retention lip: phone slides down under this lip.
    translate([wall + 10, wall - 0.15, outer_z - 2.4])
        cube([inner_x - 20, bottom_lip + 0.15, 2.4]);

    // Short corner captures on the camera end.
    translate([wall - 0.15, wall + 8, outer_z - 2.4])
        cube([bottom_lip + 0.15, 16, 2.4]);
    translate([wall - 0.15, outer_y - wall - 24, outer_z - 2.4])
        cube([bottom_lip + 0.15, 16, 2.4]);

    // Cable-end strain-relief hook below the USB-C slot.
    translate([outer_x - 1.2, outer_y / 2 - 7, 0.6])
        cube([6.5, 3.0, 5.5]);
    translate([outer_x - 1.2, outer_y / 2 + 4, 0.6])
        cube([6.5, 3.0, 5.5]);
}

module latch() {
    // Print two in PETG. Slide the tongue into a top pocket, flex the
    // finger down over the phone, release to lock. Lift to remove.
    tongue_w = 16.4;
    tongue_l = 8.0;
    finger_l = 16.0;
    t = 1.7;
    union() {
        cube([tongue_w, tongue_l, 3.0]);
        translate([1.2, tongue_l - eps, 0])
            cube([tongue_w - 2.4, finger_l, t]);
        translate([1.2, tongue_l + finger_l - 3.2, 0])
            cube([tongue_w - 2.4, 3.2, 3.6]);
        translate([3.5, tongue_l + 2, t])
            cube([tongue_w - 7, 5, 2.0]);
    }
}

module arm() {
    // Two opposed cups joined by a neck: one takes the cradle ball,
    // one takes the base ball. Print with the neck vertical.
    cup_h = ball_d * 0.78;
    gap = 10.0;
    socket_cup("-z");
    translate([0, 0, -eps])
        cylinder(h = gap + 2 * eps, d = 12);
    translate([0, 0, gap])
        socket_cup("z");
}

module base() {
    difference() {
        union() {
            rounded_box(base_w, base_d, base_t, 6);
            translate([base_w / 2, base_d / 2, base_t - eps])
                ball_on_stem();
        }
        translate([7, 7, -eps])
            cube([base_w - 14, base_d - 14, adhesive_recess + eps]);
        // Zip-tie / cable slot at the rear edge.
        translate([base_w / 2 - 4, -eps, -eps])
            cube([8, 6, base_t + 2 * eps]);
    }
}

module gauge() {
    difference() {
        rounded_box(inner_x + 8, inner_y + 8, 8, 4);
        translate([4, 4, 2.0])
            rounded_box(inner_x, inner_y, 8, max(corner_r - 1.0, 2));
    }
}

module assembly() {
    color("SteelBlue") cradle();
    color("DarkOrange")
        for (x = [outer_x * 0.30, outer_x * 0.62])
            translate([x + 0.8, outer_y - 1.5, outer_z - 6.2])
                rotate([90, 0, 0])
                    latch();
    color("DimGray")
        translate([outer_x * 0.64, outer_y * 0.50, -stem_h - ball_d * 0.78 - 2])
            arm();
    color("SlateGray")
        translate([
            outer_x * 0.64 - base_w / 2,
            outer_y * 0.50 - base_d / 2,
            -stem_h - ball_d * 0.78 - 2 - 10 - ball_d * 0.78 - stem_h - base_t
        ])
            base();
}

module latches() {
    latch();
    translate([22, 0, 0]) latch();
}

if (part == "cradle") cradle();
else if (part == "latch") latch();
else if (part == "latches") latches();
else if (part == "arm") arm();
else if (part == "base") base();
else if (part == "gauge") gauge();
else assembly();
