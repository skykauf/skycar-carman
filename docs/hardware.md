# Hardware: printed dash dock

The dock is a minimal landscape cradle for one phone class, a 17 mm ball arm, and a dash plate. It is meant to hold the phone securely, release it with one hand, and leave the rear cameras and USB-C port clear.

CAD source: [`hardware/openscad/skycar_mount.scad`](../hardware/openscad/skycar_mount.scad).  
Printable meshes: [`hardware/stl/`](../hardware/stl/).  
Assembly: [`docs/assembly.md`](assembly.md).

## Phone class

Universal phone size is not assumed.

**Design class: iPhone 18 Pro, bare, no case.**

Public envelope from Apple tech specs: **150.0 × 71.9 × 8.75 mm**. The OpenSCAD file uses 150.01 × 71.85 × 8.75 mm and a camera stack allowance of 4.89 mm so the rear lenses clear the back wall. iPhone 17 Pro shares the same published height, width, and depth; reprint after checking the camera window on the actual phone, because the lens stack differs.

The phone sits **landscape**, rear cameras toward the windshield, USB-C on the right short edge. That matches a left-hand-drive car with the cable dropping toward the console. Mirror `cable` side later if a right-hand-drive install needs the port on the left.

### How to adapt

1. Measure the phone, or the phone in the case you will actually dock. Cases are discouraged: they change thickness, camera keep-out, and heat.
2. Edit the phone variables at the top of `skycar_mount.scad`: `phone_w`, `phone_h`, `phone_t`, `corner_r`, `camera_stack`.
3. Print the `gauge` first. The phone should drop into the gauge pocket with light friction and lift out without tools.
4. If the fit is tight, raise `xy_clearance` by 0.1–0.2 mm and reprint the gauge. Default clearance is 0.55 mm per side for a bare FDM print.
5. Reprint the cradle only after the gauge fits. Do not scale the STL in the slicer; that also scales the ball and the cable slot.
6. A thicker case needs a new `phone_t` and usually a larger camera window. Prefer a bare phone.

iPhone 18 Pro Max (163.4 × 78.0 × 8.75 mm) does not fit this cradle. It needs the same procedure with those envelope numbers.

## Parts

| Part | Qty | Material | Function |
| --- | --- | --- | --- |
| Gauge | 1 | Same as cradle | Fit coupon. Do not install in the car. |
| Cradle | 1 | PETG or ASA | Landscape pocket, camera window, USB-C slot, vents, ball stem. |
| Latch | 2 | PETG | Top-edge clips. Lift to release. |
| Arm | 1 | PETG or ASA | Two split cups for the cradle ball and the base ball. |
| Base | 1 | PETG or ASA | Dash plate with adhesive recess and 17 mm-class ball. |
| M4×20 screw + nut | 2 | Steel | Pinch each arm cup. |
| 3M VHB or equivalent | 1 | Purchased | Bonds the base to a clean dash. |
| USB-C cable | 1 | Purchased | Short, preferably right-angle, CarPlay-capable. |

A commodity suction cup with a 17 mm ball can replace the printed base. The printed arm is sized for that ball class. Sand a tight ball; do not scale it.

## Dimensions approach

The cradle pocket is the phone envelope plus `xy_clearance` on each side and `z_clearance` above the camera stack. Walls are 3.2 mm. The back wall is 3.2 mm with a 48 × 32 mm camera window, larger than the lens cluster, so the printed edge stays out of the field of view.

The USB-C opening is 16.5 × 11 mm through the short wall, larger than Apple's recommended 12.45 × 6.60 mm case keep-out, so a typical plug and a short strain relief both fit. Two small hooks beside the slot take a zip tie or a cable clip. The cable should not hang off the port.

The ball is modeled at 16.8 mm so a printed ball can be sanded to a purchased 17 mm socket. Socket cups are split only partway and lock with M4.

Overall cradle size is about 158 × 80 × 18 mm plus the rear ball stem. Confirm in the slicer after any phone-class edit.

## Retention and easy in / out

Load, while parked:

1. Tip the bottom long edge under the bottom lip.
2. Seat the phone against the back wall.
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
- Keep the cable off the camera window and off the driver's sight line.
- Power comes from the car USB port that already drives CarPlay. Do not add a second high-current charger on the same plug path unless the car port is charge-only and CarPlay is wireless.

Wireless CarPlay is a software-compatible alternative. This dock does not include a MagSafe puck, coil, or extra magnet. Adding magnets on the phone back is restricted except for MagSafe hardware, and a puck changes thickness and heat. If wireless CarPlay is required, treat that as a later dock variant and keep a separate power cable.

## Heat and vibration

A phone recording 1080p while charging in a closed car will get warm. The cradle is an open tray, not a case.

- Side vents are part of the cradle. Do not cover them with tape or a decorative shell.
- Leave the back camera window open. Do not put foam against the lenses.
- Park the car with the phone out of direct summer sun when possible. PLA softens on a dashboard; PETG is the minimum, ASA is better for a car that sits outside.
- Charge-plus-record can trigger thermal throttling. If the phone dims or the camera stops, drop to 1080p30 and keep the vents clear.
- Vibration: lock both M4 pinch screws after aiming. A loose ball joint will walk the horizon. Re-check aim after the first few drives.
- The adhesive base needs a clean, flat, warm dash and 24 hours before the first drive. A textured or oily dash will not hold. In that car, use a suction cup on glass instead of forcing adhesive.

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
