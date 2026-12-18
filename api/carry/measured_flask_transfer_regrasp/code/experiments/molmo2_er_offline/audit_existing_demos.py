"""Inventory archived demonstration schemas without hardware access.

Last checked: 2026-10-10. Shapes establish available channels, not synchronized
RGB/state/action pairs, correct control semantics, or successful flask grasps.
"""

import json
from pathlib import Path

import h5py


def main():
    root = Path(__file__).resolve().parents[2]
    records = []
    for path in sorted((root / "demo").rglob("*.hdf5")):
        channels = {}
        with h5py.File(path, "r") as dataset:
            def visitor(name, obj):
                if isinstance(obj, h5py.Dataset):
                    channels[name] = {"shape": list(obj.shape), "dtype": str(obj.dtype)}
            dataset.visititems(visitor)
        records.append({"path": str(path.relative_to(root)), "channels": channels})
    out = Path(__file__).with_name("existing_demo_inventory.json")
    out.write_text(json.dumps({"description": __doc__, "records": records}, indent=2) + "\n")
    print(json.dumps({"output": str(out), "files": len(records), "first_schema": records[0] if records else None}))


if __name__ == "__main__":
    main()
