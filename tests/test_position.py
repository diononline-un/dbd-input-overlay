import unittest

from dbd_overlay.position import ANCHORS, anchor_origin, origin_to_ratios, resolve_origin


class AnchorOriginTests(unittest.TestCase):
    def setUp(self):
        self.monitor = (2560, 1440)
        self.window = (234, 119)
        self.margin = 16

    def test_all_nine_anchors(self):
        width, height = self.monitor
        win_w, win_h = self.window
        margin = self.margin
        center_x = round((width - win_w) / 2)
        center_y = round((height - win_h) / 2)
        expected = {
            "top-left": (margin, margin),
            "top-center": (center_x, margin),
            "top-right": (width - win_w - margin, margin),
            "center-left": (margin, center_y),
            "center": (center_x, center_y),
            "center-right": (width - win_w - margin, center_y),
            "bottom-left": (margin, height - win_h - margin),
            "bottom-center": (center_x, height - win_h - margin),
            "bottom-right": (width - win_w - margin, height - win_h - margin),
        }

        for anchor, position in expected.items():
            with self.subTest(anchor=anchor):
                self.assertEqual(
                    anchor_origin(anchor, width, height, win_w, win_h, margin),
                    position,
                )

    def test_unknown_anchor_falls_back_to_top_right(self):
        self.assertEqual(
            anchor_origin("diagonal", 2560, 1440, 234, 119, 16),
            (2310, 16),
        )

    def test_large_window_is_clamped_to_origin(self):
        self.assertEqual(anchor_origin("center", 100, 100, 400, 300, 0), (0, 0))

    def test_anchor_order_has_nine_entries(self):
        self.assertEqual(len(ANCHORS), 9)
        self.assertEqual(ANCHORS[0], "top-left")
        self.assertEqual(ANCHORS[-1], "bottom-right")

    def test_free_position_ratios_roundtrip_and_fallback(self):
        w, h = self.monitor
        ww, wh = self.window
        self.assertEqual(
            resolve_origin("top-left", w, h, ww, wh, 16, None, None),
            (16, 16),
        )
        rx, ry = origin_to_ratios(640, 320, w, h, ww, wh)
        ox, oy = resolve_origin("top-left", w, h, ww, wh, 16, rx, ry)
        self.assertAlmostEqual(ox, 640, delta=1)
        self.assertAlmostEqual(oy, 320, delta=1)
        self.assertEqual(
            resolve_origin("top-left", w, h, ww, wh, 16, 1.5, -0.5),
            (w - ww, 0),
        )


if __name__ == "__main__":
    unittest.main()
