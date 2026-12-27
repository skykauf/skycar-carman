# iPhone 18 Pro dock option

The default Skycar dock is sized for a bare iPhone 16e. This folder keeps the iPhone 18 Pro dock as a separate option.

- `skycar_mount.scad` — parametric source for a bare iPhone 18 Pro. Set `part` to `gauge`, `cradle`, `latch`, `latches`, `arm`, `base`, or `assembly`.
- `stl/` — meshes exported from that source. `skycar-latches.stl` prints both latch copies on one plate.
- `preview/` — renders of the 18 Pro cradle, arm, and assembly.
- `mount.png` — windshield-side view of the 18 Pro dash dock.

Print the 18 Pro cradle, gauge, and latches from this folder. The default files in `hardware/stl/` and `hardware/openscad/skycar_mount.scad` are the iPhone 16e dock.

```bash
openscad -D 'part="gauge"'   -o gauge.stl   hardware/options/iphone-18-pro/skycar_mount.scad
openscad -D 'part="cradle"'  -o cradle.stl  hardware/options/iphone-18-pro/skycar_mount.scad
openscad -D 'part="latch"'   -o latch.stl   hardware/options/iphone-18-pro/skycar_mount.scad
openscad -D 'part="latches"' -o latches.stl hardware/options/iphone-18-pro/skycar_mount.scad
openscad -D 'part="arm"'     -o arm.stl     hardware/options/iphone-18-pro/skycar_mount.scad
openscad -D 'part="base"'    -o base.stl    hardware/options/iphone-18-pro/skycar_mount.scad
```

Body and camera layout follow Apple's dimensional drawing dated 2026-09-09: 150.01 × 71.85 × 8.75 mm, with the camera cover glass 4.89 mm proud of the back. Assembly and dash aim are the same as the default dock: high on the dash, latch edge up, camera corner open, USB-C on the cable end.
