# Hardware: printed dash dock

The dock is a landscape cradle for one phone class, a 17 mm ball arm, and a dash plate. It is meant to hold the phone securely, release it with one hand, and leave the rear camera and USB-C port clear.

This is a high, rigid dash mount. It is not a windshield perch. Place the adhesive base on the dash, raise the ball until the lens is as high as the driver's sightline allows, and aim so the frame looks just over the hood.

CAD source: [`hardware/openscad/skycar_mount.scad`](../hardware/openscad/skycar_mount.scad).  
Printable meshes: [`hardware/stl/`](../hardware/stl/).  
Assembly: [`docs/assembly.md`](assembly.md).

## Phone class

Universal phone size is not assumed.

**Design class: iPhone 16e, bare, no case.**

Envelope and camera layout follow Apple's dimensional drawing dated 2025-03-17. Apple's published size is 146.7 × 71.5 × 7.80 mm. The drawing values used for the cradle are:

- Body: **146.71 × 71.52 × 7.80 mm**.
- Corner profile: Detail A is a continuous curve. The pocket uses a **11.30 mm** circular approximation of that profile.
- Camera: no separate plateau. The cover glass stands **1.68 mm** proud of the back glass. Thickness at the camera is 9.48 mm.
- Apple's magnetic camera keep-out is **36.03 mm** wide and runs **27.72 mm** from the portrait top.

Rear feature centers, millimetres from the portrait top and from the left edge as seen from the back:

| Feature | From top | From left | Window | Keep-out used here |
| --- | --- | --- | --- | --- |
| Fusion main | 13.32 | 13.32 | 14.97 mm | 82° cone, 16.91 mm base on the lens cover |
| Rear mic | 13.32 | 24.30 | 1.30 mm | clear of the rim |
| Flash | 13.32 | 29.68 | 3.75 mm | 155° outer cone, 6.00 mm base on the rear glass |

The phone sits **landscape**, rear camera toward the windshield, USB-C on the right short edge. Portrait top becomes the camera end. Seen from the back, the single lens sits toward the top long edge, and the mic and flash sit below it. Install the cradle with that latch edge up, so the lens corner is the high corner.

That matches a left-hand-drive car with the cable dropping toward the console. Mirror the cable side later if a right-hand-drive install needs the port on the left.

### iPhone 18 Pro option

The iPhone 18 Pro dock is a separate option in [`hardware/options/iphone-18-pro/`](../hardware/options/iphone-18-pro/). That folder has its own OpenSCAD file, STLs, previews, and mount picture. Print the 18 Pro cradle and gauge from those files. The default meshes in `hardware/stl/` are the iPhone 16e dock.

iPhone 18 Pro body: 150.01 × 71.85 × 8.75 mm, camera cover glass 4.89 mm proud of the back. iPhone 18 Pro Max does not fit either cradle.

### How to adapt

1. Measure the phone, or the phone in the case you will actually dock. Cases are discouraged: they change thickness, camera keep-out, and heat.
2. Edit the phone variables at the top of `skycar_mount.scad`: `phone_w`, `phone_h`, `phone_t`, `corner_r`, the camera stack, and the lens coordinates.
3. Print the `gauge` first. The phone should drop into the gauge pocket with light friction and lift out without tools. The camera glass must drop into the gauge relief.
4. If the fit is tight, raise `xy_clearance` by 0.1–0.2 mm and reprint the gauge. Default clearance is 0.55 mm per side for a bare FDM print. Side buttons stand 0.45 mm proud.
5. Reprint the cradle only after the gauge fits. Do not scale the STL in the slicer; that also scales the ball and the cable slot.
6. A thicker case needs a new `phone_t` and a new camera keep-out. Prefer a bare phone.

## Parts

| Part | Qty | Material | Function |
| --- | --- | --- | --- |
| Gauge | 1 | Same as cradle | Fit coupon. Do not install in the car. |
| Cradle | 1 | PETG or ASA | Landscape pocket, camera-end opening, USB-C slot, vents, ball stem. |
| Latch | 2 | PETG | Top-edge clips. Lift to release. |
| Arm | 1 | PETG or ASA | Two split cups and a 32 mm rigid neck. |
| Base | 1 | PETG or ASA | Dash plate with adhesive recess and 17 mm-class ball. |
| M4×20 screw + nut | 2 | Steel | Pinch each arm cup. |
| 3M VHB or equivalent | 1 | Purchased | Bonds the base to a clean dash. |
| USB-C cable | 1 | Purchased | Short, preferably right-angle, CarPlay-capable. |

A commodity suction cup with a 17 mm ball can replace the printed base only on a surface that holds it. The default install is the adhesive dash plate. The printed arm is sized for that ball class. Sand a tight ball; do not scale it.

## Dimensions approach

The cradle pocket is the phone envelope plus `xy_clearance` on each side and `z_clearance` above the body. The back glass seats on the 3.2 mm back wall. The camera glass stands 1.68 mm proud, so it sits 1.52 mm behind the outer face of the back wall. The rear opening carries the lens and flash out of the cradle.

The rear opening runs through the camera-end back edge to 29.72 mm from the phone's camera-end edge, which is the 27.72 mm keep-out plus 2.0 mm. A 2.0 mm chamfer on the outer face extends that opening to 31.72 mm. Side rims of 2.4 mm remain under the phone edge so the back glass still seats. Those rims sit outside the 82° camera cone. The camera-end edge stays open so the 82° camera cone and the 155° flash cone exit into free space.

The ball stem is on the cable half of the back, clear of the camera corner. Latches and the corner lips are on the driver face only.

The USB-C opening is 16.5 × 7.4 mm through the short wall, larger than Apple's recommended 12.45 × 6.60 mm connector keep-out, so a typical plug and a short strain relief both fit. Two small hooks beside the slot take a zip tie or a cable clip. The cable stays on the USB-C end, away from the camera opening.

The ball is modeled at 16.8 mm so a printed ball can be sanded to a purchased 17 mm socket. Socket cups are split only partway and lock with M4. The arm neck is 32 mm long and 12 mm in diameter: tall enough to lift the lens above a low dash lip, short enough to stay rigid.

Overall cradle size is about 154 × 79 × 11.5 mm plus the rear ball stem and the cable hooks. Confirm in the slicer after any phone-class edit.

## Dash placement and aim

Keep the default dock on the dash.

1. Put the base on a flat dash pad close to the windshield, off the instrument cluster and off any airbag cover.
2. Install the cradle with the latch edge up. The rear lens then sits on the high side of the phone.
3. Raise the ball until the lens is as high as the sightline allows. Stop before the phone enters the driver's view of the road.
4. Aim so the horizon is level and the frame looks just over the hood, with only a thin hood line. Too much hood fills the narrower iPhone frame. Too much sky darkens the road.
5. Keep the lens close to the glass the wipers clean, and keep the camera corner uncovered.

A windshield perch is a different mount. This dock stays on the dash.

### 2022 Corolla sedan

On a stock 2022 Corolla sedan, put the base on the upper dash pad left of the center screen and right of the instrument cluster, behind the defroster outlets and off the passenger side of the dash. Keep the top-center camera housing clear. Aim through the wiper-swept glass, and run the cable to the USB media port on the front of the center console. Print the current dock for that stock sedan. The placement picture is a guide, not a measured install, and it does not confirm the fit or the field of view. See [2022 Corolla fit](corolla-fit.md).

## Retention and easy in / out

Load, while parked:

1. Tip the bottom long edge under the bottom lip.
2. Seat the back glass on the back wall and let the camera glass sit in the rear opening.
3. Slide each latch tongue into its top pocket and press the finger down until the hook sits on the phone edge.

Unload:

1. Lift both latch fingers.
2. Lift the top edge and slide the phone out.
3. Unplug USB-C. The port is open; the cable does not thread through a closed tunnel.

The bottom lip and the two camera-end corner lips stop the phone walking out under braking. The latches stop it walking out under a bump. The open top is what makes removal easy. Do not add a full front bezel.

Print the latches in PETG, not PLA. They are flexures. If a latch is loose, reprint with a 0.2 mm thicker finger rather than gluing it.

## Cable routing

Default install is wired CarPlay.

- Use a USB-C cable rated for CarPlay, not a charge-only cable.
- Prefer a right-angle plug so the cable leaves the dock sideways and does not lever the phone.
- Clip the cable to the strain-relief hooks, then run it along the dock arm and down the dash seam. Leave a service loop so unloading the phone does not yank the port.
- Keep the cable off the camera opening and off the driver's sight line.
- Power comes from the car USB port that already drives CarPlay. Do not add a second high-current charger on the same plug path unless the car port is charge-only and CarPlay is wireless.

Wireless CarPlay is a software-compatible alternative. This dock does not include a MagSafe puck, coil, or extra magnet. Adding magnets on the phone back is restricted except for MagSafe hardware, and a puck changes thickness and heat. If wireless CarPlay is required, treat that as a later dock variant and keep a separate power cable.

## Heat and vibration

A phone recording 1080p while charging in a closed car will get warm. The cradle is an open tray, not a case.

- Side vents are part of the cradle. Do not cover them with tape or a decorative shell.
- Leave the back camera opening clear. Do not put foam against the lens.
- Park the car with the phone out of direct summer sun when possible. PLA softens on a dashboard; PETG is the minimum, ASA is better for a car that sits outside.
- Charge-plus-record can trigger thermal throttling. If the phone dims or the camera stops, drop to 1080p30 and keep the vents clear.
- Vibration: lock both M4 pinch screws after aiming. A loose ball joint will walk the horizon. Re-check aim after the first few drives.
- The adhesive base needs a clean, flat, warm dash and 24 hours before the first drive. A textured or oily dash will not hold. In that car, fix the dash surface or use a base made for that dash. Do not move this cradle onto the windshield as the default.

## Print guidance

- Printer: FDM, 0.4 mm nozzle.
- Layer height: 0.20 mm. First layer 0.24 mm.
- Walls: 4. Infill: 40% gyroid or cubic.
- Material: PETG for every installed part. ASA if the printer can do it. PLA only for the fit gauge, never for the car.
- Orientation:
  - Cradle: back wall on the bed, pocket up. Supports only if the slicer flags the ball stem; a short brim is enough on most printers.
  - Arm: neck vertical, one cup on the bed. Enable supports inside the downward cup, or print the arm in two cups if supports are unreliable.
  - Base: plate on the bed, ball up.
  - Latch: flat on the bed, two copies.
  - Gauge: flat on the bed.
- Do not use metal fasteners inside the phone pocket. The M4 hardware stays in the arm, away from the phone.
- After printing, chase the M4 holes, sand balls until the cups snap on and still rotate when the screws are loose, then lock the screws.
- Test retention on a table with a hard pull toward the driver before the first drive. The phone should not fall out with the latches closed.

## Safety

Mount the dock so it does not block the windshield view, the instrument cluster, or an airbag cover. Aim the camera while parked. If the adhesive base can shift, stop using it.
