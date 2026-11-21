"""Parametric CAD model of the Angstrom rig (CadQuery).

Run:  python cad/rig.py
Writes to cad/out/:
  - one STL per 3D-printed part, ready to slice
  - angstrom_rig.step   full assembly for any CAD tool
  - angstrom_rig.glb    full assembly for the web demo

Coordinates are millimetres. The rod lies along +X with its axis ROD_Z above
the top of the base plate. x = 0 is the face of the heater block, which is the
reference point for the sensor positions X1 and X2 used by the software.

Design choices that matter for the measurement:
  * The rod sits on knife-edge V supports, so it touches the plastic on two
    short lines; heat leaks into the supports as little as possible.
  * Supports are placed beyond the second sensor so they do not disturb the
    temperature wave between the sensors.
  * Sensor clips hold the thermistor bead against the rod through a radial
    channel, at positions fixed by the model rather than by hand.
  * The aluminium heater block is held above the base on two thin ribs so the
    heat goes into the rod, not the base.
"""

from __future__ import annotations

from pathlib import Path

import cadquery as cq

# ---- parameters -----------------------------------------------------------
ROD_D = 8.0          # rod diameter
ROD_L = 250.0        # rod length
ROD_INSERT = 12.0    # how far the rod sits inside the heater block
ROD_Z = 45.0         # rod axis height above the base top
X1, X2 = 20.0, 60.0  # sensor positions from the heater face (match the software)
SUPPORT_X = (120.0, 215.0)
CLEAR = 0.3          # printing clearance on the rod

BASE = dict(x0=-55.0, x1=255.0, y0=-35.0, y1=100.0, t=6.0)
TRAY = dict(x0=95.0, y0=35.0, w=110.0, d=55.0, t=3.0, wall=10.0)


# ---- parts ------------------------------------------------------------------
def base_plate() -> cq.Workplane:
    b = BASE
    plate = (cq.Workplane("XY")
             .box(b["x1"] - b["x0"], b["y1"] - b["y0"], b["t"], centered=False)
             .translate((b["x0"], b["y0"], -b["t"]))
             .edges("|Z").fillet(6))
    holes = [(b["x0"] + 10, b["y0"] + 10), (b["x1"] - 10, b["y0"] + 10),
             (b["x0"] + 10, b["y1"] - 10), (b["x1"] - 10, b["y1"] - 10)]
    plate = plate.faces(">Z").workplane().pushPoints(holes).hole(4.5)
    return plate


def rod_support() -> cq.Workplane:
    """90 degree V support with a knife edge; prints flat on its foot.

    The rod rests on the two faces of the V, and the top of the plate tapers to a
    1.2 mm edge, so contact is two short lines and little heat leaks away.
    """
    width, thick, foot = 34.0, 5.0, 14.0
    r = ROD_D / 2
    vz = ROD_Z - r * 2 ** 0.5          # V vertex height for a 90 degree notch
    shoulder = vz + 6.0
    profile = (cq.Workplane("YZ")
               .polyline([(-width / 2, 0), (width / 2, 0), (width / 2, shoulder),
                          (6.0, shoulder), (0.0, vz), (-6.0, shoulder),
                          (-width / 2, shoulder)])
               .close())
    plate = profile.extrude(thick).translate((-thick / 2, 0, 0))
    # Taper the top 12 mm of the plate from full thickness down to a 1.2 mm edge.
    taper = (cq.Workplane("XZ")
             .polyline([(-thick / 2, 0), (thick / 2, 0), (thick / 2, shoulder - 12),
                        (0.6, shoulder), (-0.6, shoulder), (-thick / 2, shoulder - 12)])
             .close()
             .extrude(width / 2, both=True))
    plate = plate.intersect(taper)
    foot_block = (cq.Workplane("XY").box(foot, width, 4)
                  .translate((0, 0, 2))
                  .faces(">Z").workplane().pushPoints([(0, -11), (0, 11)]).hole(3.4))
    return plate.union(foot_block)


def sensor_clip() -> cq.Workplane:
    """C-clip that snaps over the rod and presses a thermistor bead onto it."""
    od, width, gap = 20.0, 8.0, 5.5
    ring = (cq.Workplane("YZ").circle(od / 2).circle(ROD_D / 2 + CLEAR)
            .extrude(width).translate((-width / 2, 0, 0)))
    slot = cq.Workplane("XY").box(width + 1, gap, od).translate((0, 0, -od / 2))
    channel = (cq.Workplane("XY").circle(1.3).extrude(od)
               .translate((0, 0, 0)))  # radial hole for the 2 mm bead, from the top
    tab = (cq.Workplane("XY").box(width, 6, 10)
           .translate((0, 0, od / 2 + 3))
           .faces(">Y").workplane().hole(2.0))  # strain relief for the leads
    return ring.cut(slot).union(tab).cut(channel)


def heater_block() -> cq.Workplane:
    """Aluminium block (machined, not printed): rod bore plus a TO-220 resistor face."""
    size = 22.0
    blk = cq.Workplane("XY").box(size, size, size).translate((-size / 2, 0, 0))
    bore = (cq.Workplane("YZ").circle(ROD_D / 2 + 0.05).extrude(ROD_INSERT)
            .translate((-ROD_INSERT, 0, 0)))
    tapped = cq.Workplane("XY").circle(1.25).extrude(8).translate((-size / 2 - 4, 0, size / 2 - 8))
    return blk.cut(bore).cut(tapped)


def heater_stand() -> cq.Workplane:
    """Printed stand: two thin ribs hold the block so little heat reaches the base."""
    size, rib = 22.0, 2.4
    h = ROD_Z - size / 2
    ribs = None
    for y in (-7.0, 7.0):
        r = cq.Workplane("XY").box(size, rib, h).translate((-size / 2, y, h / 2))
        ribs = r if ribs is None else ribs.union(r)
    foot = (cq.Workplane("XY").box(34, 34, 4).translate((-size / 2, 0, 2))
            .faces(">Z").workplane().pushPoints([(-12, -12), (12, 12)]).hole(3.4))
    return ribs.union(foot)


def resistor_to220() -> cq.Workplane:
    body = cq.Workplane("XY").box(10.0, 4.5, 15.0)
    tab = cq.Workplane("XY").box(10.0, 1.3, 6.0).translate((0, -1.6, 10.5)).faces(">Y").workplane().hole(3.2)
    leads = None
    for dx in (-2.54, 2.54):
        lead = cq.Workplane("XY").box(0.8, 0.5, 12).translate((dx, 0, -13.5))
        leads = lead if leads is None else leads.union(lead)
    return body.union(tab).union(leads)


def electronics_tray() -> cq.Workplane:
    t = TRAY
    outer = cq.Workplane("XY").box(t["w"], t["d"], t["wall"], centered=False)
    inner = (cq.Workplane("XY").box(t["w"] - 4, t["d"] - 4, t["wall"], centered=False)
             .translate((2, 2, t["t"])))
    tray = outer.cut(inner)
    # ESP32 DevKit standoffs (49 x 23 mm hole pattern) and a MOSFET pad
    for (sx, sy) in [(10, 10), (59, 10), (10, 33), (59, 33)]:
        post = cq.Workplane("XY").circle(2.6).circle(1.1).extrude(5).translate((sx, sy, t["t"]))
        tray = tray.union(post)
    cable_slot = cq.Workplane("XY").box(16, 6, 8, centered=False).translate((20, -1, t["t"] + 2))
    usb_slot = cq.Workplane("XY").box(6, 14, 7, centered=False).translate((-1, 15, t["t"] + 2))
    return tray.cut(cable_slot).cut(usb_slot).translate((t["x0"], t["y0"], 0))


def esp32_board() -> cq.Workplane:
    pcb = cq.Workplane("XY").box(55, 28, 1.6, centered=False)
    can = cq.Workplane("XY").box(18, 16, 3, centered=False).translate((32, 6, 1.6))
    usb = cq.Workplane("XY").box(6, 8, 3, centered=False).translate((-1, 10, 1.6))
    t = TRAY
    return pcb.union(can).union(usb).translate((t["x0"] + 7.5, t["y0"] + 7.5, t["t"] + 5))


def rod() -> cq.Workplane:
    return (cq.Workplane("YZ").circle(ROD_D / 2).extrude(ROD_L)
            .translate((-ROD_INSERT, 0, ROD_Z)))


def thermistor() -> cq.Workplane:
    bead = cq.Workplane("XY").sphere(1.0)
    lead = cq.Workplane("XY").circle(0.25).extrude(14)
    return bead.union(lead)


# ---- assembly ---------------------------------------------------------------
PRINTED = {
    "rod_support": rod_support,
    "sensor_clip": sensor_clip,
    "heater_stand": heater_stand,
    "electronics_tray": electronics_tray,
    "base_plate": base_plate,
}


def assembly() -> cq.Assembly:
    col = lambda r, g, b: cq.Color(r, g, b, 1.0)
    printed = col(0.93, 0.47, 0.13)
    assy = cq.Assembly(name="angstrom_rig")
    assy.add(base_plate(), name="base_plate", color=col(0.18, 0.19, 0.21))
    assy.add(rod(), name="rod", color=col(0.78, 0.80, 0.83))
    for i, x in enumerate(SUPPORT_X):
        assy.add(rod_support(), name=f"rod_support_{i + 1}", color=printed,
                 loc=cq.Location((x, 0, 0)))
    for name, x in (("sensor_clip_1", X1), ("sensor_clip_2", X2)):
        assy.add(sensor_clip(), name=name, color=col(0.96, 0.96, 0.94),
                 loc=cq.Location((x, 0, ROD_Z)))
        assy.add(thermistor(), name=name.replace("clip", "bead"),
                 color=col(0.10, 0.10, 0.10),
                 loc=cq.Location((x, 0, ROD_Z + ROD_D / 2 + 1.0)))
    assy.add(heater_stand(), name="heater_stand", color=printed)
    assy.add(heater_block(), name="heater_block", color=col(0.70, 0.72, 0.75),
             loc=cq.Location((0, 0, ROD_Z)))
    assy.add(resistor_to220(), name="heater_resistor", color=col(0.08, 0.08, 0.08),
             loc=cq.Location((-30.25, 0, ROD_Z), (0, 0, 1), 90))
    assy.add(electronics_tray(), name="electronics_tray", color=printed)
    assy.add(esp32_board(), name="esp32", color=col(0.10, 0.25, 0.55))
    return assy


def main() -> None:
    out = Path(__file__).parent / "out"
    out.mkdir(exist_ok=True)
    for name, make in PRINTED.items():
        cq.exporters.export(make(), str(out / f"{name}.stl"), tolerance=0.05,
                            angularTolerance=0.1)
    assy = assembly()
    assy.export(str(out / "angstrom_rig.step"))
    assy.export(str(out / "angstrom_rig.glb"))
    print(f"wrote {sorted(p.name for p in out.iterdir())}")


if __name__ == "__main__":
    main()
