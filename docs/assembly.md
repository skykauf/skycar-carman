# Dock assembly

Print from [`hardware/openscad/skycar_mount.scad`](../hardware/openscad/skycar_mount.scad) or use the exported meshes in [`hardware/stl/`](../hardware/stl/). Read [hardware.md](hardware.md) for material, camera opening, and dash aim. Those default files fit a bare iPhone 16e. The iPhone 18 Pro option is in [`hardware/options/iphone-18-pro/`](../hardware/options/iphone-18-pro/).

## Before the car

1. Print the gauge. Seat the bare iPhone 16e. The back glass should rest on the gauge rim, and the camera glass should drop into the relief. Adjust `xy_clearance` in the SCAD file and reprint the gauge until the fit is snug and removable. Then print the cradle.
2. Print two latches, one arm, and one base.
3. Chase the M4 holes in the arm. Insert the nuts in the hex traps.
4. Sand the cradle ball and the base ball until each snaps into an arm cup and rotates with the pinch screw loose.

## Assemble

1. Stick the adhesive pad in the base recess. Leave the liner on until the dash location is chosen.
2. Put the base on a flat dash pad close to the glass, off the instrument cluster and off any airbag cover. This dock stays on the dash.
3. Snap the base ball into the lower arm cup. Aim roughly, then snug the lower M4 screw. Do not fully lock it yet.
4. Snap the cradle ball into the upper arm cup. The camera opening faces the windshield. The USB-C slot faces the cable side. Keep the latch edge up so the lens corner is the high corner.
5. Seat the phone. The back glass rests on the rim, and the camera glass sits in the rear opening. Close both latches, and plug a short USB-C cable through the side slot. Clip the cable to the strain-relief hooks. Confirm the cable and the latches stay off the lens.
6. Raise the ball until the lens is as high as the driver's sightline allows. Aim while parked: horizon level, frame looking just over the hood, no A-pillar in the middle of the frame. Lock both pinch screws.
7. Confirm the phone lifts out after raising the latches, and that the cable does not tug the port.

## First drive check

After a short parked recording, play a segment and confirm the printed rim is not in frame, the lens is unobstructed, and the horizon did not move. If the joint walked, tighten the pinch screws or reprint a ball with less sanding.
