from __future__ import annotations

import difflib
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .chase import F_KEYS


def _resolve_default_catalog() -> Path:
    here = Path(__file__).resolve().parent / "data" / "maps_callouts.json"
    if here.is_file():
        return here
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "dbd_overlay" / "data" / "maps_callouts.json"
        if bundled.is_file():
            return bundled
    return here


DEFAULT_CATALOG_PATH = _resolve_default_catalog()

PICKER_OPEN_TIMEOUT_SEC = 4.0
PICKER_TYPE_TIMEOUT_SEC = 3.5

_ROMAN_TO_LABEL: dict[str, str] = {
    "I": "I",
    "II": "II",
    "III": "III",
    "IV": "IV",
    "V": "V",
}
_ROMAN_RE = re.compile(r"\b(III|II|IV|V|I)\b")
_CARDINAL_FLIP: dict[str, str] = {
    "N": "S",
    "S": "N",
    "E": "W",
    "W": "E",
    "NE": "SW",
    "SW": "NE",
    "NW": "SE",
    "SE": "NW",
}
_UI_NOISE_RE = re.compile(
    r"\b(?:BACK|ESC|THROW|DROP|RESUME|LEAVE|MATCH|DETAILS|OFFERINGS|SETTINGS|PING|FPS|PRESS|HOLD)\b",
    re.IGNORECASE,
)
_PIPE_LIKE_RE = re.compile(r"(?:\s+[l|!]\s+|\s*\|\s*)")
_NON_ALNUM_RE = re.compile(r"[^A-Z0-9\s|]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_LEADING_CLOCK_RE = re.compile(r"^(?:1[0-2]|[1-9])\s+")


@dataclass(frozen=True)
class CalloutDef:
    clock: int
    label: str
    short: str
    x: float
    y: float
    role: str = "landmark"


@dataclass(frozen=True)
class StructureDef:
    kind: str
    label: str = ""
    sublabel: str = ""
    rect: tuple[float, float, float, float] | None = None
    pos: tuple[float, float] | None = None
    window: str = ""
    pallet: str = ""


@dataclass(frozen=True)
class MapFloorDef:
    id: str
    label: str
    outline: tuple[tuple[float, float], ...]
    structures: tuple[StructureDef, ...]
    callouts: tuple[CalloutDef, ...]


@dataclass(frozen=True)
class MapVariantDef:
    id: str
    label: str
    title: str
    pool: str
    size_sqt: int
    size_m2: int
    aspect: tuple[float, float]
    orientation: str
    floors: tuple[MapFloorDef, ...]


@dataclass(frozen=True)
class MapDef:
    slug: str
    bhvr_id: str
    bhvr_ids: tuple[str, ...]
    realm_id: str
    name: str
    de_name: str
    aliases: tuple[str, ...]
    indoor: bool
    release_patch: str
    variants: tuple[MapVariantDef, ...]


@dataclass(frozen=True)
class RealmDef:
    id: str
    wiki_id: int
    abbr: str
    name: str
    de_name: str
    short_name: str
    aliases: tuple[str, ...]
    maps: tuple[MapDef, ...] = ()


@dataclass(frozen=True)
class MapCatalog:
    version: str
    brand: str
    source: str
    realms: tuple[RealmDef, ...]
    maps: tuple[MapDef, ...]


@dataclass(frozen=True)
class OcrMatch:
    realm_idx: int
    map_idx: int
    variant_idx: int
    realm_only: bool = False


@dataclass(frozen=True)
class PickerItem:
    realm_idx: int
    map_idx: int
    map_name: str
    realm_short: str
    slug: str


@dataclass(frozen=True)
class MapCalloutSnapshot:
    mode: str  # "hidden", "idle", "active"
    realm: RealmDef | None = None
    map_def: MapDef | None = None
    variant: MapVariantDef | None = None
    variant_pos: int = 0
    variant_total: int = 0
    floors: tuple[MapFloorDef, ...] = ()
    orientation: str = ""
    flipped_180: bool = False
    hidden_in_match: bool = False
    realm_only: bool = False
    picker_open: bool = False
    picker_query: str = ""
    picker_remaining: float = 0.0
    picker_timeout: float = PICKER_OPEN_TIMEOUT_SEC
    picker_items: tuple[PickerItem, ...] = ()


def rotate_clock_180(clock: int) -> int:
    """Shift a 1..12 clock number by +6 hours while keeping 12 at top of the dial."""
    c = max(1, min(12, int(clock)))
    return ((c + 5) % 12) + 1


def flip_cardinal_180(edge: str) -> str:
    clean = edge.strip().upper()
    return _CARDINAL_FLIP.get(clean, clean)


def flip_orientation_180(text: str) -> str:
    if not text:
        return ""

    def _swap(match: re.Match[str]) -> str:
        num = int(match.group(1))
        if 1 <= num <= 12:
            return str(rotate_clock_180(num))
        return match.group(1)

    return re.sub(r"\b(1[0-2]|[1-9])\b", _swap, text)


def format_callout_pin_text(clock: int, short: str) -> str:
    clean = _LEADING_CLOCK_RE.sub("", short.strip())
    return f"{clock} {clean}" if clean else str(clock)


def transform_floor(floor: MapFloorDef, *, flipped_180: bool = False) -> MapFloorDef:
    if not flipped_180:
        return floor

    flipped_outline = tuple((round(1.0 - x, 6), round(1.0 - y, 6)) for x, y in floor.outline)

    flipped_structures: list[StructureDef] = []
    for st in floor.structures:
        rect = None
        if st.rect is not None:
            rx, ry, rw, rh = st.rect
            rect = (round(1.0 - rx - rw, 6), round(1.0 - ry - rh, 6), rw, rh)
        pos = None
        if st.pos is not None:
            px, py = st.pos
            pos = (round(1.0 - px, 6), round(1.0 - py, 6))
        flipped_structures.append(
            StructureDef(
                kind=st.kind,
                label=st.label,
                sublabel=st.sublabel,
                rect=rect,
                pos=pos,
                window=flip_cardinal_180(st.window),
                pallet=flip_cardinal_180(st.pallet),
            )
        )

    flipped_callouts: list[CalloutDef] = []
    for co in floor.callouts:
        new_clock = rotate_clock_180(co.clock)
        clean_short = _LEADING_CLOCK_RE.sub("", co.short.strip())
        short_out = f"{new_clock} {clean_short}" if _LEADING_CLOCK_RE.match(co.short.strip()) else co.short
        flipped_callouts.append(
            CalloutDef(
                clock=new_clock,
                label=co.label,
                short=short_out,
                x=round(1.0 - co.x, 6),
                y=round(1.0 - co.y, 6),
                role=co.role,
            )
        )

    return MapFloorDef(
        id=floor.id,
        label=floor.label,
        outline=flipped_outline,
        structures=tuple(flipped_structures),
        callouts=tuple(flipped_callouts),
    )


def _parse_structure(raw: dict) -> StructureDef:
    rect: tuple[float, float, float, float] | None = None
    raw_rect = raw.get("rect")
    if isinstance(raw_rect, list | tuple) and len(raw_rect) == 4:
        rect = (float(raw_rect[0]), float(raw_rect[1]), float(raw_rect[2]), float(raw_rect[3]))
    elif isinstance(raw.get("poly"), list | tuple) and raw["poly"]:
        xs = [float(pt[0]) for pt in raw["poly"] if isinstance(pt, list | tuple) and len(pt) >= 2]
        ys = [float(pt[1]) for pt in raw["poly"] if isinstance(pt, list | tuple) and len(pt) >= 2]
        if xs and ys:
            rect = (min(xs), min(ys), max(0.02, max(xs) - min(xs)), max(0.02, max(ys) - min(ys)))

    pos: tuple[float, float] | None = None
    raw_pos = raw.get("pos")
    if isinstance(raw_pos, list | tuple) and len(raw_pos) >= 2:
        pos = (float(raw_pos[0]), float(raw_pos[1]))

    return StructureDef(
        kind=str(raw.get("kind") or "landmark"),
        label=str(raw.get("label") or ""),
        sublabel=str(raw.get("sublabel") or ""),
        rect=rect,
        pos=pos,
        window=str(raw.get("window") or ""),
        pallet=str(raw.get("pallet") or ""),
    )


def _parse_floor(raw: dict) -> MapFloorDef:
    raw_outline = raw.get("outline") or [[0.10, 0.10], [0.90, 0.10], [0.90, 0.90], [0.10, 0.90]]
    outline = tuple(
        (float(pt[0]), float(pt[1]))
        for pt in raw_outline
        if isinstance(pt, list | tuple) and len(pt) >= 2
    )
    structures = tuple(
        _parse_structure(item)
        for item in (raw.get("structures") or ())
        if isinstance(item, dict)
    )
    callouts = tuple(
        CalloutDef(
            clock=max(1, min(12, int(item.get("clock", 12)))),
            label=str(item.get("label") or ""),
            short=str(item.get("short") or item.get("label") or ""),
            x=float(item.get("x", 0.5)),
            y=float(item.get("y", 0.5)),
            role=str(item.get("role") or "landmark"),
        )
        for item in (raw.get("callouts") or ())
        if isinstance(item, dict)
    )
    return MapFloorDef(
        id=str(raw.get("id") or "ground"),
        label=str(raw.get("label") or "GROUND"),
        outline=outline or ((0.10, 0.10), (0.90, 0.10), (0.90, 0.90), (0.10, 0.90)),
        structures=structures,
        callouts=callouts,
    )


def _parse_variant(raw: dict, map_name: str) -> MapVariantDef:
    raw_aspect = raw.get("aspect") or [1.0, 1.0]
    if isinstance(raw_aspect, list | tuple) and len(raw_aspect) >= 2:
        aspect = (max(0.2, float(raw_aspect[0])), max(0.2, float(raw_aspect[1])))
    else:
        aspect = (1.0, 1.0)
    floors = tuple(
        _parse_floor(item)
        for item in (raw.get("floors") or ())
        if isinstance(item, dict)
    )
    label = str(raw.get("label") or "I")
    return MapVariantDef(
        id=str(raw.get("id") or f"{map_name.lower()}-{label.lower()}"),
        label=label,
        title=str(raw.get("title") or map_name),
        pool=str(raw.get("pool") or "standard"),
        size_sqt=int(raw.get("size_sqt") or 0),
        size_m2=int(raw.get("size_m2") or 0),
        aspect=aspect,
        orientation=str(raw.get("orientation") or ""),
        floors=floors,
    )


def parse_map_catalog(payload: dict) -> MapCatalog:
    raw_maps = payload.get("maps") or ()
    maps_by_realm: dict[str, list[MapDef]] = {}
    all_maps: list[MapDef] = []

    for item in raw_maps:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("slug") or "")
        if not name:
            continue
        variants = tuple(
            _parse_variant(v, name)
            for v in (item.get("variants") or ())
            if isinstance(v, dict)
        )
        if not variants:
            continue
        realm_id = str(item.get("realm_id") or "")
        bhvr_id = str(item.get("bhvr_id") or "")
        raw_bhvr_ids = item.get("bhvr_ids")
        if isinstance(raw_bhvr_ids, list | tuple):
            bhvr_ids = tuple(str(x) for x in raw_bhvr_ids)
        else:
            bhvr_ids = (bhvr_id,) if bhvr_id else ()
        map_def = MapDef(
            slug=str(item.get("slug") or name.lower().replace(" ", "-")),
            bhvr_id=bhvr_id,
            bhvr_ids=bhvr_ids,
            realm_id=realm_id,
            name=name,
            de_name=str(item.get("de_name") or name),
            aliases=tuple(str(a) for a in (item.get("aliases") or ())),
            indoor=bool(item.get("indoor", False)),
            release_patch=str(item.get("release_patch") or ""),
            variants=variants,
        )
        all_maps.append(map_def)
        maps_by_realm.setdefault(realm_id, []).append(map_def)

    realms: list[RealmDef] = []
    seen_realm_ids: set[str] = set()
    for r_item in payload.get("realms") or ():
        if not isinstance(r_item, dict):
            continue
        rid = str(r_item.get("id") or "")
        r_maps = tuple(maps_by_realm.get(rid, ()))
        if not rid or not r_maps:
            continue
        seen_realm_ids.add(rid)
        r_name = str(r_item.get("name") or rid)
        realms.append(
            RealmDef(
                id=rid,
                wiki_id=int(r_item.get("wiki_id") or 0),
                abbr=str(r_item.get("abbr") or ""),
                name=r_name,
                de_name=str(r_item.get("de_name") or r_name),
                short_name=str(r_item.get("short_name") or r_name),
                aliases=tuple(str(a) for a in (r_item.get("aliases") or ())),
                maps=r_maps,
            )
        )

    for rid, r_maps in maps_by_realm.items():
        if rid and rid not in seen_realm_ids and r_maps:
            realms.append(
                RealmDef(
                    id=rid,
                    wiki_id=0,
                    abbr="",
                    name=rid.replace("-", " ").title(),
                    de_name=rid.replace("-", " ").title(),
                    short_name=rid.replace("-", " ").title(),
                    aliases=(),
                    maps=tuple(r_maps),
                )
            )

    return MapCatalog(
        version=str(payload.get("version") or "1.0"),
        brand=str(payload.get("brand") or "ENTITY TRACKER"),
        source=str(payload.get("source") or ""),
        realms=tuple(realms),
        maps=tuple(all_maps),
    )


def load_map_catalog(path: Path | None = None) -> MapCatalog:
    target = path or DEFAULT_CATALOG_PATH
    payload = json.loads(target.read_text(encoding="utf-8"))
    return parse_map_catalog(payload)


def _norm_phrase(text: str) -> str:
    clean = text.replace("’", "'").replace("`", "'").replace("-", " ")
    clean = clean.upper()
    clean = (
        clean.replace("Ä", "AE")
        .replace("Ö", "OE")
        .replace("Ü", "UE")
        .replace("ß", "SS")
        .replace("É", "E")
        .replace("È", "E")
    )
    clean = re.sub(r"[^A-Z0-9\s]+", " ", clean)
    return _MULTI_SPACE_RE.sub(" ", clean).strip()


def _strip_article(phrase: str) -> str:
    for prefix in ("THE ", "DAS ", "DER ", "DIE "):
        if phrase.startswith(prefix) and len(phrase) > len(prefix) + 3:
            return phrase[len(prefix) :]
    return phrase


def _normalize_ocr_segments(raw_text: str) -> tuple[str, tuple[str, ...]]:
    if not raw_text or not raw_text.strip():
        return "", ()
    pre = raw_text.replace("\r", "\n")
    pre = _PIPE_LIKE_RE.sub(" | ", pre)
    pre = pre.replace("’", "'").replace("`", "'").replace("-", " ")
    pre = pre.upper()
    pre = (
        pre.replace("Ä", "AE")
        .replace("Ö", "OE")
        .replace("Ü", "UE")
        .replace("ß", "SS")
        .replace("É", "E")
        .replace("È", "E")
    )
    raw_parts = re.split(r"[\n|]+", pre)
    segments: list[str] = []
    for part in raw_parts:
        cleaned = _UI_NOISE_RE.sub(" ", part)
        cleaned = _NON_ALNUM_RE.sub(" ", cleaned)
        cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
        if len(cleaned) >= 2:
            segments.append(cleaned)
    full = " ".join(segments)
    return full, tuple(segments)


def _phrase_match_score(phrase: str, full_text: str, segments: tuple[str, ...]) -> float:
    if not phrase or len(phrase) < 3 or not full_text:
        return 0.0

    # Exact word-bounded substring match gets highest confidence, scaled slightly by length
    # so "RACCOON CITY POLICE STATION EAST WING" always beats "RACCOON CITY".
    pattern = rf"\b{re.escape(phrase)}\b"
    if re.search(pattern, full_text):
        return 1.0 + min(0.25, len(phrase) * 0.004)

    stripped = _strip_article(phrase)
    if stripped != phrase and len(stripped) >= 4:
        if re.search(rf"\b{re.escape(stripped)}\b", full_text):
            return 0.98 + min(0.22, len(stripped) * 0.004)

    target = stripped
    target_words = target.split()
    best = 0.0

    for seg in (full_text, *segments):
        if not seg:
            continue
        # Truncated banner fade / crop prefix match, e.g. "YAMAOKA E" for "YAMAOKA ESTATE"
        if len(seg) >= 7 and target.startswith(seg) and len(seg) >= len(target) * 0.52:
            best = max(best, 0.86)
        seg_words = seg.split()
        # Check prefix starting at any word in segment (e.g. noise token before "YAMAOKA E")
        for idx in range(len(seg_words)):
            tail = " ".join(seg_words[idx:])
            if len(tail) >= 7 and target.startswith(tail) and len(tail) >= len(target) * 0.52:
                best = max(best, 0.85)

        win_sizes = {len(target_words), max(1, len(target_words) - 1), len(target_words) + 1}
        for wsize in win_sizes:
            if wsize > len(seg_words):
                if len(seg) >= 6:
                    ratio = difflib.SequenceMatcher(None, target, seg).ratio()
                    if ratio >= 0.80:
                        best = max(best, ratio * 0.92)
                continue
            for start in range(len(seg_words) - wsize + 1):
                chunk = " ".join(seg_words[start : start + wsize])
                if len(chunk) < 5:
                    continue
                ratio = difflib.SequenceMatcher(None, target, chunk).ratio()
                if ratio >= 0.80:
                    best = max(best, ratio * 0.95 + min(0.05, len(target) * 0.001))

    return best


def _resolve_variant_index(map_def: MapDef, full_text: str, segments: tuple[str, ...]) -> int:
    if len(map_def.variants) <= 1:
        return 0

    # 1. Check explicit variant title match (e.g. "Coal Tower II", "Badham Preschool III")
    best_idx = 0
    best_len = 0
    for idx, var in enumerate(map_def.variants):
        vtitle = _norm_phrase(var.title)
        if vtitle and vtitle != _norm_phrase(map_def.name):
            if re.search(rf"\b{re.escape(vtitle)}\b", full_text) and len(vtitle) > best_len:
                best_idx = idx
                best_len = len(vtitle)
    if best_len > 0:
        return best_idx

    # 2. Check Roman numeral token right after map name or at end of first segment
    label_to_idx = {v.label.upper(): i for i, v in enumerate(map_def.variants)}
    for base in (_norm_phrase(map_def.name), _norm_phrase(map_def.de_name)):
        if not base:
            continue
        m = re.search(rf"\b{re.escape(base)}\s+(III|II|IV|V|I)\b", full_text)
        if m:
            roman = _ROMAN_TO_LABEL.get(m.group(1), "")
            if roman in label_to_idx:
                return label_to_idx[roman]

    if segments:
        m = _ROMAN_RE.search(segments[0])
        if m and segments[0].endswith(m.group(1)):
            roman = _ROMAN_TO_LABEL.get(m.group(1), "")
            if roman in label_to_idx:
                return label_to_idx[roman]

    return 0


def match_ocr_banner(raw_text: str, catalog: MapCatalog) -> OcrMatch | None:
    """Fuzzy-match noisy DBD spawn-banner OCR text against maps, variants, and realms."""
    full_text, segments = _normalize_ocr_segments(raw_text)
    if len(full_text) < 4 or not catalog.realms:
        return None

    # Pre-collect realm phrases so a map alias identical to its realm name (e.g. "silent hill")
    # does not masquerade as a specific map match on multi-map realms.
    realm_scores: list[float] = []
    realm_phrase_sets: list[set[str]] = []
    for realm in catalog.realms:
        r_phrases = {
            _norm_phrase(realm.name),
            _strip_article(_norm_phrase(realm.name)),
            _norm_phrase(realm.de_name),
            _strip_article(_norm_phrase(realm.de_name)),
            _norm_phrase(realm.short_name),
        }
        for alias in realm.aliases:
            ap = _norm_phrase(alias)
            if len(ap) >= 4:
                r_phrases.add(ap)
        r_phrases.discard("")
        realm_phrase_sets.append(r_phrases)
        r_best = max((_phrase_match_score(p, full_text, segments) for p in r_phrases), default=0.0)
        realm_scores.append(r_best)

    best_map_score = 0.0
    best_map_coords: tuple[int, int] | None = None

    for r_idx, realm in enumerate(catalog.realms):
        r_phrases = realm_phrase_sets[r_idx]
        r_bonus = 0.04 if realm_scores[r_idx] >= 0.84 else 0.0
        for m_idx, map_def in enumerate(realm.maps):
            primary_phrases = {
                _norm_phrase(map_def.name),
                _strip_article(_norm_phrase(map_def.name)),
                _norm_phrase(map_def.de_name),
                _strip_article(_norm_phrase(map_def.de_name)),
            }
            for var in map_def.variants:
                vt = _norm_phrase(var.title)
                if vt:
                    primary_phrases.add(vt)
            primary_phrases.discard("")

            m_score = max(
                (_phrase_match_score(p, full_text, segments) for p in primary_phrases),
                default=0.0,
            )

            for alias in map_def.aliases:
                ap = _norm_phrase(alias)
                if len(ap) < 4:
                    continue
                if len(realm.maps) > 1 and ap in r_phrases:
                    continue
                # Aliases score slightly lower than primary map titles
                a_score = _phrase_match_score(ap, full_text, segments) * 0.91
                if a_score > m_score:
                    m_score = a_score

            if m_score >= 0.76:
                total = m_score + r_bonus
                if total > best_map_score:
                    best_map_score = total
                    best_map_coords = (r_idx, m_idx)

    if best_map_coords is not None:
        r_idx, m_idx = best_map_coords
        map_def = catalog.realms[r_idx].maps[m_idx]
        v_idx = _resolve_variant_index(map_def, full_text, segments)
        return OcrMatch(realm_idx=r_idx, map_idx=m_idx, variant_idx=v_idx, realm_only=False)

    # Fallback: realm-only match (e.g. truncated "» 'YAMAOKA E \" BACK [ESC]")
    best_r_idx = max(range(len(realm_scores)), key=lambda i: realm_scores[i])
    if realm_scores[best_r_idx] >= 0.80:
        only_one_map = len(catalog.realms[best_r_idx].maps) == 1
        return OcrMatch(
            realm_idx=best_r_idx,
            map_idx=0,
            variant_idx=0,
            realm_only=not only_one_map,
        )

    return None


class MapCalloutState:
    """Platform-neutral state machine for Comp Clock Callout Maps & Numpad/F5 controls."""

    def __init__(
        self,
        catalog: MapCatalog | None = None,
        *,
        include_custom_variants: bool = True,
    ) -> None:
        self.catalog = catalog or load_map_catalog()
        self.include_custom_variants: bool = include_custom_variants
        self.active: bool = False
        self.realm_idx: int = 0
        self.map_idx: int = 0
        self.variant_idx: int = 0
        self.realm_only: bool = False
        self.flipped_180: bool = False
        self.hidden_in_match: bool = False
        self.picker_open: bool = False
        self.picker_query: str = ""
        self._picker_deadline: float = 0.0
        self._picker_timeout_span: float = PICKER_OPEN_TIMEOUT_SEC
        self._hotkey_sources: dict[str, set[str]] = {}
        self._mod_sources: dict[str, set[str]] = {}

    def _allowed_variants(self, map_def: MapDef) -> list[int]:
        if not map_def.variants:
            return [0]
        if self.include_custom_variants:
            return list(range(len(map_def.variants)))
        std = [idx for idx, v in enumerate(map_def.variants) if v.pool == "standard"]
        return std or [0]

    def set_include_custom_variants(self, enabled: bool) -> bool:
        if self.include_custom_variants == enabled:
            return False
        self.include_custom_variants = enabled
        if self.catalog.realms:
            map_def = self.catalog.realms[self.realm_idx].maps[self.map_idx]
            allowed = self._allowed_variants(map_def)
            if self.variant_idx not in allowed:
                self.variant_idx = allowed[0]
        return True

    def select_map(
        self,
        realm_idx: int,
        map_idx: int = 0,
        variant_idx: int = 0,
        *,
        realm_only: bool = False,
    ) -> bool:
        if not self.catalog.realms:
            return False
        r_idx = max(0, min(len(self.catalog.realms) - 1, int(realm_idx)))
        realm = self.catalog.realms[r_idx]
        m_idx = max(0, min(len(realm.maps) - 1, int(map_idx)))
        map_def = realm.maps[m_idx]
        allowed = self._allowed_variants(map_def)
        v_idx = int(variant_idx) if int(variant_idx) in allowed else allowed[0]

        self.realm_idx = r_idx
        self.map_idx = m_idx
        self.variant_idx = v_idx
        self.active = True
        self.realm_only = realm_only
        self.hidden_in_match = False
        self.flipped_180 = False
        return True

    def select_by_slug(self, slug: str, variant_idx: int = 0) -> bool:
        for r_idx, realm in enumerate(self.catalog.realms):
            for m_idx, map_def in enumerate(realm.maps):
                if map_def.slug == slug:
                    return self.select_map(r_idx, m_idx, variant_idx)
        return False

    def apply_ocr_match(self, match: OcrMatch) -> bool:
        return self.select_map(
            match.realm_idx,
            match.map_idx,
            match.variant_idx,
            realm_only=match.realm_only,
        )

    def reset_idle(self) -> bool:
        changed = (
            self.active
            or self.hidden_in_match
            or self.flipped_180
            or self.picker_open
            or bool(self.picker_query)
        )
        self.active = False
        self.realm_only = False
        self.hidden_in_match = False
        self.flipped_180 = False
        self.picker_open = False
        self.picker_query = ""
        return changed

    def on_lobby_return(self) -> bool:
        return self.reset_idle()

    def seed_demo(self) -> None:
        if not self.select_by_slug("coal-tower", 0):
            self.select_map(0, 0, 0)

    def handle_modifier(self, name: str, pressed: bool, source: str = "default") -> None:
        if pressed:
            self._mod_sources.setdefault(name, set()).add(source)
            return
        sources = self._mod_sources.get(name)
        if sources is None:
            return
        sources.discard(source)
        if not sources:
            self._mod_sources.pop(name, None)

    def handle_hotkey(
        self,
        key: str,
        pressed: bool,
        source: str = "default",
        *,
        picker_key: str = "F5",
        now: float | None = None,
    ) -> str | None:
        if key not in F_KEYS:
            return None
        if not pressed:
            sources = self._hotkey_sources.get(key)
            if sources is not None:
                sources.discard(source)
                if not sources:
                    self._hotkey_sources.pop(key, None)
            return None

        sources = self._hotkey_sources.setdefault(key, set())
        was_down = bool(sources)
        sources.add(source)
        if was_down or self._mod_sources:
            return None

        if key == picker_key:
            ts = time.monotonic() if now is None else now
            return self.toggle_picker(ts)
        return None

    def toggle_picker(self, now: float | None = None) -> str:
        ts = time.monotonic() if now is None else now
        if self.picker_open:
            self.picker_open = False
            self.picker_query = ""
            return "picker_close"
        self.picker_open = True
        self.picker_query = ""
        self._picker_timeout_span = PICKER_OPEN_TIMEOUT_SEC
        self._picker_deadline = ts + PICKER_OPEN_TIMEOUT_SEC
        return "picker_open"

    def tick(self, now: float | None = None) -> bool:
        if not self.picker_open:
            return False
        ts = time.monotonic() if now is None else now
        if ts >= self._picker_deadline:
            self.picker_open = False
            self.picker_query = ""
            return True
        return False

    def filtered_maps(self, limit: int = 5) -> tuple[PickerItem, ...]:
        q_raw = self.picker_query.strip()
        q = _norm_phrase(q_raw)
        q_tokens = q.split()
        scored: list[tuple[int, int, int, PickerItem]] = []

        for r_idx, realm in enumerate(self.catalog.realms):
            r_norm = _norm_phrase(realm.name)
            r_de = _norm_phrase(realm.de_name)
            r_short = _norm_phrase(realm.short_name)
            r_aliases = tuple(_norm_phrase(a) for a in realm.aliases)

            for m_idx, map_def in enumerate(realm.maps):
                item = PickerItem(
                    realm_idx=r_idx,
                    map_idx=m_idx,
                    map_name=map_def.name,
                    realm_short=realm.short_name,
                    slug=map_def.slug,
                )
                if not q:
                    scored.append((0, r_idx, m_idx, item))
                    continue

                m_norm = _norm_phrase(map_def.name)
                m_de = _norm_phrase(map_def.de_name)
                m_aliases = tuple(_norm_phrase(a) for a in map_def.aliases)
                haystack = " ".join((m_norm, m_de, *m_aliases, r_norm, r_de, r_short, *r_aliases))

                rank: int | None = None
                if m_norm.startswith(q) or m_de.startswith(q):
                    rank = 0
                elif any(w.startswith(q) for w in m_norm.split()) or any(
                    w.startswith(q) for w in m_de.split()
                ):
                    rank = 1
                elif q in m_norm or q in m_de:
                    rank = 2
                elif any(a.startswith(q) or q in a for a in m_aliases):
                    rank = 3
                elif (
                    r_short.startswith(q)
                    or q in r_short
                    or q in r_norm
                    or q in r_de
                    or any(q in a for a in r_aliases)
                ):
                    rank = 4
                elif q_tokens and all(tok in haystack for tok in q_tokens):
                    rank = 5

                if rank is not None:
                    scored.append((rank, r_idx, m_idx, item))

        scored.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
        return tuple(entry[3] for entry in scored[: max(1, int(limit))])

    def handle_picker_input(self, token: str, now: float | None = None) -> bool:
        if not self.picker_open:
            return False
        ts = time.monotonic() if now is None else now
        key = token.upper()

        if key == "ESC":
            self.picker_open = False
            self.picker_query = ""
            return True

        if key == "ENTER":
            matches = self.filtered_maps(limit=5)
            if matches:
                chosen = matches[0]
                self.select_map(chosen.realm_idx, chosen.map_idx, 0)
            self.picker_open = False
            self.picker_query = ""
            return True

        if key in ("1", "2", "3", "4", "5", "KP1", "KP2", "KP3", "KP4", "KP5"):
            pick_idx = int(key[-1]) - 1
            matches = self.filtered_maps(limit=5)
            if 0 <= pick_idx < len(matches):
                chosen = matches[pick_idx]
                self.select_map(chosen.realm_idx, chosen.map_idx, 0)
                self.picker_open = False
                self.picker_query = ""
                return True
            self._picker_timeout_span = PICKER_TYPE_TIMEOUT_SEC
            self._picker_deadline = ts + PICKER_TYPE_TIMEOUT_SEC
            return False

        if key == "BACKSPACE":
            self.picker_query = self.picker_query[:-1]
            self._picker_timeout_span = PICKER_TYPE_TIMEOUT_SEC
            self._picker_deadline = ts + PICKER_TYPE_TIMEOUT_SEC
            return True

        if key == "SPACE":
            if self.picker_query and not self.picker_query.endswith(" "):
                self.picker_query += " "
            self._picker_timeout_span = PICKER_TYPE_TIMEOUT_SEC
            self._picker_deadline = ts + PICKER_TYPE_TIMEOUT_SEC
            return True

        if len(key) == 1 and "A" <= key <= "Z":
            if len(self.picker_query) < 28:
                self.picker_query += key
            self._picker_timeout_span = PICKER_TYPE_TIMEOUT_SEC
            self._picker_deadline = ts + PICKER_TYPE_TIMEOUT_SEC
            return True

        return False

    def handle_numpad(self, key: str, now: float | None = None) -> str | None:
        ts = time.monotonic() if now is None else now
        token = key.upper()

        if self.picker_open:
            if token in ("KP1", "KP2", "KP3", "KP4", "KP5"):
                return "selected" if self.handle_picker_input(token, ts) else None
            if token == "KPDOT":
                self.toggle_picker(ts)
                return "picker_close"
            if token == "KPENTER":
                if self.picker_query.strip():
                    self.handle_picker_input("ENTER", ts)
                    return "selected"
                self.toggle_picker(ts)
                return "picker_close"

        if token in ("KPDOT", "KPENTER"):
            return self.toggle_picker(ts)

        if token == "KP8":
            return "rescan"

        if token == "KP2":
            self.reset_idle()
            return "idle"

        if token == "KP0":
            self.hidden_in_match = not self.hidden_in_match
            return "hidden_toggled"

        if token == "KP5":
            if not self.active and self.catalog.realms:
                self.select_map(self.realm_idx, self.map_idx, self.variant_idx)
            self.flipped_180 = not self.flipped_180
            return "flipped"

        if not self.catalog.realms:
            return None

        if token in ("KP7", "KP9"):
            step = -1 if token == "KP7" else 1
            if not self.active:
                next_r = 0 if step > 0 else len(self.catalog.realms) - 1
            else:
                next_r = (self.realm_idx + step) % len(self.catalog.realms)
            self.select_map(next_r, 0, 0)
            return "realm_changed"

        if token in ("KP4", "KP6"):
            step = -1 if token == "KP4" else 1
            realm = self.catalog.realms[self.realm_idx]
            if not self.active:
                next_m = 0 if step > 0 else len(realm.maps) - 1
            else:
                next_m = (self.map_idx + step) % len(realm.maps)
            self.select_map(self.realm_idx, next_m, 0)
            return "map_changed"

        if token in ("KP1", "KP3"):
            step = -1 if token == "KP1" else 1
            realm = self.catalog.realms[self.realm_idx]
            map_def = realm.maps[self.map_idx]
            allowed = self._allowed_variants(map_def)
            if not self.active:
                next_v = allowed[0]
            else:
                cur_pos = allowed.index(self.variant_idx) if self.variant_idx in allowed else 0
                next_v = allowed[(cur_pos + step) % len(allowed)]
            self.variant_idx = next_v
            self.active = True
            self.realm_only = False
            self.hidden_in_match = False
            return "variant_changed"

        return None

    def snapshot(self, now: float | None = None) -> MapCalloutSnapshot:
        ts = time.monotonic() if now is None else now
        self.tick(ts)

        picker_rem = max(0.0, self._picker_deadline - ts) if self.picker_open else 0.0
        picker_items = self.filtered_maps(limit=5) if self.picker_open else ()

        if self.hidden_in_match and not self.picker_open:
            return MapCalloutSnapshot(
                mode="hidden",
                flipped_180=self.flipped_180,
                hidden_in_match=True,
            )

        if not self.active or not self.catalog.realms:
            return MapCalloutSnapshot(
                mode="idle",
                hidden_in_match=self.hidden_in_match,
                picker_open=self.picker_open,
                picker_query=self.picker_query,
                picker_remaining=picker_rem,
                picker_timeout=self._picker_timeout_span,
                picker_items=picker_items,
            )

        realm = self.catalog.realms[self.realm_idx]
        map_def = realm.maps[self.map_idx]
        allowed = self._allowed_variants(map_def)
        v_idx = self.variant_idx if self.variant_idx in allowed else allowed[0]
        variant = map_def.variants[v_idx]
        v_pos = allowed.index(v_idx) + 1
        floors = tuple(
            transform_floor(floor, flipped_180=self.flipped_180) for floor in variant.floors
        )
        orientation = (
            flip_orientation_180(variant.orientation)
            if self.flipped_180
            else variant.orientation
        )

        return MapCalloutSnapshot(
            mode="active",
            realm=realm,
            map_def=map_def,
            variant=variant,
            variant_pos=v_pos,
            variant_total=len(allowed),
            floors=floors,
            orientation=orientation,
            flipped_180=self.flipped_180,
            hidden_in_match=self.hidden_in_match,
            realm_only=self.realm_only,
            picker_open=self.picker_open,
            picker_query=self.picker_query,
            picker_remaining=picker_rem,
            picker_timeout=self._picker_timeout_span,
            picker_items=picker_items,
        )
