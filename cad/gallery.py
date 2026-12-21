"""Export the public rig without changing the manufacturing files."""
from pathlib import Path
import rig
import cadquery as cq

out = Path("engineering/models")
out.mkdir(parents=True, exist_ok=True)
assembly = rig.assembly()
parts = {k: v() for k, v in rig.PRINTED.items()}
parts["rig"] = assembly.toCompound()
loose = []
for j, child in enumerate(assembly.children):
    solid = child.toCompound()
    loose.append(solid.translate((0, 0, 21 * j)))
parts["exploded"] = cq.Compound.makeCompound(loose)
for name, obj in parts.items():
    path = out / (name + ".stl")
    cq.exporters.export(obj, str(path), tolerance=0.05, angularTolerance=0.15)
    size = path.stat().st_size
    assert 1000 < size < 10_000_000, (name, size)
    print(name, size)
assert len(parts) == 7
