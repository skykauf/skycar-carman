// Skycar dash dock — parametric OpenSCAD source
// Units: millimetres. Designed for FDM in PETG or ASA.
//
// Default phone class: iPhone 16e, bare (no case), landscape.
// Envelope and camera layout from Apple's dimensional drawing dated 2025-03-17:
//   https://developer.apple.com/download/files/accessories/dimensional-drawings/iphone-16e.pdf
// Body 146.71 × 71.52 × 7.80 mm. Camera cover glass stands 1.68 mm proud of the back.
// The iPhone 18 Pro dock remains an option under hardware/options/iphone-18-pro/.
//
// Landscape, seen from the driver: camera end is −X, USB-C is +X.
// Portrait top becomes the camera end. Seen from the back, the single rear
// camera sits toward the top long edge. The rear mic and flash sit below it.
//
// Print one part at a time:
//   openscad -D 'part="cradle"' -o cradle.stl skycar_mount.scad
//   openscad -D 'part="latch"'  -o latch.stl  skycar_mount.scad
//   openscad -D 'part="arm"'    -o arm.stl    skycar_mount.scad
//   openscad -D 'part="base"'   -o base.stl   skycar_mount.scad
//   openscad -D 'part="gauge"'   -o gauge.stl   skycar_mount.scad
//   openscad -D 'part="latches"' -o latches.stl skycar_mount.scad

part = "assembly"; // cradle | latch | latches | arm | base | gauge | assembly

/* [Phone class — iPhone 16e bare] */
phone_w = 71.52;          // portrait width → landscape height
phone_h = 146.71;         // portrait height → landscape width
phone_t = 7.80;
corner_r = 11.30;         // circular fit to Apple's corner-profile points
camera_plateau = 0.00;    // 16e has no separate camera plateau
camera_glass = 1.68;      // back glass to camera cover glass
camera_stack = 1.68;      // cover glass proud of the back glass
xy_clearance = 0.55;      // per side; raise toward 1.2 for a thin case
z_clearance = 0.45;

// Rear features, millimetres from the portrait top and from the left edge
// as seen from the back. Window diameters are the drawing callouts.
lens_d = 14.97;
flash_d = 3.75;
mic_d = 1.30;
cam_main_top = 13.32;     // Fusion main, 82° keep-out
cam_main_left = 13.32;
mic_top = 13.32;
mic_left = 24.30;
flash_top = 13.32;
flash_left = 29.68;
camera_keepout_d = 16.91; // 82° cone base contacting the lens cover

// Apple's magnetic / optical camera keep-out is 36.03 mm wide and runs
// 27.72 mm from the portrait top. Flash outer keep-out is 155°.
camera_keepout_from_top = 27.72;
camera_open_margin = 2.0;
camera_chamfer = 2.0;
// Side seating rim only. The camera-end back edge stays open so the
// 155° flash cone and the 82° camera cone exit into free space.
// The 82° cone clears about 3.5 mm from the phone edge at the outer face.
camera_rim = 2.4;

/* [Cradle] */
wall = 3.2;
back_wall = 3.2;
bottom_lip = 1.8;
cable_slot_w = 16.5;
cable_slot_h = 7.4;
vent_w = 3.0;
vent_h = 5.0;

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
// Short rigid neck. Tall enough to lift the lens above a low dash lip,
// short enough to stay stiff. The installer raises the ball until the
// lens is as high as the sightline allows, then aims just over the hood.
arm_gap = 32.0;

$fn = 48;
eps = 0.06;

inner_x = phone_h + 2 * xy_clearance;
inner_y = phone_w + 2 * xy_clearance;
// Back glass seats on the back wall. The camera glass passes through
// the rear opening, so the pocket only needs the body thickness.
inner_z = phone_t + z_clearance;
outer_x = inner_x + 2 * wall;
outer_y = inner_y + 2 * wall;
outer_z = back_wall + inner_z;

phone_x0 = wall + xy_clearance;
phone_y0 = wall + xy_clearance;
camera_open_x = phone_x0 + camera_keepout_from_top + camera_open_margin;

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

// Portrait back → landscape back. Camera end is −X. Portrait back-left,
// where the rear camera sits, becomes the landscape top (+Y).
function land_x(from_top) = phone_x0 + from_top;
function land_y(from_left) = phone_y0 + phone_w - from_left;

module camera_back_cut(z0, depth, grow = 0) {
    // Open the camera keep-out through the camera-end back edge.
    // Leave side rims so the back glass still seats. The rims sit
    // outside the 82° camera cone.
    rim = max(camera_rim - grow, 1.2);
    translate([-eps, wall + rim, z0])
        cube([
            camera_open_x + grow + eps,
            inner_y - 2 * rim,
            depth
        ]);
}

module cradle() {
    difference() {
        union() {
            rounded_box(outer_x, outer_y, outer_z, corner_r + 1.4);
            // Ball stem on the back, biased to the cable end so the
            // camera opening stays clear.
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
        // Rear camera opening. The 16e cover glass sits 1.52 mm behind
        // the outer back face, so the opening and chamfer carry the
        // 82° camera cone and the 155° flash cone out of the cradle.
        camera_back_cut(-eps, back_wall + 2 * eps, 0);
        hull() {
            camera_back_cut(-eps, eps, 0);
            camera_back_cut(camera_chamfer, eps, camera_chamfer);
        }
        // USB-C slot through the +X short edge and the front lip line.
        translate([
            outer_x - wall - 1.0,
            (outer_y - cable_slot_w) / 2,
            back_wall + 0.25
        ])
            cube([wall + 3.0, cable_slot_w, cable_slot_h]);
        // Side vents past the camera keep-out so the phone is not enclosed.
        for (i = [0 : 3]) {
            x = camera_open_x + 8 + i * 20;
            translate([x, -eps, back_wall + 1.6])
                cube([vent_w, wall + 2 * eps, vent_h]);
            translate([x, outer_y - wall - eps, back_wall + 1.6])
                cube([vent_w, wall + 2 * eps, vent_h]);
        }
        // Latch pockets on the top long edge.
        for (x = [outer_x * 0.30, outer_x * 0.62])
            translate([x, outer_y - wall - eps, outer_z - 7.2])
                cube([18, wall + 2 * eps, 7.6]);
        // Front lead-in chamfer.
        translate([wall - 0.8, wall - 0.8, outer_z - 1.1])
            rounded_box(inner_x + 1.6, inner_y + 1.6, 2.0, corner_r);
    }

    // Bottom retention lip: phone slides down under this lip.
    translate([wall + 10, wall - 0.15, outer_z - 2.4])
        cube([inner_x - 20, bottom_lip + 0.15, 2.4]);

    // Short corner captures on the camera end, on the driver face only.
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
    socket_cup("-z");
    translate([0, 0, -eps])
        cylinder(h = arm_gap + 2 * eps, d = 12);
    translate([0, 0, arm_gap])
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
        // Same camera relief as the cradle, open through the floor and
        // the camera-end edge, with side rims so the gauge seats.
        translate([
            -eps,
            4 + camera_rim,
            -eps
        ])
            cube([
                4 + camera_keepout_from_top + camera_open_margin + eps,
                inner_y - 2 * camera_rim,
                2.0 + 2 * eps
            ]);
    }
}

module lens_stack(d, glass_z) {
    color("#1a1a1c")
        cylinder(h = camera_glass, d = d);
    translate([0, 0, glass_z - 0.15])
        color("#2c3338")
            cylinder(h = 0.2, d = d * 0.62);
}

module phone_dummy() {
    // Preview only. Not exported to the printable STLs.
    translate([phone_x0, phone_y0, back_wall])
        color("#2a2c30")
            rounded_box(phone_h, phone_w, phone_t, corner_r);

    module place_rear(from_top, from_left) {
        translate([land_x(from_top), land_y(from_left), back_wall - camera_stack])
            children();
    }
    // Raised camera ring around the 14.97 mm window.
    place_rear(cam_main_top, cam_main_left)
        color("#3a3d42")
            cylinder(h = camera_glass, d = camera_keepout_d);
    place_rear(cam_main_top, cam_main_left) lens_stack(lens_d, camera_glass);
    place_rear(flash_top, flash_left)
        color("#d8d2c4")
            cylinder(h = 0.35, d = flash_d);
    place_rear(mic_top, mic_left)
        color("#111111")
            cylinder(h = 0.25, d = mic_d);
}

module cable_dummy() {
    // Preview only. Right-angle USB-C plug and a short lead on the +X end.
    plug_z = back_wall + phone_t / 2;
    color("#1c1c1e")
        translate([outer_x - 1.5, outer_y / 2 - 4.2, plug_z - 1.6])
            cube([10.5, 8.4, 3.2]);
    color("#2a2a2c")
        translate([outer_x + 8.5, outer_y / 2, plug_z])
            rotate([0, 90, 0])
                cylinder(h = 8, d = 3.4);
    color("#2a2a2c")
        translate([outer_x + 16.5, outer_y / 2, plug_z])
            rotate([90, 0, 0])
                cylinder(h = 18, d = 3.4);
}

module assembly() {
    color("SteelBlue") cradle();
    phone_dummy();
    cable_dummy();
    color("DarkOrange")
        for (x = [outer_x * 0.30, outer_x * 0.62])
            translate([x + 0.8, outer_y - 1.5, outer_z - 6.0])
                rotate([90, 0, 0])
                    latch();
    // Preview placement only. Flip the arm so the upper cup opens onto the
    // cradle ball and the lower cup opens onto the base ball.
    arm_z = -stem_h - (ball_d * 0.78 - ball_d / 2 + 0.6);
    color("DimGray")
        translate([outer_x * 0.64, outer_y * 0.50, arm_z])
            rotate([180, 0, 0])
                arm();
    color("SlateGray")
        translate([
            outer_x * 0.64 - base_w / 2,
            outer_y * 0.50 - base_d / 2,
            arm_z - arm_gap - (base_t + stem_h) - (ball_d * 0.78 - ball_d / 2 + 0.6)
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
else if (part == "phone") phone_dummy();
else assembly();
