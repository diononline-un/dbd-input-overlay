from __future__ import annotations

import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

PALETTES = ("website", "mono", "cvd")
DEFAULT_API_URL = "https://api.entity-tracker.com"
POLL_SECONDS = 45.0

NEUTRAL_OUTCOMES = {"canceled", "surrender_draw"}
SURVIVOR_LOSS_OUTCOMES = {"died", "bledout", "sacrificed", "dc", "ragequit", "surrender_loss"}
HEADER_SAFE_RE = re.compile(r"^[A-Za-z0-9._:-]+$")

_SECRET = None
_SCHEMA = None
_LEGACY_SCHEMA = None
_PY_KEYRING = None
try:
    import gi

    gi.require_version("Secret", "1")
    from gi.repository import Secret as _Secret

    _SECRET = _Secret
    _SCHEMA = _Secret.Schema.new(
        "io.github.entitytracker.EntityTrackerHud",
        _Secret.SchemaFlags.NONE,
        {"service": _Secret.SchemaAttributeType.STRING},
    )
    _LEGACY_SCHEMA = _Secret.Schema.new(
        "io.github.diononline.DbdInputOverlay",
        _Secret.SchemaFlags.NONE,
        {"service": _Secret.SchemaAttributeType.STRING},
    )
except (ImportError, ValueError):
    try:
        import keyring as _keyring  # type: ignore[import-not-found]

        _PY_KEYRING = _keyring
    except ImportError:
        pass


class HistoryError(Exception):
    def __init__(self, message: str, retry_after: float = 0.0) -> None:
        super().__init__(message)
        self.retry_after = retry_after


@dataclass(frozen=True)
class HistoryCell:
    match_id: str
    role: str
    result: str
    day: tuple[int, int, int] | None = None


@dataclass(frozen=True)
class HistorySnapshot:
    cells: tuple[HistoryCell, ...] = ()
    status: str = ""
    has_token: bool = False

    @property
    def wins(self) -> int:
        return sum(1 for cell in self.cells if cell.result == "win")

    @property
    def draws(self) -> int:
        return sum(1 for cell in self.cells if cell.result == "draw")

    @property
    def losses(self) -> int:
        return sum(1 for cell in self.cells if cell.result == "loss")


def normalize_token(raw: str) -> str:
    value = raw.strip()
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    return value


_KEYRING_SERVICE = "io.github.entitytracker.EntityTrackerHud"
_LEGACY_KEYRING_SERVICE = "io.github.diononline.DbdInputOverlay"


def has_keyring() -> bool:
    return (_SECRET is not None and _SCHEMA is not None) or (_PY_KEYRING is not None)


def load_api_token() -> str:
    if _SECRET is not None and _SCHEMA is not None:
        for schema in (_SCHEMA, _LEGACY_SCHEMA):
            if schema is None:
                continue
            try:
                stored = _SECRET.password_lookup_sync(schema, {"service": "entity-tracker"}, None)
                if stored:
                    return normalize_token(stored)
            except Exception:
                pass
    elif _PY_KEYRING is not None:
        for svc in (_KEYRING_SERVICE, _LEGACY_KEYRING_SERVICE):
            try:
                stored = _PY_KEYRING.get_password(svc, "entity-tracker")
                if stored:
                    return normalize_token(stored)
            except Exception:
                pass
    return normalize_token(os.environ.get("ENTITY_TRACKER_TOKEN", ""))


def store_api_token(raw: str) -> bool:
    token = normalize_token(raw)
    if not token:
        return clear_api_token()
    if _SECRET is not None and _SCHEMA is not None:
        try:
            return bool(
                _SECRET.password_store_sync(
                    _SCHEMA,
                    {"service": "entity-tracker"},
                    _SECRET.COLLECTION_DEFAULT,
                    "Entity Tracker HUD – API Token",
                    token,
                    None,
                )
            )
        except Exception:
            return False
    if _PY_KEYRING is not None:
        try:
            _PY_KEYRING.set_password(_KEYRING_SERVICE, "entity-tracker", token)
            return True
        except Exception:
            return False
    return False


def clear_api_token() -> bool:
    if _SECRET is not None and _SCHEMA is not None:
        ok = False
        for schema in (_SCHEMA, _LEGACY_SCHEMA):
            if schema is None:
                continue
            try:
                _SECRET.password_clear_sync(schema, {"service": "entity-tracker"}, None)
                ok = True
            except Exception:
                pass
        return ok
    if _PY_KEYRING is not None:
        for svc in (_KEYRING_SERVICE, _LEGACY_KEYRING_SERVICE):
            try:
                _PY_KEYRING.delete_password(svc, "entity-tracker")
            except Exception:
                pass
        return True
    return False


def validate_api_url(url: str) -> str:
    base = (url.strip() or DEFAULT_API_URL).rstrip("/")
    parsed = urllib.parse.urlparse(base)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host:
        return base
    if parsed.scheme == "http" and host in ("localhost", "127.0.0.1", "::1"):
        return base
    raise HistoryError("API-URL muss HTTPS verwenden (oder localhost).")


def _local_day(played_at: object) -> tuple[int, int, int] | None:
    if played_at is None or isinstance(played_at, bool):
        return None
    try:
        ts = float(str(played_at))
        if ts <= 0:
            return None
        if ts > 1e11:
            ts /= 1000.0
        dt = datetime.fromtimestamp(ts)
        return (dt.year, dt.month, dt.day)
    except (ValueError, OSError, OverflowError):
        pass
    if isinstance(played_at, str):
        try:
            dt = datetime.fromisoformat(played_at.replace("Z", "+00:00")).astimezone()
            return (dt.year, dt.month, dt.day)
        except ValueError:
            return None
    return None


def classify_match(row: dict) -> HistoryCell | None:
    outcome = row.get("outcome")
    if outcome in NEUTRAL_OUTCOMES:
        return None

    role = row.get("role") or row.get("self_role")
    if role == "survivor":
        escaped = row.get("escaped") if "escaped" in row else row.get("self_escaped")
        if escaped is True or outcome == "escaped":
            result = "win"
        elif escaped is False or outcome in SURVIVOR_LOSS_OUTCOMES:
            result = "loss"
        else:
            return None
    elif role == "killer":
        kills_raw = row.get("kills") if "kills" in row else row.get("self_kills")
        if kills_raw is None or isinstance(kills_raw, bool):
            return None
        try:
            kills = int(kills_raw)
        except (TypeError, ValueError):
            return None
        if kills < 0:
            return None
        is_2v8 = bool(row.get("is_2v8")) or row.get("game_mode") == "Calamari"
        half = 4 if is_2v8 else 2
        result = "win" if kills > half else "draw" if kills == half else "loss"
    else:
        return None

    return HistoryCell(
        match_id=str(row.get("match_id") or ""),
        role=role,
        result=result,
        day=_local_day(row.get("played_at")),
    )


def parse_matches(payload: dict, limit: int) -> list[HistoryCell]:
    raw_matches = payload.get("matches")
    if not isinstance(raw_matches, list):
        return []
    cells: list[HistoryCell] = []
    target = max(1, int(limit))
    for item in raw_matches:
        if not isinstance(item, dict):
            continue
        cell = classify_match(item)
        if cell is not None:
            cells.append(cell)
            if len(cells) >= target:
                break
    return cells


def fetch_matches(
    token: str,
    limit: int,
    api_url: str = DEFAULT_API_URL,
    timeout: float = 8.0,
) -> list[HistoryCell]:
    clean = normalize_token(token)
    if not clean or not HEADER_SAFE_RE.fullmatch(clean):
        raise HistoryError("Ungültiges Token-Format (erwartet et_…).")
    base = validate_api_url(api_url)
    fetch_limit = min(100, max(int(limit) + 15, 30))
    url = f"{base}/api/v1/matches?limit={fetch_limit}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {clean}",
            "Accept": "application/json",
            "User-Agent": "entity-tracker-hud/0.6",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = str(body.get("error") or "")
        except Exception:
            pass
        if exc.code == 401:
            raise HistoryError("API-Token ungültig oder widerrufen (401).") from exc
        if exc.code == 403:
            if detail == "scope_required":
                raise HistoryError("Token braucht Scope read:matches (403).") from exc
            if detail == "token_requires_supporter":
                raise HistoryError("API-Zugriff erfordert Supporter-Status (403).") from exc
            raise HistoryError("Zugriff verweigert (403).") from exc
        if exc.code == 429:
            retry = 0.0
            try:
                retry = float(exc.headers.get("Retry-After") or 0.0)
            except ValueError:
                pass
            raise HistoryError("Rate-Limit erreicht (429).", retry_after=retry) from exc
        raise HistoryError(f"Entity Tracker Fehler ({exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HistoryError("Entity Tracker nicht erreichbar.") from exc
    except json.JSONDecodeError as exc:
        raise HistoryError("Ungültige API-Antwort.") from exc

    if not isinstance(data, dict):
        raise HistoryError("Ungültige API-Antwort.")
    return parse_matches(data, limit)


def demo_cells(limit: int) -> list[HistoryCell]:
    pattern = (
        ("survivor", "loss", (2026, 12, 17)),
        ("survivor", "loss", (2026, 12, 17)),
        ("survivor", "win", (2026, 12, 17)),
        ("survivor", "win", (2026, 12, 17)),
        ("survivor", "loss", (2026, 12, 17)),
        ("survivor", "win", (2026, 12, 17)),
        ("survivor", "loss", (2026, 12, 16)),
        ("survivor", "win", (2026, 12, 16)),
        ("survivor", "win", (2026, 12, 16)),
        ("survivor", "win", (2026, 12, 16)),
        ("killer", "draw", (2026, 12, 16)),
        ("killer", "loss", (2026, 12, 16)),
        ("killer", "win", (2026, 12, 16)),
    )
    count = max(1, int(limit))
    return [
        HistoryCell(match_id=f"demo-{idx}", role=role, result=result, day=day)
        for idx, (role, result, day) in (
            (i, pattern[i % len(pattern)]) for i in range(count)
        )
    ]


class HistoryPoller:
    def __init__(
        self,
        token: str,
        limit: int,
        api_url: str = DEFAULT_API_URL,
        on_update: Callable[[], None] | None = None,
        demo: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._token = normalize_token(token)
        self._limit = max(1, int(limit))
        self._api_url = api_url
        self._on_update = on_update
        self._demo = demo
        self._cells: tuple[HistoryCell, ...] = ()
        self._status = ""
        self._thread: threading.Thread | None = None

    def snapshot(self) -> HistorySnapshot:
        with self._lock:
            return HistorySnapshot(
                cells=self._cells,
                status=self._status,
                has_token=bool(self._token) or self._demo,
            )

    def start(self) -> None:
        if self._demo:
            self._apply_demo()
            return
        if self._thread is not None:
            return
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="entity-tracker-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    def configure(self, *, token: str | None = None, limit: int | None = None, api_url: str | None = None) -> None:
        changed = False
        with self._lock:
            if token is not None:
                clean = normalize_token(token)
                if clean != self._token:
                    self._token = clean
                    if not clean:
                        self._cells = ()
                        self._status = "Kein API-Token gespeichert."
                    else:
                        self._status = "Lade Matches…"
                    changed = True
            if limit is not None:
                new_limit = max(1, int(limit))
                if new_limit != self._limit:
                    self._limit = new_limit
                    changed = True
            if api_url is not None and api_url != self._api_url:
                self._api_url = api_url
                changed = True

        if self._demo:
            self._apply_demo()
            return
        if changed:
            self._notify()
            self._wake.set()

    def refresh_now(self) -> None:
        if self._demo:
            self._apply_demo()
            return
        self._wake.set()

    def _apply_demo(self) -> None:
        with self._lock:
            cells = tuple(demo_cells(self._limit))
            self._cells = cells
            self._status = f"Demo · {len(cells)} Matches"
        self._notify()

    def _notify(self) -> None:
        if self._on_update is not None:
            self._on_update()

    def _run(self) -> None:
        while not self._stop:
            with self._lock:
                token = self._token
                limit = self._limit
                api_url = self._api_url

            wait_seconds = POLL_SECONDS
            if not token:
                with self._lock:
                    self._cells = ()
                    self._status = "Kein API-Token gespeichert."
                self._notify()
            else:
                try:
                    # shortcut: fetches up to 100 rows per poll; paginate if limit > 85 is ever needed
                    cells = tuple(fetch_matches(token, limit, api_url=api_url))
                    with self._lock:
                        if token == self._token:
                            self._cells = cells
                            self._status = f"Verbunden · {len(cells)} Matches geladen"
                    self._notify()
                except HistoryError as exc:
                    if exc.retry_after > 0:
                        wait_seconds = max(POLL_SECONDS, min(300.0, exc.retry_after))
                    with self._lock:
                        if token == self._token:
                            self._status = str(exc)
                    self._notify()

            self._wake.wait(timeout=wait_seconds)
            self._wake.clear()
