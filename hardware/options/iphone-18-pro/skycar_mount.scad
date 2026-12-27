// Skycar dash dock — parametric OpenSCAD source
// Units: millimetres. Designed for FDM in PETG or ASA.
//
// Optional phone class: iPhone 18 Pro, bare (no case), landscape.
// The default dock is the iPhone 16e file at hardware/openscad/skycar_mount.scad.
// Envelope and camera layout from Apple's dimensional drawing dated 2026-09-09:
//   https://developer.apple.com/download/files/accessories/dimensional-drawings/iphone-18-pro.pdf
// Body 150.01 × 71.85 × 8.75 mm. Camera cover glass stands 4.89 mm proud of the back.
//
// Landscape, seen from the driver: camera end is −X, USB-C is +X.
// Portrait top becomes the camera end. Seen from the back, the lenses sit
// toward the top long edge and the flash / LiDAR sit toward the bottom.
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
camera_plateau = 2.78;    // back glass to camera plateau
camera_glass = 2.11;      // plateau to cover glass
camera_stack = 4.89;      // cover glass proud of the back glass
xy_clearance = 0.55;      // per side; raise toward 1.2 for a thin case
z_clearance = 0.45;

// Rear features, millimetres from the portrait top and from the left edge
// as seen from the back. Window diameters are the drawing callouts.
lens_d = 16.58;
flash_d = 6.90;
cam_uw_top = 14.37;       // ultra-wide, 125° keep-out
cam_uw_left = 14.37;
cam_main_top = 33.61;     // main / wide, 90° keep-out
cam_main_left = 14.37;
cam_tele_top = 23.99;     // telephoto, 34° keep-out
cam_tele_left = 32.49;
flash_top = 13.82;
flash_left = 58.03;
mic_top = 23.99;
mic_left = 58.03;
lidar_top = 34.16;
lidar_left = 58.03;

// Plateau measured on that drawing: about 62.0 × 38.2 mm, inset about
// 4.9 mm from the portrait top and sides. Apple's camera keep-out runs
// from the top edge to 58.01 mm and includes the blend below the plateau.
camera_keepout_from_top = 58.01;
camera_open_margin = 2.0;
camera_chamfer = 1.6;
// Back-wall ledge under the phone edge. The camera plateau is inset about
// 4.9 mm, so a 2.6 mm pocket rim seats the back glass and stays clear of it.
camera_rim = 2.6;
camera_rim_from_top = 2.0;

/* [Cradle] */
wall = 3.2;
back_wall = 3.2;
bottom_lip = 1.8;
cable_slot_w = 16.5;
cable_slot_h = 8.6;
vent_w = 3.0;
vent_h = 6.4;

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
// Back glass seats on the back wall. The camera plateau passes through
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
// where the three lenses sit, becomes the landscape top (+Y).
function land_x(from_top) = phone_x0 + from_top;
function land_y(from_left) = phone_y0 + phone_w - from_left;

module camera_back_cut(z0, depth, grow = 0) {
    // Open the camera keep-out, and leave a rim so the back glass still
    // seats. The rim sits outside the lens cones. The plateau drops through.
    rim = max(camera_rim - grow, 1.2);
    x0 = phone_x0 + camera_rim_from_top - grow;
    translate([x0, wall + rim, z0])
        cube([
            camera_open_x + grow - x0,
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
        // Rear camera opening. Cover glass stands 1.69 mm past the outer
        // face once the back glass seats, so the lenses look into free space.
        camera_back_cut(-eps, back_wall + 2 * eps, 0);
        // 45° relief on the outer rim so the printed edge falls away from
        // the 125° ultra-wide cone.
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
            translate([x, -eps, back_wall + 2.4])
                cube([vent_w, wall + 2 * eps, vent_h]);
            translate([x, outer_y - wall - eps, back_wall + 2.4])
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
        // Same camera relief as the cradle, open through the floor, with a
        // rim so the gauge seats on the back glass.
        translate([
            4 + xy_clearance + camera_rim_from_top,
            4 + camera_rim,
            -eps
        ])
            cube([
                camera_keepout_from_top + camera_open_margin - camera_rim_from_top,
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
    // Plateau on the back, protruding toward the windshield (−Z).
    plateau_inset = 4.9;
    plateau_h = 38.2;
    translate([
        phone_x0 + plateau_inset,
        phone_y0 + plateau_inset,
        back_wall - camera_plateau
    ])
        color("#111214")
            rounded_box(plateau_h, phone_w - 2 * plateau_inset, camera_plateau + eps, 11.8);

    module place_rear(from_top, from_left) {
        translate([land_x(from_top), land_y(from_left), back_wall - camera_stack])
            children();
    }
    place_rear(cam_uw_top, cam_uw_left) lens_stack(lens_d, camera_glass);
    place_rear(cam_main_top, cam_main_left) lens_stack(lens_d, camera_glass);
    place_rear(cam_tele_top, cam_tele_left) lens_stack(lens_d, camera_glass);
    place_rear(flash_top, flash_left) color("#d8d2c4") cylinder(h = camera_glass * 0.55, d = flash_d);
    place_rear(mic_top, mic_left) color("#111111") cylinder(h = 0.4, d = 1.15);
    place_rear(lidar_top, lidar_left) color("#1c2428") cylinder(h = camera_glass * 0.45, d = flash_d);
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
