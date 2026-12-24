"""Which layout fits this laptop, for a driver started without one.

Packages cannot ask which laptop they run on, so their service starts the
driver with the layout ``auto``. The answer comes from the same table the
installer uses (``laptop_touchpad_dialpad_layouts.csv``), by the touchpad's
vendor and product id and the laptop's product name. Unknown laptops get
``FALLBACK`` and are measured with the guided calibration.
"""

import csv
import re
from pathlib import Path

AUTO = "auto"
FALLBACK = "proartp16"
TABLE = Path(__file__).resolve().parent / "laptop_touchpad_dialpad_layouts.csv"
LAYOUTS = TABLE.parent / "layouts"
DMI = Path("/sys/devices/virtual/dmi/id")


def choose_layout(rows, product_name, touchpads, available):
    """Pick a layout from table rows.

    ``rows`` are dicts with the CSV columns, ``touchpads`` (vendor, product)
    hex pairs of the touchpads present, ``available`` the layout names that
    exist. The touchpad decides, because one laptop comes with different ones;
    where laptops share a touchpad, the row of this laptop. The name alone is
    for touchpads the table does not know. Among several matching rows the one
    reported most often wins. Returns ``None`` when nothing matches.
    """
    def best(matching):
        matching = [row for row in matching if row.get("Base layout") in available]
        if not matching:
            return None
        return max(matching, key=lambda row: int(row.get("Event count") or 0))["Base layout"]

    product_name = (product_name or "").strip()
    ids = {(vendor.lower(), product.lower()) for vendor, product in touchpads}
    by_name = [row for row in rows if product_name and row.get("Laptop", "").strip() == product_name]
    by_touchpad = [row for row in rows if (row.get("Vendor ID", "").lower(), row.get("Product ID", "").lower()) in ids]
    return best(row for row in by_touchpad if row in by_name) or best(by_touchpad) or best(by_name)


def is_touchpad(name):
    """Whether an input device name is a touchpad of any make.

    The DialPad emulation runs on touchpads the driver does not recognise
    by their ASUS name (Synaptics, ELAN, Apple and others).
    """
    name = (name or "").lower()
    return "touchpad" in name or "trackpad" in name


def touchpad_ids(devices_text):
    """(vendor, product) of every touchpad listed in /proc/bus/input/devices."""
    ids = []
    for block in devices_text.split("\n\n"):
        name = re.search(r'^N: Name="([^"]*)"', block, re.M)
        info = re.search(r"^I: .*Vendor=([0-9a-fA-F]+) Product=([0-9a-fA-F]+)", block, re.M)
        if name and info and "touchpad" in name.group(1).lower():
            ids.append((info.group(1), info.group(2)))
    return ids


def _read(path):
    try:
        return Path(path).read_text(errors="ignore")
    except OSError:
        return ""


def may_have_dialpad():
    """Whether a touchpad named like ASUS's can have a printed dial here: other
    makes have touchpads of the same names (ELAN)."""
    return "asus" in _read(DMI / "sys_vendor").lower() or find_layout(LAYOUTS) is not None


def detect_layout(layouts_dir):
    """The layout for this laptop, or FALLBACK."""
    return find_layout(layouts_dir) or FALLBACK


def find_layout(layouts_dir):
    """The layout the table lists for this laptop, or ``None``."""
    available = {path.stem for path in Path(layouts_dir).glob("*.py") if not path.stem.startswith("_")}
    try:
        with open(TABLE, newline="") as table:
            rows = list(csv.DictReader(table))
    except OSError:
        rows = []
    return choose_layout(
        rows,
        _read(DMI / "product_name"),
        touchpad_ids(_read("/proc/bus/input/devices")),
        available,
    )


if __name__ == "__main__":
    # Used by install_layout_auto_suggestion.sh; prints nothing when unknown.
    print(find_layout(LAYOUTS) or "")
