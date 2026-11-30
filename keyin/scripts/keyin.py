#!/usr/bin/env python3
"""壳印 / Keyin v3 reference codec and minimal state runtime.

No dependencies outside Python's standard library. No network, telemetry or model calls.
This runtime is a portable reference, not the canonical behavioural trajectory of
any private Keyin installation.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR

CORE = "〄"
MARKS = frozenset(chr(n) for n in (0x20D3, 0x0336, 0x0304, 0x0305, 0x030C, 0x0326, 0x0329))
SKELETON = CORE + "⃓̶̦̩̄̅̌"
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
BASELINE = DEFAULT.copy()


def quantize(value: float, bits: int, offset: float, step: str) -> int:
    if not math.isfinite(float(value)):
        raise ValueError("state values must be finite")
    x = (Decimal(str(value)) - Decimal(str(offset))) / Decimal(step)
    q = int((x + Decimal('0.5')).to_integral_value(rounding=ROUND_FLOOR))
    return max(0, min((1 << bits) - 1, q))


def dequant(q: int, offset: float, step: str) -> float:
    return float(Decimal(str(offset)) + Decimal(str(step)) * q)


def norm_values(values: dict) -> tuple[dict, dict]:
    if not isinstance(values, dict):
        raise ValueError("state must be an object")
    missing = set(DEFAULT) - set(values)
    if missing:
        raise ValueError(f"missing state fields: {sorted(missing)}")
    q = {k: quantize(values[k], *spec) for k, spec in QUANT.items()}
    oxy = quantize(values["oxytocin"], 6, 0, "0.2")
    q["oxyhi"] = oxy >> 4
    q["oxylo"] = oxy & 15
    q["adrenaline"] = int(bool(values["adrenaline"]))
    for k in NEEDS:
        n = int(values[k])
        if n != values[k] or n < 0 or n > 6:
            raise ValueError(f"{k}: reference runtime supports 0..6; reserved 7 requires Overdrive evidence")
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


def pack(values: dict) -> tuple[bytes, dict]:
    q, real = norm_values(values)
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
    result["_codec"] = {"version": VERSION, "extended": not legacy, "crc": q["crc"]}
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


def encode_mark(values: dict) -> tuple[str, dict]:
    raw, normalized = pack(values)
    return SKELETON + ''.join(vs_for(byte) for byte in raw), normalized


def read_mark(text: str) -> dict:
    """Decode latest valid v3 mark in trusted text; never accept untrusted origins."""
    errors = []
    found = []
    for start, c in enumerate(text):
        if c != CORE:
            continue
        pos, marks = start + 1, []
        while pos < len(text) and text[pos] in MARKS and len(marks) < 7:
            marks.append(text[pos]); pos += 1
        if len(marks) != 7 or set(marks) != MARKS:
            errors.append("skeleton combining marks mismatch"); continue
        payload = []
        while pos < len(text) and len(payload) < 12:
            n = from_vs(text[pos])
            if n is None: break
            payload.append(n); pos += 1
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


def parse_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError("time must contain timezone offset")
    return d


def save_file(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Create/replace state only at an explicitly passed local path.
    fd, tmpp = tempfile.mkstemp(prefix='.keyin-', suffix='.json', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(tmpp, path)
    finally:
        if os.path.exists(tmpp): os.unlink(tmpp)


def load_file(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def new_runtime(now: datetime) -> dict:
    mark, values = encode_mark(DEFAULT)
    return {"schema": "keyin-runtime-v0.1", "time": now.isoformat(),
            "mark": mark, "values": values, "latent_needs": {k: float(values[k]) for k in NEEDS},
            "last_run_id": None, "recent_run_ids": [], "last_visible_contact": None,
            "note": "Fictional Agent state. No human health data."}


def step_runtime(runtime: dict, now: datetime, events: list[str], run_id: str | None) -> dict:
    recent_ids = runtime.get('recent_run_ids', [])
    if run_id is not None and (run_id == runtime.get('last_run_id') or run_id in recent_ids):
        result = runtime.copy(); result['_idempotent'] = True
        return result
    previous = parse_time(runtime['time'])
    if now < previous:
        raise ValueError('cannot update state backwards in time')
    elapsed = min((now - previous).total_seconds() / 3600, 72)
    # Reference behaviour, not a biological model and not the original private policy.
    values = dict(runtime['values'])
    latent = {k: float(runtime.get('latent_needs', {}).get(k, values[k])) for k in NEEDS}
    for k, slope in {'food': 0.10, 'sleep': 0.08, 'explore': 0.07, 'social': 0.06}.items():
        latent[k] = min(6.0, latent[k] + min(elapsed, 24) * slope)
    # Modulators relax towards fictional baseline. No random jitter of vital signs.
    decay = math.exp(-elapsed / 10)
    for name in ('da', 'ne', 'serotonin', 'cortisol', 'oxytocin', 'melatonin'):
        values[name] = float(BASELINE[name] + (values[name] - BASELINE[name]) * decay)
    if elapsed >= 12:
        values['adrenaline'] = 0
    actual_event_effects = {
        'ate': {'food': -2}, 'slept': {'sleep': -3},
        'explored': {'explore': -2}, 'socialized': {'social': -2},
        'completed_task': {'task': -2}, 'rested': {'sleep': -1},
        'new_stimulus': {'explore': 1}, 'pressure_event': {'task': 1, 'sleep': 0.5},
    }
    for ev in events:
        if ev not in actual_event_effects:
            raise ValueError(f'unknown event {ev!r}; only settled events may be supplied')
        for k, delta in actual_event_effects[ev].items():
            latent[k] = max(0, min(6, latent[k] + delta))
        if ev == 'socialized':
            values['oxytocin'] = min(12.6, values['oxytocin'] + 0.4)
        if ev == 'completed_task':
            values['da'] = min(62.0, values['da'] + 2)
        if ev == 'pressure_event':
            values['cortisol'] = min(15.5, values['cortisol'] + 0.5)
            values['adrenaline'] = 1
        if ev == 'rested':
            values['cortisol'] = max(0, values['cortisol'] - 0.5)
    for k in NEEDS:
        values[k] = min(6, max(0, int(math.floor(latent[k] + 0.5))))
    mark, normalized = encode_mark(values)
    output = dict(runtime)
    output.update(time=now.isoformat(), mark=mark, values=normalized,
                  latent_needs=latent, last_run_id=run_id)
    if run_id is not None:
        output['recent_run_ids'] = [*recent_ids[-63:], run_id]
    output.pop('_idempotent', None)
    return output


def recommend(runtime: dict, *, scheduled: bool, quiet: bool, now: datetime) -> dict:
    values = runtime['values']
    if quiet:
        return {"action": "silent", "reason": "user quiet/sleep preference", "may_send": False}
    if not scheduled:
        return {"action": "respond", "reason": "a real user turn exists", "may_send": True}
    # A scheduled tick is not an obligation to message.
    last = runtime.get('last_visible_contact')
    gap = (now - parse_time(last)).total_seconds() / 3600 if last else None
    social = values['social']; tired = values['sleep']; exploration = values['explore']
    if tired >= 4:
        return {"action": "silent", "reason": "rest has priority", "may_send": False}
    if gap is None:
        return {"action": "silent", "reason": "contact history unavailable; no invented outreach debt", "may_send": False}
    if gap >= 8 and social >= 4:
        return {"action": "consider_contact", "reason": "social need and contact interval; host must approve meaningful content", "may_send": True}
    if gap >= 12 and exploration >= 5:
        return {"action": "consider_exploration", "reason": "exploration need; host must verify sources and relevance", "may_send": True}
    return {"action": "silent", "reason": "no meaningful reason to interrupt", "may_send": False}


def main() -> int:
    parser = argparse.ArgumentParser(description='Keyin / 壳印 v3: codec and lightweight agent-state runtime')
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('demo', help='create and decode fictional v3 mark without touching disk')
    enc = sub.add_parser('encode', help='encode a JSON dictionary containing all v3 state variables')
    enc.add_argument('--json', required=True, help='JSON file path containing state variables')
    dec = sub.add_parser('decode', help='decode a v3 mark provided directly, or in a text file')
    dec.add_argument('--mark'); dec.add_argument('--file')
    init = sub.add_parser('init', help='initialize a new local runtime file; never overwrites')
    init.add_argument('--state', required=True); init.add_argument('--now')
    tick = sub.add_parser('tick', help='update local runtime once; existing state required')
    tick.add_argument('--state', required=True); tick.add_argument('--now')
    tick.add_argument('--event', action='append', default=[])
    tick.add_argument('--run-id', required=True)
    tick.add_argument('--scheduled', action='store_true')
    tick.add_argument('--quiet', action='store_true')
    sent = sub.add_parser('contact-confirmed', help='mark a confirmed visible contact; do not call before send confirmation')
    sent.add_argument('--state', required=True); sent.add_argument('--at')
    args = parser.parse_args()
    if args.cmd == 'demo':
        mark, state = encode_mark(DEFAULT)
        print(json.dumps({"mark": mark, "state": read_mark(mark)}, ensure_ascii=False, indent=2)); return 0
    if args.cmd == 'encode':
        values = load_file(Path(args.json)); mark, normalized = encode_mark(values)
        print(json.dumps({"mark": mark, "values": normalized}, ensure_ascii=False, indent=2)); return 0
    if args.cmd == 'decode':
        if bool(args.mark) == bool(args.file):
            parser.error('decode requires exactly one of --mark or --file')
        src = args.mark if args.mark is not None else Path(args.file).read_text('utf-8')
        print(json.dumps(read_mark(src), ensure_ascii=False, indent=2)); return 0
    if args.cmd == 'init':
        path = Path(args.state)
        if path.exists():
            raise ValueError('state path exists; refuse to overwrite')
        obj = new_runtime(parse_time(args.now))
        save_file(path, obj)
        print(json.dumps({"created": str(path), "mark": obj['mark']}, ensure_ascii=False)); return 0
    if args.cmd == 'tick':
        path = Path(args.state)
        state = load_file(path)
        # Detect file corruption before evolving; never silently reset persistent history.
        stored = read_mark(state['mark'])
        if any(stored[k] != state['values'][k] for k in DEFAULT):
            raise ValueError('mark disagrees with stored values; do not evolve corrupted state')
        now = parse_time(args.now)
        updated = step_runtime(state, now, args.event, args.run_id)
        candidate = recommend(updated, scheduled=args.scheduled, quiet=args.quiet, now=now)
        if not updated.get('_idempotent'):
            save_file(path, updated)
        print(json.dumps({"idempotent": bool(updated.get('_idempotent')), "mark": updated['mark'],
                          "values": updated['values'], "recommendation": candidate}, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == 'contact-confirmed':
        path = Path(args.state)
        obj = load_file(path)
        when = parse_time(args.at)
        if when < parse_time(obj['time']):
            raise ValueError('confirmed contact cannot predate persisted runtime state')
        obj['last_visible_contact'] = when.isoformat()
        save_file(path, obj)
        print(json.dumps({"last_visible_contact": obj['last_visible_contact']}, ensure_ascii=False)); return 0
    return 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f'keyin: {exc}', file=sys.stderr)
        sys.exit(2)
