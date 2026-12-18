import unittest

from dbd_overlay.history import HistoryCell
from dbd_overlay.layout import (
    build_chase_layout,
    build_history_layout,
    build_layout,
    build_map_layout,
    build_record_layout,
)


class LayoutTests(unittest.TestCase):
    def test_all_keys_fit_inside_card(self):
        layout = build_layout(scale=1.0, show_numbers=True, show_mouse=True)

        for name, rect in layout.keycaps.items():
            with self.subTest(key=name):
                self.assertGreaterEqual(rect.x, 0)
                self.assertGreaterEqual(rect.y, 0)
                self.assertLessEqual(rect.x + rect.w, layout.card_width)
                self.assertLessEqual(rect.y + rect.h, layout.card_height)

    def test_side_buttons_can_be_hidden(self):
        both = build_layout(scale=1.0, show_numbers=True, show_mouse=True)
        none = build_layout(scale=1.0, show_numbers=True, show_mouse=True, show_m4=False, show_m5=False)
        only_m5 = build_layout(scale=1.0, show_numbers=True, show_mouse=True, show_m4=False, show_m5=True)

        self.assertEqual(set(both.mouse_sides), {"M4", "M5"})
        self.assertEqual(none.mouse_sides, {})
        self.assertEqual(set(only_m5.mouse_sides), {"M5"})
        for layout in (none, only_m5):
            for rect in layout.mouse_sides.values():
                self.assertLessEqual(rect.y + rect.h, layout.card_height)

    def test_numbers_can_be_hidden(self):
        with_numbers = build_layout(scale=1.0, show_numbers=True, show_mouse=True)
        without = build_layout(scale=1.0, show_numbers=False, show_mouse=True)

        self.assertIn("1", with_numbers.keycaps)
        self.assertNotIn("1", without.keycaps)
        self.assertLess(without.window_height, with_numbers.window_height)

    def test_scale_applies_to_window(self):
        normal = build_layout(scale=1.0, show_numbers=True, show_mouse=True)
        small = build_layout(scale=0.8, show_numbers=True, show_mouse=True)

        self.assertAlmostEqual(small.window_width, normal.window_width * 0.8, places=3)
        self.assertAlmostEqual(small.window_height, normal.window_height * 0.8, places=3)

    def test_mouse_parts_fit_when_numbers_hidden(self):
        layout = build_layout(scale=1.0, show_numbers=False, show_mouse=True)

        parts = [layout.mouse_body, *layout.mouse_sides.values()]
        for rect in parts:
            with self.subTest(rect=rect):
                self.assertLessEqual(rect.y + rect.h, layout.card_height)

    def test_close_button_fits_inside_card(self):
        for numbers in (True, False):
            for mouse in (True, False):
                layout = build_layout(scale=1.0, show_numbers=numbers, show_mouse=mouse)
                rect = layout.close_button
                with self.subTest(numbers=numbers, mouse=mouse):
                    self.assertGreaterEqual(rect.x, 0)
                    self.assertLessEqual(rect.x + rect.w, layout.card_width)
                    self.assertGreaterEqual(rect.y, 0)
                    self.assertLessEqual(rect.y + rect.h, layout.card_height)

    def test_mouse_can_be_hidden(self):
        with_mouse = build_layout(scale=1.0, show_numbers=True, show_mouse=True)
        without = build_layout(scale=1.0, show_numbers=True, show_mouse=False)

        self.assertLess(without.window_width, with_mouse.window_width)

    def test_history_layout_places_day_dividers_and_fits_card(self):
        cells = [
            HistoryCell("m1", "survivor", "win", (2026, 12, 17)),
            HistoryCell("m2", "survivor", "loss", (2026, 12, 17)),
            HistoryCell("m3", "killer", "draw", (2026, 12, 16)),
        ]
        plain = build_history_layout(cells, scale=1.0, show_header=False)
        with_head = build_history_layout(cells, scale=1.0, show_header=True)

        self.assertEqual(len(plain.cells), 3)
        self.assertEqual(len(plain.dividers), 1)
        self.assertGreater(plain.dividers[0], plain.cells[1].x + plain.cells[1].w)
        self.assertLess(plain.dividers[0], plain.cells[2].x)
        self.assertIsNone(plain.header_y)
        self.assertIsNotNone(with_head.header_y)
        self.assertGreater(with_head.card_height, plain.card_height)
        for rect in plain.cells:
            self.assertLessEqual(rect.x + rect.w, plain.card_width)
            self.assertLessEqual(rect.y + rect.h, plain.card_height)

    def test_chase_layout_scales_and_fits_chips(self):
        empty = build_chase_layout(chip_count=0, scale=1.0, show_info=True)
        full = build_chase_layout(chip_count=6, scale=1.0, show_info=True)
        compact = build_chase_layout(chip_count=3, scale=1.0, show_info=False)

        self.assertEqual(len(empty.chips), 0)
        self.assertEqual(len(full.chips), 6)
        self.assertIsNone(compact.info_rect)
        self.assertGreater(full.card_height, empty.card_height)
        self.assertGreater(full.card_width, empty.card_width)
        for rect in full.chips:
            self.assertLessEqual(rect.x + rect.w, full.card_width)
            self.assertLessEqual(rect.y + rect.h, full.card_height)

    def test_record_layout_scales_and_fits_optional_badge(self):
        plain = build_record_layout(scale=1.0, show_badge=False)
        with_badge = build_record_layout(scale=1.25, show_badge=True)

        self.assertIsNone(plain.badge_rect)
        self.assertIsNotNone(with_badge.badge_rect)
        self.assertGreater(with_badge.card_width, plain.card_width * 1.25)
        self.assertLessEqual(plain.pill_rect.x + plain.pill_rect.w, plain.card_width)
        assert with_badge.badge_rect is not None
        self.assertLessEqual(with_badge.badge_rect.x + with_badge.badge_rect.w, with_badge.card_width)

    def test_map_layout_idle_single_dual_and_picker_modes(self):
        hidden = build_map_layout("hidden", 1, False, 1.0)
        idle = build_map_layout("idle", 1, False, 1.0)
        single = build_map_layout("active", 1, False, 1.0)
        dual = build_map_layout("active", 2, False, 1.0)
        with_picker = build_map_layout("active", 1, True, 1.25, picker_rows=4)

        self.assertEqual(hidden.mode, "hidden")
        self.assertEqual(len(hidden.floor_rects), 0)
        self.assertIsNotNone(idle.pill_rect)
        self.assertEqual(idle.card_width, 196.0)
        self.assertEqual(idle.card_height, 38.0)

        self.assertEqual(len(single.floor_rects), 1)
        self.assertEqual(single.card_width, 232.0)
        self.assertEqual(single.card_height, 264.0)

        self.assertEqual(len(dual.floor_rects), 2)
        self.assertEqual(dual.card_width, 388.0)
        self.assertGreater(dual.floor_rects[1].x, dual.floor_rects[0].x + dual.floor_rects[0].w)

        self.assertIsNotNone(with_picker.picker_input_rect)
        self.assertEqual(len(with_picker.picker_row_rects), 4)
        self.assertGreater(with_picker.card_height, single.card_height * 1.25)
        for rect in with_picker.picker_row_rects:
            self.assertLessEqual(rect.x + rect.w, with_picker.card_width + 1e-6)
            self.assertLessEqual(rect.y + rect.h, with_picker.card_height + 1e-6)


if __name__ == "__main__":
    unittest.main()
