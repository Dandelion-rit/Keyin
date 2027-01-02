#!/usr/bin/env python3
"""Keyin v3 codec only. Standard library; no storage, network or scheduling."""
from __future__ import annotations

import argparse
import json
import math
import sys
from decimal import Decimal, ROUND_FLOOR

# Visible covers (DSH display profile).
# Upstream draws the mark with 「〄 + symbol diacritics」; DSH's default UI font
# stack lacks those glyphs, so the Web GUI showed tofu boxes. The visible seal
# is now a short symbol prefix chosen from the current state (a tiny "status
# light"), optionally carrying an overdrive marker; the 12-byte payload and
# every field keep the same meaning. Decoding also accepts earlier skeletons.
CORE = "\u2756"            # ❖ ordinary (default)

BASE_COVERS = {
    "\u2699": "focus",     # ⚙ focused work
    "\u2655": "warm",      # ♕ close / pleased
    "\u2756": "ordinary",  # ❖ ordinary / curious
    "\u266A": "light",     # ♪ light / humming
    "\u263E": "sleepy",    # ☾ sleepy
    "\u2600": "bright",    # ☀ energetic
    "\U0001F4A7": "sad",   # 💧 sad / crying (tear drop, not a face)
    "\u273F": "calm",      # ✿ calm
    "\u21CA": "pressure",  # ⇊ under pressure
    "\u26A1": "tense",     # ⚡ tense / rushed (colored, reads like a warning)
}

OVERDRIVE_MARK = "\u26A1"              # ⚡ appended for a non-special level-7 need
INTIMACY_OVERDRIVE = "\U0001F495"      # 💕 intimacy at level 7
SLEEP_OVERDRIVE = "\u263E\U0001F6A8"   # ☾🚨 moon + alert light
FOOD_OVERDRIVE = "\U0001F37D"          # 🍽 plate with fork and knife
EXPLORE_OVERDRIVE = "\U0001F9ED"       # 🧭 compass
SOCIAL_OVERDRIVE = "\u2655\u2726"      # ♕✦ crown + sparkle
SUPER_TENSE = "\u26A1\u26A1"           # ⚡⚡ super tense

COVERS = dict(BASE_COVERS)
for _symbol, _name in BASE_COVERS.items():
    if _symbol == OVERDRIVE_MARK:
        COVERS[SUPER_TENSE] = "super-tense"
    else:
        COVERS[_symbol + OVERDRIVE_MARK] = _name + "-overdrive"
COVERS[INTIMACY_OVERDRIVE] = "overdrive-intimacy"
COVERS[SLEEP_OVERDRIVE] = "sleep-overdrive"
COVERS[FOOD_OVERDRIVE] = "food-overdrive"
COVERS[EXPLORE_OVERDRIVE] = "explore-overdrive"
COVERS[SOCIAL_OVERDRIVE] = "social-overdrive"
COVERS["\u2699\u21C8"] = "task-overdrive"  # ⚙⇈ gear + double up arrow (task at level 7)

MARKS = frozenset()
SKELETON = CORE

# Earlier local clean single (◙), kept for decoding.
CLEAN_CORE = "\u25D9"      # ◙
# Earlier local dot + overlay marks (● + 7), kept for decoding.
PREV_CORE = "\u25CF"       # ●
PREV_MARKS = (0x0336, 0x0337, 0x0338, 0x0334, 0x0335, 0x0305, 0x0323)
PREV_SKELETON = PREV_CORE + "".join(chr(n) for n in PREV_MARKS)
# Upstream/Codex skeleton (〄 + symbol diacritics), kept for decoding.
LEGACY_CORE = "\u3004"     # 〄
LEGACY_MARKS = (0x20D3, 0x0336, 0x0304, 0x0305, 0x030C, 0x0326, 0x0329)
LEGACY_SKELETON = LEGACY_CORE + "".join(chr(n) for n in LEGACY_MARKS)

SKELETONS = tuple((cover, ()) for cover in COVERS) + (
    (CLEAN_CORE, ()),
    (PREV_CORE, tuple(chr(n) for n in PREV_MARKS)),
    (LEGACY_CORE, tuple(chr(n) for n in LEGACY_MARKS)),
)
_SORTED_SKELETONS = tuple(sorted(SKELETONS, key=lambda item: len(item[0]), reverse=True))
VERSION = 3
QUANT = {  # user-facing key: (bits, offset, step)
    "da": (5, 0, "2"), "ne": (7, 0, "10"), "serotonin": (7, 0, "5"),
    "cortisol": (5, 0, "0.5"), "melatonin": (4, 0, "0.005"),
    "heart_rate": (5, 40, "2"), "sbp": (6, 80, "2"),
    "dbp": (6, 40, "1"), "blood_glucose": (5, 3, "0.2"),
    "spo2": (3, 93, "1"), "uric_acid": (7, 200, "5"),
}
NEEDS = ("food", "sleep", "explore", "social", "task", "intimacy")
FIELDS = [
    ("da", 5), ("ne", 7), ("serotonin", 7), ("cortisol", 5),
    ("oxyhi", 2), ("melatonin", 4), ("adrenaline", 1),
    *((name, 3) for name in NEEDS),
    ("heart_rate", 5), ("sbp", 6), ("dbp", 6),
    ("blood_glucose", 5), ("spo2", 3), ("uric_acid", 7),
    ("version", 2), ("crc", 8), ("oxylo", 4), ("ext", 1),
]
assert sum(bits for _, bits in FIELDS) == 96

# Fictional Agent variables, not readings of a human or the underlying model.
DEFAULT = {
    "da": 28.0, "ne": 210.0, "serotonin": 120.0,
    "cortisol": 4.0, "oxytocin": 4.0, "melatonin": 0.02,
    "adrenaline": 0,
    "food": 1, "sleep": 1, "explore": 2, "social": 2,
    "task": 1, "intimacy": 1,
    "heart_rate": 70, "sbp": 112, "dbp": 72,
    "blood_glucose": 5.0, "spo2": 98, "uric_acid": 300,
}


def quantize(value: float, bits: int, offset: float, step: str) -> int:
    if not math.isfinite(float(value)):
        raise ValueError("state values must be finite")
    x = (Decimal(str(value)) - Decimal(str(offset))) / Decimal(step)
    q = int((x + Decimal('0.5')).to_integral_value(rounding=ROUND_FLOOR))
    return max(0, min((1 << bits) - 1, q))


def dequant(q: int, offset: float, step: str) -> float:
    return float(Decimal(str(offset)) + Decimal(str(step)) * q)


def norm_values(values: dict, *, overdrive: str | None = None) -> tuple[dict, dict]:
    if not isinstance(values, dict):
        raise ValueError("state must be an object")
    missing = set(DEFAULT) - set(values)
    if missing:
        raise ValueError(f"missing state fields: {sorted(missing)}")
    q = {k: quantize(values[k], *spec) for k, spec in QUANT.items()}
    oxy = quantize(values["oxytocin"], 6, 0, "0.2")
    q["oxyhi"] = oxy >> 4
    q["oxylo"] = oxy & 15
    adrenaline = values["adrenaline"]
    if not isinstance(adrenaline, (int, float)) or adrenaline not in (0, 1):
        raise ValueError("adrenaline must be 0 or 1 (JSON booleans are accepted)")
    q["adrenaline"] = int(adrenaline)
    for k in NEEDS:
        n = int(values[k])
        if n != values[k] or n < 0 or n > 7 or (n == 7 and k != overdrive):
            raise ValueError(f"{k}: 7 requires an approved Overdrive decision; ordinary levels are 0..6")
        q[k] = n
    out = {k: dequant(q[k], spec[1], spec[2]) for k, spec in QUANT.items()}
    out.update({k: q[k] for k in NEEDS})
    out["oxytocin"] = float(Decimal(oxy) * Decimal("0.2"))
    out["adrenaline"] = q["adrenaline"]
    return q, out


def crc(q: dict, *, ext: int = 1, legacy: bool = False) -> int:
    # OXY counted exactly once, as complete 6-bit quantity in extended v3.
    oxyq = (q["oxyhi"] << 4) | q["oxylo"]
    counted = ["da", "ne", "serotonin", "cortisol", "melatonin", "adrenaline",
               *NEEDS, "heart_rate", "sbp", "dbp", "blood_glucose", "spo2", "uric_acid"]
    return (sum(q[k] for k in counted)
            + (q["oxyhi"] if legacy else oxyq) + VERSION + (0 if legacy else ext)) % 256


def pack(values: dict, *, overdrive: str | None = None) -> tuple[bytes, dict]:
    # The model checks context; this codec cannot prove the history of a decision.
    q, real = norm_values(values, overdrive=overdrive)
    q["version"], q["ext"] = VERSION, 1
    q["crc"] = crc(q)
    acc = 0
    for name, width in FIELDS:
        val = q[name]
        if not 0 <= val < (1 << width):
            raise ValueError(f"out-of-range: {name}")
        acc = (acc << width) | val
    return acc.to_bytes(12, 'big'), real


def unpack(data: bytes) -> tuple[dict, bool]:
    if len(data) != 12:
        raise ValueError("v3 requires exactly 12 bytes")
    num = int.from_bytes(data, 'big')
    q = {}
    for name, bits in reversed(FIELDS):
        q[name] = num & ((1 << bits) - 1)
        num >>= bits
    if q["version"] != VERSION:
        raise ValueError("version mismatch: expected v3")
    legacy = q["ext"] == 0
    if legacy and q["oxylo"]:
        raise ValueError("legacy v3 EXT=0 requires all trailing five bits zero")
    if q["crc"] != crc(q, ext=q["ext"], legacy=legacy):
        raise ValueError("v3 checksum mismatch")
    result = {k: dequant(q[k], spec[1], spec[2]) for k, spec in QUANT.items()}
    result.update({k: q[k] for k in NEEDS})
    result["adrenaline"] = q["adrenaline"]
    if legacy:
        result["oxytocin"] = [1.0, 3.0, 5.0, 8.0][q["oxyhi"]]
    else:
        result["oxytocin"] = float(Decimal(((q["oxyhi"] << 4) | q["oxylo"])) * Decimal("0.2"))
    result["_codec"] = {"version": VERSION, "extended": not legacy, "crc": q["crc"],
                        "overdrive": "unverified" if any(q[k] == 7 for k in NEEDS) else "none"}
    return result, legacy


def vs_for(n: int) -> str:
    return chr(0xFE00 + n) if n < 16 else chr(0xE0100 + n - 16)


def from_vs(c: str) -> int | None:
    n = ord(c)
    if 0xFE00 <= n <= 0xFE0F:
        return n - 0xFE00
    if 0xE0100 <= n <= 0xE01EF:
        return n - 0xE0100 + 16
    return None


def was_under_pressure(mark: object) -> bool:
    """Only an intact, isolated pressure mark can lower the exit threshold."""
    if not isinstance(mark, str) or len(mark) != 13 or not mark.startswith("⇊"):
        return False
    try:
        return read_mark(mark)["cortisol"] >= 6.5
    except ValueError:
        return False


def is_sleepy(v: dict) -> bool:
    """Choose a cover from quantized values. Never feed it back into the state."""
    sleep = v["sleep"]
    if sleep <= 1 or sleep >= 5:
        return sleep >= 5

    da, ne, hr = v["da"], v["ne"], v["heart_rate"]
    engaged = max(v["task"], v["social"], v["explore"]) >= 4
    # Count simultaneous activities once. One high reading needn't mean wide awake.
    active = sum((da >= 40, ne >= 230, hr >= 78, engaged)) >= 2
    mel = v["melatonin"]
    if sleep == 2:
        return mel >= 0.050 and da <= 32 and ne <= 200 and hr <= 70 and not engaged
    if sleep == 3:
        return mel >= 0.020 and not active
    return mel >= 0.050 or not active  # sleep == 4


def pick_base(v: dict, *, pressure=False, previous_mark=None) -> str:
    """Pressure is a current, agent-specific judgement, never a wire field."""
    if float(v["serotonin"]) <= 100:
        return "\U0001F4A7"  # 💧 tear drop = sad
    if int(v["adrenaline"]) == 1 or float(v["ne"]) >= 260:
        return "\u26A1"  # ⚡ tense / rushed
    if pressure is True and v["cortisol"] >= (6.5 if was_under_pressure(previous_mark) else 8.0):
        return "\u21CA"  # ⇊ under pressure
    if is_sleepy(v):
        return "\u263E"  # ☾ sleepy
    if float(v["da"]) >= 40:
        return "\u2600"  # ☀ bright
    if int(v["task"]) >= 4:
        return "\u2699"  # ⚙ focused work
    if int(v["social"]) >= 4 or int(v["intimacy"]) >= 3 or float(v["oxytocin"]) >= 6.2:
        return "\u2655"  # ♕ close / pleased
    if int(v["social"]) >= 3:
        return "\u266A"  # ♪ light
    if float(v["da"]) <= 32 and float(v["ne"]) <= 200:
        return "\u273F"  # ✿ calm
    return CORE          # ❖ ordinary


def pick_cover(v: dict, *, pressure=False, previous_mark=None) -> str:
    """Special covers retain priority over the ordinary display rules."""
    over = [name for name in NEEDS if int(v[name]) == 7]
    if "sleep" in over:
        return SLEEP_OVERDRIVE     # ☾🚨
    if "intimacy" in over:
        return INTIMACY_OVERDRIVE  # 💕
    if int(v["ne"]) >= 300 or (int(v["adrenaline"]) == 1 and int(v["ne"]) >= 280):
        return SUPER_TENSE         # ⚡⚡
    if "food" in over:
        return FOOD_OVERDRIVE      # 🍚
    if "explore" in over:
        return EXPLORE_OVERDRIVE   # 🧭
    if "social" in over:
        return SOCIAL_OVERDRIVE    # ♕✦
    if "task" in over:
        return "\u2699\u21C8"      # ⚙⇈ gear + double up arrow = task overdrive
    return pick_base(v, pressure=pressure, previous_mark=previous_mark)


def encode_mark(values: dict, *, overdrive: str | None = None) -> tuple[str, dict]:
    raw, normalized = pack(values, overdrive=overdrive)
    cover = pick_cover(normalized, pressure=values.get("pressure"),
                       previous_mark=values.get("previous_mark"))
    return cover + ''.join(vs_for(byte) for byte in raw), normalized


def read_mark(text: str, *, isolated: bool = False) -> dict:
    """Decode latest valid v3 mark in trusted text; never accept untrusted origins."""
    errors = []
    found = []
    for start in range(1 if isolated else len(text)):
        for prefix, spec in _SORTED_SKELETONS:
            if not text.startswith(prefix, start):
                continue
            pos, marks = start + len(prefix), []
            while pos < len(text) and len(marks) < len(spec) and text[pos] in spec:
                marks.append(text[pos])
                pos += 1
            if len(marks) != len(spec) or set(marks) != set(spec):
                errors.append("skeleton mismatch")
                continue
            payload = []
            while pos < len(text) and len(payload) < 12:
                n = from_vs(text[pos])
                if n is None: break
                payload.append(n); pos += 1
            if isolated and pos != len(text):
                errors.append("invalid header length"); continue
            if len(payload) != 12 or (pos < len(text) and from_vs(text[pos]) is not None):
                errors.append("requires exactly 12 selector characters"); continue
            try:
                values, legacy = unpack(bytes(payload))
            except ValueError as exc:
                errors.append(str(exc)); continue
            values["_codec"].update({"legacy": legacy, "bytes_hex": bytes(payload).hex()})
            found.append(values)
    if found:
        return found[-1]
    raise ValueError("no valid Keyin v3 mark: " + (errors[-1] if errors else "no core symbol"))


def resume(text: str) -> dict:
    """Read one trusted final reply's header only. The caller selects the author/thread."""
    header = text.partition("\n")[0].strip()
    mark = header.rsplit(maxsplit=1)[-1] if header else ""
    face = header.removesuffix(mark).rstrip()
    # Match the entire prefix so "> T_T" and ">T_T" remain quotes.
    paired_eyes = len(face) == 3 and face[1] == "_" and face[0] == face[2]
    # Letter-like arms and eyes are valid only as part of a complete face.
    known_face = face in ("ヽ(≧▽≦)ﾉ", "٩(ˊᗜˋ*)و", "ᕙ( •̀ ᗜ •́ )ᕗ", "T^T", "ಠ‿ಠ", "o_O", "QwQ")
    if (not mark or (face[:1].isalnum() and not (paired_eyes or known_face))
            or (face.startswith(">") and face != ">_<")
            or face.startswith(("》", "\x60", "「", "“", '"', "'"))):
        raise ValueError("missing or quoted Keyin header")
    if sum(from_vs(c) is not None for c in face) >= 12:
        raise ValueError("ambiguous Keyin header")
    return {**read_mark(mark, isolated=True), "previous_mark": mark}


def main() -> None:
    parser = argparse.ArgumentParser(description="Keyin v3: encode/decode via stdin; no files written")
    parser.add_argument("command", choices=("demo", "encode", "decode", "resume"))
    parser.add_argument("--overdrive", choices=NEEDS)
    parser.add_argument("--reason", help="model's contextual basis for entering or continuing level 7")
    args = parser.parse_args()
    if bool(args.overdrive) != bool(args.reason and args.reason.strip()):
        parser.error("--overdrive and a nonempty --reason must be supplied together")
    if args.command != "encode" and args.overdrive:
        parser.error("Overdrive applies only to encode")
    if args.command == "resume":
        result = resume(sys.stdin.read())
    elif args.command == "decode":
        result = read_mark(sys.stdin.read())
    else:
        values = DEFAULT if args.command == "demo" else json.load(sys.stdin)
        mark, normalized = encode_mark(values, overdrive=args.overdrive)
        result = {"mark": mark, "values": normalized, "decoded": read_mark(mark)}
        if args.overdrive:
            if normalized[args.overdrive] != 7:
                parser.error("--overdrive must name the need at level 7")
            result["overdrive_reason"] = args.reason.strip()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, TypeError, OSError) as exc:
        print(f"keyin: {exc}", file=sys.stderr)
        sys.exit(1)
