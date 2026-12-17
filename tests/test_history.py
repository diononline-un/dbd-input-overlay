import unittest

from dbd_overlay.history import (
    HistoryError,
    HistorySnapshot,
    classify_match,
    demo_cells,
    normalize_token,
    parse_matches,
    validate_api_url,
)


class HistoryTests(unittest.TestCase):
    def test_normalize_token_strips_bearer_prefix(self):
        self.assertEqual(normalize_token("  Bearer et_abc123  "), "et_abc123")
        self.assertEqual(normalize_token("et_abc123"), "et_abc123")

    def test_validate_api_url_enforces_https_except_localhost(self):
        self.assertEqual(validate_api_url("https://api.entity-tracker.com/"), "https://api.entity-tracker.com")
        self.assertEqual(validate_api_url("http://localhost:8787/"), "http://localhost:8787")
        with self.assertRaises(HistoryError):
            validate_api_url("http://evil.example.com")

    def test_survivor_outcomes(self):
        win = classify_match({"match_id": "1", "role": "survivor", "outcome": "escaped", "escaped": True})
        loss = classify_match({"match_id": "2", "role": "survivor", "outcome": "sacrificed", "escaped": False})
        canceled = classify_match({"match_id": "3", "role": "survivor", "outcome": "canceled", "escaped": False})
        surrender_draw = classify_match(
            {"match_id": "4", "role": "survivor", "outcome": "surrender_draw", "escaped": True}
        )

        self.assertIsNotNone(win)
        self.assertEqual(win.result, "win")
        self.assertIsNotNone(loss)
        self.assertEqual(loss.result, "loss")
        self.assertIsNone(canceled)
        self.assertIsNone(surrender_draw)

    def test_killer_regular_and_2v8_outcomes(self):
        win_1v4 = classify_match({"match_id": "1", "role": "killer", "game_mode": "Online", "kills": 3})
        draw_1v4 = classify_match({"match_id": "2", "role": "killer", "game_mode": "Online", "kills": 2})
        loss_1v4 = classify_match({"match_id": "3", "role": "killer", "game_mode": "Online", "kills": 1})
        draw_2v8 = classify_match({"match_id": "4", "role": "killer", "game_mode": "Calamari", "kills": 4})
        win_2v8 = classify_match({"match_id": "5", "role": "killer", "game_mode": "Calamari", "kills": 5})
        loss_2v8 = classify_match({"match_id": "6", "role": "killer", "game_mode": "Calamari", "kills": 3})

        self.assertEqual(win_1v4.result, "win")
        self.assertEqual(draw_1v4.result, "draw")
        self.assertEqual(loss_1v4.result, "loss")
        self.assertEqual(draw_2v8.result, "draw")
        self.assertEqual(win_2v8.result, "win")
        self.assertEqual(loss_2v8.result, "loss")

    def test_parse_matches_skips_neutral_and_respects_limit(self):
        payload = {
            "matches": [
                {"match_id": "a", "role": "survivor", "outcome": "canceled", "escaped": False},
                {"match_id": "b", "role": "survivor", "outcome": "escaped", "escaped": True, "played_at": "1765980000000"},
                {"match_id": "c", "role": "killer", "game_mode": "Online", "kills": 2, "played_at": 1765890000000},
                {"match_id": "d", "role": "survivor", "outcome": "died", "escaped": False, "played_at": 1765880000000},
            ]
        }

        cells = parse_matches(payload, limit=2)
        self.assertEqual([c.match_id for c in cells], ["b", "c"])
        self.assertEqual([c.result for c in cells], ["win", "draw"])
        self.assertIsNotNone(cells[0].day)

    def test_snapshot_counts_and_demo(self):
        cells = tuple(demo_cells(13))
        snap = HistorySnapshot(cells=cells, has_token=True)
        self.assertEqual(snap.wins + snap.draws + snap.losses, 13)
        self.assertGreater(snap.draws, 0)


if __name__ == "__main__":
    unittest.main()
