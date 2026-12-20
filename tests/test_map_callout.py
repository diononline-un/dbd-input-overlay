import math
import unittest

import cairo

from dbd_overlay.config import Config
from dbd_overlay.layout import build_map_layout
from dbd_overlay.map_callout import (
    MapCalloutState,
    load_map_catalog,
    match_ocr_banner,
    parse_map_catalog,
    rotate_clock_180,
    transform_floor,
)
from dbd_overlay.render import MapCalloutRenderer


def _sample_multi_realm_catalog():
    return parse_map_catalog(
        {
            "version": "1.0",
            "realms": [
                {
                    "id": "macmillan",
                    "wiki_id": 1,
                    "abbr": "Ind",
                    "name": "The MacMillan Estate",
                    "de_name": "Das MacMillan-Anwesen",
                    "short_name": "MacMillan",
                    "aliases": ["macmillan", "macmillan estate"],
                },
                {
                    "id": "yamaoka",
                    "wiki_id": 11,
                    "abbr": "Hti",
                    "name": "Yamaoka Estate",
                    "de_name": "Yamaoka-Anwesen",
                    "short_name": "Yamaoka",
                    "aliases": ["yamaoka", "yamaoka estate"],
                },
                {
                    "id": "springwood",
                    "wiki_id": 9,
                    "abbr": "Eng",
                    "name": "Springwood",
                    "de_name": "Springwood",
                    "short_name": "Springwood",
                    "aliases": ["badham", "freddy"],
                },
                {
                    "id": "raccoon-city",
                    "wiki_id": 16,
                    "abbr": "Ecl",
                    "name": "Raccoon City",
                    "de_name": "Raccoon City",
                    "short_name": "Raccoon",
                    "aliases": ["rpd", "raccoon"],
                },
            ],
            "maps": [
                {
                    "slug": "coal-tower",
                    "realm_id": "macmillan",
                    "name": "Coal Tower",
                    "de_name": "Kohlelager",
                    "aliases": ["warehouse"],
                    "variants": [
                        {
                            "id": "coal-tower-1",
                            "label": "I",
                            "title": "Coal Tower I",
                            "pool": "standard",
                            "orientation": "12 MAIN · 6 SHACK",
                            "floors": [{"id": "ground", "label": "GROUND", "structures": [], "callouts": []}],
                        },
                        {
                            "id": "coal-tower-2",
                            "label": "II",
                            "title": "Coal Tower II",
                            "pool": "custom",
                            "orientation": "12 MAIN · 5 SHACK",
                            "floors": [{"id": "ground", "label": "GROUND", "structures": [], "callouts": []}],
                        },
                    ],
                },
                {
                    "slug": "family-residence",
                    "realm_id": "yamaoka",
                    "name": "Family Residence",
                    "de_name": "Familiensitz",
                    "aliases": ["residence", "house"],
                    "variants": [
                        {
                            "id": "family-residence-1",
                            "label": "I",
                            "title": "Family Residence I",
                            "pool": "standard",
                            "floors": [{"id": "ground", "label": "GROUND"}],
                        }
                    ],
                },
                {
                    "slug": "sanctum-of-wrath",
                    "realm_id": "yamaoka",
                    "name": "Sanctum of Wrath",
                    "de_name": "Heiligtum des Zorns",
                    "aliases": ["sanctum", "shrine"],
                    "variants": [
                        {
                            "id": "sanctum-1",
                            "label": "I",
                            "title": "Sanctum of Wrath I",
                            "pool": "standard",
                            "floors": [{"id": "ground", "label": "GROUND"}],
                        },
                        {
                            "id": "sanctum-2",
                            "label": "II",
                            "title": "Sanctum of Wrath II",
                            "pool": "custom",
                            "floors": [{"id": "ground", "label": "GROUND"}],
                        },
                    ],
                },
                {
                    "slug": "badham-preschool",
                    "realm_id": "springwood",
                    "name": "Badham Preschool",
                    "de_name": "Badham-Vorschule",
                    "aliases": ["preschool"],
                    "variants": [
                        {"id": f"badham-{i}", "label": rom, "title": f"Badham Preschool {rom}", "pool": "standard" if i == 1 else "custom", "floors": [{"id": "g", "label": "GROUND"}]}
                        for i, rom in enumerate(("I", "II", "III", "IV", "V"), start=1)
                    ],
                },
                {
                    "slug": "rpd-east-wing",
                    "realm_id": "raccoon-city",
                    "name": "Raccoon City Police Station East Wing",
                    "de_name": "Raccoon City Polizeistation Ostflügel",
                    "aliases": ["rpd east", "east wing"],
                    "variants": [{"id": "rpd-e", "label": "I", "title": "RPD East Wing", "pool": "standard", "floors": [{"id": "l", "label": "LOWER"}, {"id": "u", "label": "UPPER"}]}],
                },
                {
                    "slug": "rpd-west-wing",
                    "realm_id": "raccoon-city",
                    "name": "Raccoon City Police Station West Wing",
                    "de_name": "Raccoon City Polizeistation Westflügel",
                    "aliases": ["rpd west", "west wing"],
                    "variants": [{"id": "rpd-w", "label": "I", "title": "RPD West Wing", "pool": "standard", "floors": [{"id": "l", "label": "LOWER"}, {"id": "u", "label": "UPPER"}]}],
                },
            ],
        }
    )


class MapCalloutTests(unittest.TestCase):
    def test_shipped_catalog_parses_single_and_dual_floor_maps(self):
        cat = load_map_catalog()
        self.assertGreaterEqual(len(cat.realms), 2)
        self.assertGreaterEqual(len(cat.maps), 2)

        by_slug = {m.slug: m for m in cat.maps}
        self.assertIn("coal-tower", by_slug)
        self.assertIn("midwich-elementary-school", by_slug)
        self.assertEqual(len(by_slug["coal-tower"].variants[0].floors), 1)
        self.assertEqual(len(by_slug["midwich-elementary-school"].variants[0].floors), 2)

    def test_ocr_banner_matching_handles_real_dbd_banners_and_partial_noise(self):
        cat = _sample_multi_realm_catalog()

        # Real DBD spawn banner where '|' OCRs as lowercase 'l'
        m1 = match_ocr_banner("SANCTUM OF WRATH l YAMAOKA ESTATE", cat)
        self.assertIsNotNone(m1)
        assert m1 is not None
        self.assertEqual((m1.realm_idx, m1.map_idx, m1.variant_idx, m1.realm_only), (1, 1, 0, False))

        # Truncated / fading pause-menu banner -> realm_only match on Yamaoka
        m2 = match_ocr_banner('» \'YAMAOKA E " BACK [ESC]', cat)
        self.assertIsNotNone(m2)
        assert m2 is not None
        self.assertEqual(m2.realm_idx, 1)
        self.assertTrue(m2.realm_only)

        # Roman numeral variant III
        m3 = match_ocr_banner("BADHAM PRESCHOOL III\nSPRINGWOOD", cat)
        self.assertIsNotNone(m3)
        assert m3 is not None
        self.assertEqual((m3.realm_idx, m3.map_idx, m3.variant_idx, m3.realm_only), (2, 0, 2, False))

        # Disambiguates East Wing vs West Wing
        m4 = match_ocr_banner("RACCOON CITY POLICE STATION EAST WING | RACCOON CITY", cat)
        m5 = match_ocr_banner("RACCOON CITY POLICE STATION WEST WING | RACCOON CITY", cat)
        assert m4 is not None and m5 is not None
        self.assertEqual((m4.realm_idx, m4.map_idx), (3, 0))
        self.assertEqual((m5.realm_idx, m5.map_idx), (3, 1))

        # German localization + Coal Tower II
        m6 = match_ocr_banner("KOHLELAGER II | DAS MACMILLAN-ANWESEN", cat)
        assert m6 is not None
        self.assertEqual((m6.realm_idx, m6.map_idx, m6.variant_idx), (0, 0, 1))

        # Pure UI noise returns None
        self.assertIsNone(match_ocr_banner("BACK [ESC] THROW", cat))
        self.assertIsNone(match_ocr_banner("", cat))

    def test_flip_180_rotates_geometry_cardinals_and_clock_numbers(self):
        self.assertEqual(rotate_clock_180(12), 6)
        self.assertEqual(rotate_clock_180(6), 12)
        self.assertEqual(rotate_clock_180(3), 9)
        self.assertEqual(rotate_clock_180(9), 3)
        self.assertEqual(rotate_clock_180(1), 7)

        cat = load_map_catalog()
        coal_floor = next(m for m in cat.maps if m.slug == "coal-tower").variants[0].floors[0]
        flipped = transform_floor(coal_floor, flipped_180=True)

        shack_orig = next(s for s in coal_floor.structures if s.kind == "shack")
        shack_flip = next(s for s in flipped.structures if s.kind == "shack")
        assert shack_orig.rect is not None and shack_flip.rect is not None
        self.assertAlmostEqual(shack_flip.rect[0], 1.0 - shack_orig.rect[0] - shack_orig.rect[2])
        self.assertAlmostEqual(shack_flip.rect[1], 1.0 - shack_orig.rect[1] - shack_orig.rect[3])
        self.assertEqual(shack_orig.window, "S")
        self.assertEqual(shack_flip.window, "N")
        self.assertEqual(shack_orig.pallet, "N")
        self.assertEqual(shack_flip.pallet, "S")

        main_orig = next(c for c in coal_floor.callouts if c.role == "main")
        main_flip = next(c for c in flipped.callouts if c.role == "main")
        self.assertEqual(main_orig.clock, 12)
        self.assertEqual(main_flip.clock, 6)
        self.assertAlmostEqual(main_flip.x, 1.0 - main_orig.x)
        self.assertAlmostEqual(main_flip.y, 1.0 - main_orig.y)

    def test_numpad_blind_grid_and_custom_variant_filtering(self):
        cat = _sample_multi_realm_catalog()
        st = MapCalloutState(cat, include_custom_variants=True)
        self.assertEqual(st.snapshot(now=0.0).mode, "idle")

        # Demo seed selects Coal Tower I
        st.seed_demo()
        snap = st.snapshot(now=0.5)
        self.assertEqual(snap.mode, "active")
        assert snap.map_def is not None and snap.variant is not None
        self.assertEqual(snap.map_def.slug, "coal-tower")
        self.assertEqual(snap.variant.label, "I")

        # KP3 cycles to Coal Tower II (custom), then disabling custom variants snaps back to I
        st.handle_numpad("KP3", now=1.0)
        self.assertEqual(st.snapshot(now=1.0).variant.label, "II")  # type: ignore[union-attr]
        st.set_include_custom_variants(False)
        self.assertEqual(st.snapshot(now=1.1).variant.label, "I")  # type: ignore[union-attr]
        st.handle_numpad("KP3", now=1.2)
        self.assertEqual(st.snapshot(now=1.2).variant.label, "I")  # type: ignore[union-attr]

        # KP9 next realm -> Yamaoka (Family Residence), KP6 next map -> Sanctum of Wrath
        st.handle_numpad("KP9", now=2.0)
        self.assertEqual(st.snapshot(now=2.0).map_def.slug, "family-residence")  # type: ignore[union-attr]
        st.handle_numpad("KP6", now=2.5)
        self.assertEqual(st.snapshot(now=2.5).map_def.slug, "sanctum-of-wrath")  # type: ignore[union-attr]

        # KP5 toggles 180° flip; KP0 hides in match; KP8 requests OCR rescan; KP2 resets to idle
        st.handle_numpad("KP5", now=3.0)
        self.assertTrue(st.snapshot(now=3.0).flipped_180)
        st.handle_numpad("KP0", now=3.5)
        self.assertEqual(st.snapshot(now=3.5).mode, "hidden")
        self.assertEqual(st.handle_numpad("KP8", now=4.0), "rescan")
        st.handle_numpad("KP2", now=4.5)
        self.assertEqual(st.snapshot(now=4.5).mode, "idle")

    def test_f5_type_to_filter_picker_and_timeouts(self):
        cat = _sample_multi_realm_catalog()
        st = MapCalloutState(cat)

        # Open via F5 hotkey (4.0s initial timeout)
        self.assertEqual(st.handle_hotkey("F5", True, picker_key="F5", now=10.0), "picker_open")
        st.handle_hotkey("F5", False, picker_key="F5", now=10.1)
        self.assertTrue(st.picker_open)

        # Auto-closes at 14.0s if untouched
        self.assertFalse(st.tick(13.9))
        self.assertTrue(st.tick(14.0))
        self.assertFalse(st.picker_open)

        # Open via KPDOT, type "RPD", each char extends deadline by 3.5s
        st.handle_numpad("KPDOT", now=20.0)
        for idx, ch in enumerate(("R", "P", "D"), start=1):
            self.assertTrue(st.handle_picker_input(ch, now=20.0 + idx))
        matches = st.filtered_maps()
        self.assertEqual([m.slug for m in matches], ["rpd-east-wing", "rpd-west-wing"])

        # KP2 while picker is open picks result #2 (rpd-west-wing) instead of resetting to idle!
        self.assertEqual(st.handle_numpad("KP2", now=24.0), "selected")
        self.assertFalse(st.picker_open)
        self.assertEqual(st.snapshot(now=24.0).map_def.slug, "rpd-west-wing")  # type: ignore[union-attr]

        # ESC closes picker without changing current map
        st.toggle_picker(now=30.0)
        st.handle_picker_input("C", now=30.2)
        st.handle_picker_input("ESC", now=30.4)
        self.assertFalse(st.picker_open)
        self.assertEqual(st.snapshot(now=30.5).map_def.slug, "rpd-west-wing")  # type: ignore[union-attr]

    def test_shipped_catalog_geometry_invariants_and_cairo_render_all_variants(self):
        def point_segment_distance(
            p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
        ) -> float:
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            if l2 < 1e-12:
                return math.hypot(p[0] - a[0], p[1] - a[1])
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
            return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))

        cat = load_map_catalog()
        self.assertEqual(len(cat.maps), 46)
        self.assertEqual(sum(len(m.variants) for m in cat.maps), 59)

        cfg = Config()
        st = MapCalloutState(cat, include_custom_variants=True)

        for r_idx, realm in enumerate(cat.realms):
            for m_idx, map_def in enumerate(realm.maps):
                for v_idx, variant in enumerate(map_def.variants):
                    for fl in variant.floors:
                        self.assertGreaterEqual(len(fl.outline), 3, variant.id)
                        gates = [s for s in fl.structures if s.kind == "gate" and s.pos is not None]
                        for i, g in enumerate(gates):
                            assert g.pos is not None
                            self.assertTrue(
                                0.08 <= g.pos[0] <= 0.92 and 0.08 <= g.pos[1] <= 0.92,
                                f"{variant.id}/{fl.id}: gate pos out of bounds",
                            )
                            dist_out = min(
                                point_segment_distance(
                                    g.pos,
                                    fl.outline[k],
                                    fl.outline[(k + 1) % len(fl.outline)],
                                )
                                for k in range(len(fl.outline))
                            )
                            self.assertLessEqual(
                                dist_out,
                                0.002,
                                f"{variant.id}/{fl.id}: gate off outline ({dist_out})",
                            )
                            for g2 in gates[i + 1 :]:
                                assert g2.pos is not None
                                self.assertGreaterEqual(
                                    math.hypot(g.pos[0] - g2.pos[0], g.pos[1] - g2.pos[1]),
                                    0.10,
                                    f"{variant.id}/{fl.id}: duplicate stacked gates",
                                )

                        for s in fl.structures:
                            if s.rect is not None:
                                x, y, w, h = s.rect
                                self.assertTrue(
                                    x >= 0.08 and y >= 0.08 and x + w <= 0.92 and y + h <= 0.92,
                                    f"{variant.id}/{fl.id}: {s.kind} rect out of bounds",
                                )

                        for i, c in enumerate(fl.callouts):
                            self.assertTrue(
                                0.12 <= c.x <= 0.88 and 0.12 <= c.y <= 0.88,
                                f"{variant.id}/{fl.id}: {c.label} callout out of bounds",
                            )
                            for c2 in fl.callouts[i + 1 :]:
                                self.assertGreaterEqual(
                                    math.hypot(c.x - c2.x, c.y - c2.y),
                                    0.11999,
                                    f"{variant.id}/{fl.id}: {c.label} too close to {c2.label}",
                                )

                    # Headless Cairo render verification (normal + 180° flip)
                    st.select_map(r_idx, m_idx, v_idx)
                    for flipped in (False, True):
                        st.flipped_180 = flipped
                        snap = st.snapshot(now=1.0)
                        self.assertEqual(snap.mode, "active")
                        layout = build_map_layout(
                            mode=snap.mode,
                            floor_count=len(snap.floors),
                            picker_open=False,
                            scale=1.0,
                        )
                        surf = cairo.ImageSurface(
                            cairo.FORMAT_ARGB32,
                            int(math.ceil(layout.window_width)),
                            int(math.ceil(layout.window_height)),
                        )
                        cr = cairo.Context(surf)
                        renderer = MapCalloutRenderer(snap, cfg, layout, 1.0)
                        renderer.draw(None, cr, surf.get_width(), surf.get_height())


if __name__ == "__main__":
    unittest.main()
