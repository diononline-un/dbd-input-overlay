import base64
import hashlib
import json
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path

import cairo

from dbd_overlay import render as render_mod
from dbd_overlay.chase import ChaseState
from dbd_overlay.config import Config
from dbd_overlay.history import demo_cells, HistorySnapshot
from dbd_overlay.layout import (
    build_chase_layout,
    build_history_layout,
    build_layout,
    build_map_layout,
    build_record_layout,
)
from dbd_overlay.map_callout import MapCalloutState, load_map_catalog
from dbd_overlay.obs_recorder import (
    ObsRecorder,
    compute_obs_v5_auth,
    encode_ws_client_text,
    recv_ws_frame,
)
from dbd_overlay.platform_windows import (
    RI_KEY_BREAK,
    RI_KEY_E0,
    RI_MOUSE_BUTTON_4_DOWN,
    RI_MOUSE_LEFT_BUTTON_DOWN,
    RI_MOUSE_WHEEL,
    decode_win_raw_key,
    decode_win_raw_mouse,
    peak_to_dbfs,
)
from dbd_overlay.recorder import RecordState
from dbd_overlay.render import (
    ChaseRenderer,
    HistoryRenderer,
    MapCalloutRenderer,
    OverlayRenderer,
    RecordRenderer,
)
from dbd_overlay.state import OverlayState


def _render_nonzero_bytes(renderer, width: float, height: float) -> int:
    w = max(4, int(round(width)))
    h = max(4, int(round(height)))
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surface)
    renderer.draw(None, cr, w, h)
    surface.flush()
    return sum(1 for b in bytes(surface.get_data()) if b != 0)


def _ws_server_text_frame(obj: dict) -> bytes:
    payload = json.dumps(obj).encode("utf-8")
    length = len(payload)
    if length < 126:
        return bytes([0x81, length]) + payload
    return bytes([0x81, 126]) + struct.pack("!H", length) + payload


class HeadlessCairoRenderTests(unittest.TestCase):
    def test_map_callout_renderer_draws_idle_single_dual_flipped_and_picker(self):
        cfg = Config(show_map=True)
        cat = load_map_catalog()
        st = MapCalloutState(cat)

        # 1. Idle pill
        snap_idle = st.snapshot(now=1.0)
        lay_idle = build_map_layout(snap_idle.mode, 1, False, 1.0)
        self.assertGreater(
            _render_nonzero_bytes(
                MapCalloutRenderer(snap_idle, cfg, lay_idle, 1.0),
                lay_idle.window_width,
                lay_idle.window_height,
            ),
            200,
        )

        # 2. Single-floor Coal Tower I + 180° flip + open F5 picker
        st.select_by_slug("coal-tower", 0)
        snap_single = st.snapshot(now=2.0)
        lay_single = build_map_layout("active", 1, False, 1.0)
        self.assertGreater(
            _render_nonzero_bytes(
                MapCalloutRenderer(snap_single, cfg, lay_single, 1.0),
                lay_single.window_width,
                lay_single.window_height,
            ),
            2000,
        )

        st.handle_numpad("KP5", now=2.2)
        st.toggle_picker(now=2.3)
        st.handle_picker_input("C", now=2.4)
        snap_picker = st.snapshot(now=2.5)
        lay_picker = build_map_layout("active", 1, True, 1.0, picker_rows=len(snap_picker.picker_items))
        self.assertGreater(
            _render_nonzero_bytes(
                MapCalloutRenderer(snap_picker, cfg, lay_picker, 1.0),
                lay_picker.window_width,
                lay_picker.window_height,
            ),
            3000,
        )

        # 3. Dual-floor Midwich LOWER | UPPER
        st.toggle_picker(now=2.6)
        st.select_by_slug("midwich-elementary-school", 0)
        snap_dual = st.snapshot(now=3.0)
        self.assertEqual(len(snap_dual.floors), 2)
        lay_dual = build_map_layout("active", 2, False, 1.0)
        self.assertGreater(
            _render_nonzero_bytes(
                MapCalloutRenderer(snap_dual, cfg, lay_dual, 1.0),
                lay_dual.window_width,
                lay_dual.window_height,
            ),
            4000,
        )

        # 4. Hidden in match paints 100% transparent surface
        st.handle_numpad("KP0", now=4.0)
        snap_hidden = st.snapshot(now=4.0)
        lay_hidden = build_map_layout("hidden", 1, False, 1.0)
        self.assertEqual(
            _render_nonzero_bytes(
                MapCalloutRenderer(snap_hidden, cfg, lay_hidden, 1.0),
                lay_hidden.window_width,
                lay_hidden.window_height,
            ),
            0,
        )

    def test_on_accent_fg_enforces_dark_on_signal_ink_for_brand_blood(self):
        # DESIGN.md §2: white on --blood (#ff334b) is 3.37:1 and forbidden; --on-signal (#0b0b0d) is 5.46:1.
        fg_blood = render_mod._on_accent_fg((1.0, 0.200, 0.294))
        self.assertLess(fg_blood[0], 0.1)
        # Dark --blood-deep (#8b0a1a) gets bright #f7f7f9 ink.
        fg_deep = render_mod._on_accent_fg((0.545, 0.039, 0.102))
        self.assertGreater(fg_deep[0], 0.9)

    def test_pure_cairo_text_fallback_renders_all_five_overlays_for_windows(self):
        cfg = Config(history_header=True, show_map=True)
        prev = render_mod.FORCE_CAIRO_TEXT_FALLBACK
        render_mod.FORCE_CAIRO_TEXT_FALLBACK = True
        try:
            in_state = OverlayState()
            in_state.press_key("W")
            in_lay = build_layout(1.0)
            in_rend = OverlayRenderer(in_state, cfg, in_lay, 1.0)
            in_rend.tick(0.1)
            self.assertGreater(_render_nonzero_bytes(in_rend, in_lay.window_width, in_lay.window_height), 500)

            cells = tuple(demo_cells(8))
            h_snap = HistorySnapshot(cells=cells, status="Demo", has_token=True)
            h_lay = build_history_layout(cells, 1.0, show_header=True)
            self.assertGreater(
                _render_nonzero_bytes(HistoryRenderer(h_snap, cfg, h_lay, 1.0), h_lay.window_width, h_lay.window_height),
                500,
            )

            cs = ChaseState()
            cs.seed_demo(now=10.0)
            c_snap = cs.snapshot(now=12.0)
            c_lay = build_chase_layout(3, 1.0, True)
            self.assertGreater(
                _render_nonzero_bytes(ChaseRenderer(c_snap, cfg, c_lay, 1.0), c_lay.window_width, c_lay.window_height),
                500,
            )

            rs = RecordState(now=0.0)
            rs.seed_demo(now=20.0)
            r_snap = rs.snapshot(now=21.0)
            r_lay = build_record_layout(1.0, True)
            self.assertGreater(
                _render_nonzero_bytes(RecordRenderer(r_snap, cfg, r_lay, 1.0), r_lay.window_width, r_lay.window_height),
                300,
            )

            ms = MapCalloutState(load_map_catalog())
            ms.seed_demo()
            m_snap = ms.snapshot(now=1.0)
            m_lay = build_map_layout("active", 1, False, 1.0)
            self.assertGreater(
                _render_nonzero_bytes(MapCalloutRenderer(m_snap, cfg, m_lay, 1.0), m_lay.window_width, m_lay.window_height),
                1500,
            )
        finally:
            render_mod.FORCE_CAIRO_TEXT_FALLBACK = prev


class WindowsPlatformAndObsTests(unittest.TestCase):
    def test_win_raw_input_decodes_numpad_regardless_of_numlock(self):
        # Even when NumLock is OFF (VKey becomes VK_HOME 0x24), physical scancode 0x47 is KP7!
        self.assertEqual(decode_win_raw_key(0x24, 0x47, 0), ("numpad", "KP7"))
        self.assertIsNone(decode_win_raw_key(0x24, 0x47, RI_KEY_BREAK))
        # Extended scancode 0x1C + RI_KEY_E0 is KPENTER; non-extended 0x1C is regular ENTER!
        self.assertEqual(decode_win_raw_key(0x0D, 0x1C, RI_KEY_E0), ("numpad", "KPENTER"))
        self.assertEqual(decode_win_raw_key(0x0D, 0x1C, 0), ("picker_key", "ENTER"))
        # Standard gameplay, F-keys, and picker keys
        self.assertEqual(decode_win_raw_key(ord("W"), 0x11, 0), ("key", "W", True))
        self.assertEqual(decode_win_raw_key(0x74, 0x3F, 0), ("hotkey", "F5", True))
        self.assertEqual(decode_win_raw_key(ord("M"), 0x32, 0), ("picker_key", "M"))

        mouse_events = decode_win_raw_mouse(
            RI_MOUSE_LEFT_BUTTON_DOWN | RI_MOUSE_BUTTON_4_DOWN | RI_MOUSE_WHEEL,
            (-120) & 0xFFFF,
            12,
            -5,
        )
        self.assertIn(("button", "M1", True), mouse_events)
        self.assertIn(("button", "M4", True), mouse_events)
        self.assertIn(("scroll", -1), mouse_events)
        self.assertIn(("motion", 12, -5), mouse_events)

        self.assertEqual(peak_to_dbfs(0.0), -96.0)
        self.assertAlmostEqual(peak_to_dbfs(0.5), -6.02, places=1)

    def test_obs_websocket_v5_auth_and_start_stop_over_loopback(self):
        salt = "dbdSalt123"
        challenge = "dbdChallenge456"
        password = "entity-secret"
        expected_auth = compute_obs_v5_auth(password, salt, challenge)

        received_requests: list[str] = []
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        port = srv.getsockname()[1]
        stop_srv = threading.Event()

        with tempfile.TemporaryDirectory() as tmp:
            short_clip_file = Path(tmp) / "short_match.mkv"
            short_clip_file.write_bytes(b"short-obs-clip")

            def _server_loop():
                srv.settimeout(0.4)
                while not stop_srv.is_set():
                    try:
                        conn, _ = srv.accept()
                    except TimeoutError:
                        continue
                    except OSError:
                        break
                    with conn:
                        req = conn.recv(4096).decode("latin1")
                        key_line = [ln for ln in req.splitlines() if ln.lower().startswith("sec-websocket-key:")][0]
                        ws_key = key_line.split(":", 1)[1].strip()
                        accept = base64.b64encode(
                            hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
                        ).decode("ascii")
                        conn.sendall(
                            (
                                "HTTP/1.1 101 Switching Protocols\r\n"
                                "Upgrade: websocket\r\n"
                                "Connection: Upgrade\r\n"
                                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                            ).encode("ascii")
                        )
                        conn.sendall(
                            _ws_server_text_frame(
                                {
                                    "op": 0,
                                    "d": {
                                        "obsWebSocketVersion": "5.4.2",
                                        "rpcVersion": 1,
                                        "authentication": {"challenge": challenge, "salt": salt},
                                    },
                                }
                            )
                        )
                        _op, raw_ident = recv_ws_frame(conn)
                        ident = json.loads(raw_ident.decode("utf-8"))
                        if ident["d"].get("authentication") != expected_auth:
                            conn.close()
                            continue
                        conn.sendall(_ws_server_text_frame({"op": 2, "d": {"negotiatedRpcVersion": 1}}))
                        _op, raw_req = recv_ws_frame(conn)
                        obs_req = json.loads(raw_req.decode("utf-8"))["d"]
                        rtype = obs_req["requestType"]
                        received_requests.append(rtype)
                        if rtype == "GetRecordStatus":
                            resp_data = {"outputActive": False}
                        elif rtype == "StopRecord":
                            resp_data = {"outputPath": str(short_clip_file)}
                        else:
                            resp_data = {}
                        conn.sendall(
                            _ws_server_text_frame(
                                {
                                    "op": 7,
                                    "d": {
                                        "requestType": rtype,
                                        "requestId": obs_req["requestId"],
                                        "requestStatus": {"result": True, "code": 100},
                                        "responseData": resp_data,
                                    },
                                }
                            )
                        )

            t = threading.Thread(target=_server_loop, daemon=True)
            t.start()
            try:
                frame = encode_ws_client_text("hello", mask_key=b"\x01\x02\x03\x04")
                self.assertEqual(frame[0], 0x81)

                rec = ObsRecorder(url=f"ws://127.0.0.1:{port}", password=password)
                ok, err = rec.start(min_seconds=180)
                self.assertTrue(ok, err)
                self.assertTrue(rec.is_running())
                discarded = rec.stop(wait=True, min_seconds=180)
                self.assertTrue(discarded)
                self.assertFalse(rec.is_running())
                self.assertFalse(short_clip_file.exists())
                self.assertEqual(received_requests, ["GetRecordStatus", "StartRecord", "StopRecord"])
            finally:
                stop_srv.set()
                srv.close()
                t.join(timeout=1.0)


if __name__ == "__main__":
    unittest.main()
