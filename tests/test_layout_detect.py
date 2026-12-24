import csv
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import layout_detect  # noqa: E402

ROWS = [
    {"Vendor ID": "2808", "Product ID": "0220", "Base layout": "proartp16", "Laptop": "ProArt PX13 HN7306WV_HN7306WV", "Event count": "31"},
    {"Vendor ID": "04F3", "Product ID": "3101", "Base layout": "asusvivobook16x", "Laptop": "Vivobook A", "Event count": "2"},
    {"Vendor ID": "04F3", "Product ID": "3101", "Base layout": "zenbookpro14", "Laptop": "Zenbook B", "Event count": "9"},
    {"Vendor ID": "04F3", "Product ID": "3101", "Base layout": "removedlayout", "Laptop": "Old C", "Event count": "99"},
]
AVAILABLE = {"proartp16", "asusvivobook16x", "zenbookpro14"}
SHIPPED = {path.stem for path in layout_detect.LAYOUTS.glob("*.py")}

DEVICES = """I: Bus=0011 Vendor=0001 Product=0001 Version=ab83
N: Name="AT Translated Set 2 keyboard"

I: Bus=0018 Vendor=04f3 Product=3101 Version=0100
N: Name="ELAN1406:00 04F3:3101 Touchpad"
P: Phys=i2c-ELAN1406:00
"""


def table_rows():
    with open(layout_detect.TABLE, newline="") as table:
        return list(csv.DictReader(table))


class LayoutDetectTest(unittest.TestCase):
    def test_the_laptop_decides_where_several_share_a_touchpad_or_its_id_is_new(self):
        for name, touchpad, layout in (
            ("Vivobook A\n", ("04f3", "3101"), "asusvivobook16x"),
            ("ProArt PX13 HN7306WV_HN7306WV\n", ("1234", "5678"), "proartp16"),
            ("ProArt PX13 HN7306WV_HN7306WV\n", ("04f3", "3101"), "zenbookpro14"),
        ):
            with self.subTest(name=name, touchpad=touchpad):
                self.assertEqual(layout_detect.choose_layout(ROWS, name, [touchpad], AVAILABLE), layout)

    def test_touchpad_id_picks_the_most_reported_existing_layout(self):
        self.assertEqual(
            layout_detect.choose_layout(ROWS, "Unknown laptop", [("04f3", "3101")], AVAILABLE),
            "zenbookpro14",
        )

    def test_unknown_laptop(self):
        self.assertIsNone(layout_detect.choose_layout(ROWS, "Unknown", [("1234", "5678")], AVAILABLE))
        self.assertIsNone(layout_detect.choose_layout(ROWS, "", [], AVAILABLE))

    def test_touchpads_from_proc(self):
        self.assertEqual(layout_detect.touchpad_ids(DEVICES), [("04f3", "3101")])

    def test_shipped_table_names_only_shipped_layouts(self):
        layouts = SHIPPED
        rows = table_rows()
        self.assertTrue(rows)
        self.assertIn(layout_detect.FALLBACK, layouts)
        self.assertEqual({row["Base layout"] for row in rows} - layouts, set())

    def test_the_touchpad_of_a_proart_p16_picks_its_layout(self):
        # The same models have either touchpad, with the ring at another place.
        rows = table_rows()
        for name in ("ProArt P16 H7606WV_H7606WV", "ProArt P16 H7606WW_H7606WW", "ProArt P16 H9999"):
            with self.subTest(name=name):
                self.assertEqual(layout_detect.choose_layout(rows, name, [("093A", "3014")], SHIPPED), "proartp16-3014")
                self.assertEqual(layout_detect.choose_layout(rows, name, [("2808", "0234")], SHIPPED), "proartp16")

    def test_laptops_without_a_printed_dial_are_not_listed(self):
        for name, touchpad in (("ASUS Zenbook 14 UX3405CA_UX3405CA", ("093a", "300c")), ("Zenbook UX7602VI_UX7602VI", ("093a", "3f01")),
                               ("ROG Strix G513RM_G513RM", ("04f3", "319a"))):
            with self.subTest(name=name):
                self.assertIsNone(layout_detect.choose_layout(table_rows(), name, [touchpad], SHIPPED))

    def test_zenbook_pro_14_gets_its_own_layout(self):
        rows = table_rows()
        for name, touchpads in (("Zenbook UX6404VI_UX6404VI", []), ("Zenbook UX6404VV_UX6404VV", []), ("", [("04f3", "32a0")])):
            with self.subTest(name=name):
                self.assertEqual(layout_detect.choose_layout(rows, name, touchpads, AVAILABLE), "zenbookpro14")


if __name__ == "__main__":
    unittest.main()
