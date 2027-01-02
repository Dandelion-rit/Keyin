"""Compare the shipped Python and Rust CLIs through UTF-8 stdin/stdout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
PYTHON_CLI = [sys.executable, "-B", str(ROOT / "plugin/keyin/skills/keyin/scripts/codec.py")]
DEMO_HEX = "715308504a44bd08154a7929"
LEGACY_VECTORS = (
    ("715308104a44bd08154a7680", 1.0),
    ("715308504a44bd08154a76a0", 3.0),
    ("715308904a44bd08154a76c0", 5.0),
    ("715308d04a44bd08154a76e0", 8.0),
)


def rust_binary():
    specified = os.environ.get("KEYIN_CODEC_BIN")
    if specified:
        path = Path(specified).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"KEYIN_CODEC_BIN points to a missing executable: {path}")
        return path
    name = "keyin-codec.exe" if os.name == "nt" else "keyin-codec"
    for profile in ("release", "debug"):
        path = ROOT / "rust-codec" / "target" / profile / name
        if path.is_file():
            return path
    message = "Build rust-codec or set KEYIN_CODEC_BIN to run the Python/Rust parity tests."
    if __name__ == "__main__":
        raise FileNotFoundError(message)
    raise unittest.SkipTest(message)


def invoke(command, args, body=""):
    # Text mode on Windows would turn the CRLF regression inputs into CRCRLF.
    return subprocess.run(
        [*command, *args], input=body.encode("utf-8"), capture_output=True,
        timeout=20, check=False,
    )


def selectors(wire_hex):
    return "".join(chr(0xFE00 + b if b < 16 else 0xE0100 + b - 16)
                   for b in bytes.fromhex(wire_hex))


class RustCodecParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rust_cli = [str(rust_binary())]
        result = invoke(PYTHON_CLI, ["demo"])
        result.check_returncode()
        cls.defaults = json.loads(result.stdout)["values"]

    def outputs(self, args, body=""):
        values = []
        for cli in (PYTHON_CLI, self.rust_cli):
            result = invoke(cli, args, body)
            self.assertEqual(result.returncode, 0, result.stderr)
            values.append(json.loads(result.stdout))
        self.assertEqual(values[0], values[1])
        return values[1]

    def rejects(self, args, body=""):
        for cli in (PYTHON_CLI, self.rust_cli):
            result = invoke(cli, args, body)
            self.assertNotEqual(result.returncode, 0, f"{cli[0]} unexpectedly accepted {args}")
            self.assertEqual(result.stdout, b"")
            self.assertTrue(result.stderr.strip())

    def encode(self, fields, *flags):
        return self.outputs(["encode", *flags], json.dumps({**self.defaults, **fields}))

    def test_demo_matches_golden_and_decodes_in_both_programs(self):
        demo = self.outputs(["demo"])
        self.assertEqual(demo["mark"], "❖" + selectors(DEMO_HEX))
        self.assertEqual(self.outputs(["decode"], demo["mark"]), demo["decoded"])

    def test_decimal_rounding_bounds_and_scalar_types(self):
        cases = (
            ({"blood_glucose": 3.3, "melatonin": "0.0225", "oxytocin": 0.3},
             {"blood_glucose": 3.4, "melatonin": 0.025, "oxytocin": 0.4}),
            ({"blood_glucose": "3.2999999999999999", "oxytocin": "3e-1"},
             {"blood_glucose": 3.2, "oxytocin": 0.4}),
            ({"heart_rate": -100, "da": 9999, "spo2": 1, "uric_acid": 10000},
             {"heart_rate": 40, "da": 62, "spo2": 93, "uric_acid": 835}),
            ({"adrenaline": True, "social": 2.0, "task": False, "extra": "ignored"},
             {"adrenaline": 1, "social": 2, "task": 0}),
        )
        for fields, expected in cases:
            with self.subTest(fields=fields):
                record = self.encode(fields)
                self.assertEqual({k: record["values"][k] for k in expected}, expected)
                for field in ("adrenaline", "social", "task"):
                    self.assertIs(type(record["values"][field]), int)

    def test_status_covers_and_priority(self):
        cases = (
            ({"serotonin": 100, "adrenaline": True}, "💧"),
            ({"ne": 280, "adrenaline": 1}, "⚡⚡"),
            ({"ne": 260, "cortisol": 7}, "⚡"),
            ({"cortisol": 5, "sleep": 3}, "☾"),
            ({"cortisol": 8, "pressure": True, "sleep": 3}, "⇊"),
            ({"cortisol": 8, "pressure": True, "serotonin": 100}, "💧"),
            ({"cortisol": 8, "pressure": True, "ne": 260}, "⚡"),
            ({"cortisol": 8, "pressure": True, "ne": 300}, "⚡⚡"),
            ({"sleep": 3, "da": 40}, "☾"),
            ({"da": 40, "task": 4}, "☀"),
            ({"task": 4, "intimacy": 4}, "⚙"),
            ({"oxytocin": 6.2}, "♕"),
            ({"social": 3, "ne": 200}, "♪"),
            ({"ne": 200}, "✿"),
        )
        for fields, symbol in cases:
            with self.subTest(fields=fields):
                self.assertEqual(self.encode(fields)["mark"][:-12], symbol)

    def test_active_chat_boundary_and_sleep_recovery(self):
        # Golden payloads from 0.1.2, including the former moon at MEL 0.040.
        chat = dict(da=56, ne=200, serotonin=200, cortisol=3, oxytocin=12.4,
                    food=4, sleep=1, explore=4, social=6, task=1, intimacy=5, heart_rate=78)
        low, high = "e14506dd0cc6cd08154a645d", "e14506e10cc6cd08154a647d"
        previous = "☾" + selectors(high)
        for mel, expected in ((0.03749, low), (0.03750, high), (0.04, high),
                              (0.03749, low), (0.03751, high)):
            restored = self.outputs(["resume"], "( •ᴗ• ) " + previous)
            self.assertEqual(restored["previous_mark"], previous)
            state = {**restored, **chat, "melatonin": mel}
            previous = self.encode(state)["mark"]
            self.assertEqual(previous, "☀" + selectors(expected))
        for sleep, mel, symbol in ((3, 0.04, "☀"), (4, 0.05, "☾"),
                                   (5, 0.01, "☾"), (1, 0.075, "☀")):
            row = self.encode(dict(chat, sleep=sleep, melatonin=mel, previous_mark=previous))
            previous = row["mark"]
            self.assertEqual(previous[:-12], symbol)

    def test_sleep_boundaries_and_priority(self):
        for mel in (0.03749, 0.0375, 0.04):
            for fields, symbol in (({"ne": 140}, "✿"), ({"task": 5}, "⚙"),
                                   ({"sleep": 3, "ne": 230, "explore": 4}, "❖"),
                                   ({"sleep": 3, "heart_rate": 78, "task": 4}, "⚙"),
                                   ({"sleep": 3, "ne": 220, "da": 40}, "☾")):
                self.assertEqual(self.encode(dict(fields, melatonin=mel))["mark"][:-12], symbol)
        for fields, symbol in (({"sleep": 2, "ne": 200, "melatonin": 0.04749}, "✿"),
                               ({"sleep": 2, "ne": 200, "melatonin": 0.04750}, "☾"),
                               ({"sleep": 3, "melatonin": 0.01749}, "❖"),
                               ({"sleep": 3, "melatonin": 0.01750}, "☾"),
                               ({"serotonin": 100}, "💧"), ({"adrenaline": 1}, "⚡"),
                               ({"pressure": True, "cortisol": 8}, "⇊"), ({"ne": 300}, "⚡⚡")):
            row = self.encode({"sleep": 6, "melatonin": 0.075, **fields})
            self.assertEqual(row["mark"][:-12], symbol)

    def test_pressure_needs_context_and_survives_only_while_heavy(self):
        previous = None
        for cor, heavy, symbol in (
            (4.74, False, "♕"), (4.75, False, "♕"), (9, "true", "♕"), (9, 1, "♕"),
            (7.74, True, "♕"), (7.75, True, "⇊"), (7.74, True, "⇊"), (7.76, True, "⇊"),
            (6.25, True, "⇊"), (6.24, True, "♕"), (6.26, True, "♕"), (8, True, "⇊"),
            (8, False, "♕"), (7, True, "♕"),
        ):
            record = self.encode({"social": 4, "cortisol": cor, "pressure": heavy,
                                  "previous_mark": previous})
            self.assertEqual(record["mark"][:-12], symbol)
            recovered = self.outputs(["resume"], "( •ᴗ• ) " + record["mark"] + "\n正文")
            previous = recovered.pop("previous_mark")
            self.assertEqual(previous, record["mark"])
            self.assertEqual(recovered, record["decoded"])
        onset = self.encode({"cortisol": 8, "pressure": True})
        ordinary = self.encode({"cortisol": 8})
        self.assertEqual(onset["decoded"], ordinary["decoded"])
        self.assertEqual(ordinary["mark"][:-12], "❖")
        mark = onset["mark"]
        for bad in (None, mark[:-1], mark + "\ufe00", "引用 " + mark,
                    "⇊" + selectors(DEMO_HEX), mark[:-1] + "\ufe01", ordinary["mark"]):
            result = self.encode({"cortisol": 7, "task": 4, "pressure": True, "previous_mark": bad})
            self.assertEqual(result["mark"][:-12], "⚙")

    def test_resume_keeps_the_header_separate_from_quotes_and_corruption(self):
        first = "♕" + selectors(DEMO_HEX)
        quote = self.encode({"task": 5})["mark"]
        for separator in ("\n\n", "\r\n\r\n"):
            reply = f"ヽ(≧▽≦)ﾉ {first}{separator}正文\n> {quote}"
            self.assertEqual(self.outputs(["resume"], reply)["previous_mark"], first)
        for face in ("(｡•ᴗ•｡)", "T_T", "ಠ_ಠ", ">_<", "Q_Q",
                     "ヽ(≧▽≦)ﾉ", "٩(ˊᗜˋ*)و", "ᕙ( •̀ ᗜ •́ )ᕗ", "T^T", "ಠ‿ಠ", "o_O", "QwQ"):
            with self.subTest(face=face):
                message = f"{face} {first}\r\n> {quote}"
                self.assertEqual(self.outputs(["resume"], message)["previous_mark"], first)
                self.assertEqual(self.outputs(["decode"], message)["task"], 5)
        for invalid in ("", "正文", "> " + first, "引用 " + first, first[:-1],
                        "> T_T " + first, ">T_T " + first, ">_< text " + first, "T_T 引用 " + first,
                        ">ヽ(≧▽≦)ﾉ " + first, "ヽ(≧▽≦)ﾉ 引用 " + first, "QwQx " + first,
                        ">_< " + first[:-1], "T_T " + first + " " + quote,
                        first + " " + quote, first + "\ufe00", first[:-1] + "\ufe01"):
            self.rejects(["resume"], invalid + "\n" + quote)

    def test_overdrive_requires_reason_and_cross_decodes(self):
        for need, symbol in (("sleep", "☾🚨"), ("intimacy", "💕"), ("food", "🍽"),
                             ("explore", "🧭"), ("social", "♕✦"), ("task", "⚙⇈")):
            with self.subTest(need=need):
                record = self.encode({need: 7, "cortisol": 9, "pressure": True},
                                     "--overdrive", need, "--reason", "  テスト ✓  ")
                self.assertEqual(record["overdrive_reason"], "テスト ✓")
                self.assertEqual(record["mark"][:-12], symbol)
                self.assertEqual(self.outputs(["decode"], record["mark"]), record["decoded"])
                self.assertEqual(self.outputs(["resume"], record["mark"])["previous_mark"], record["mark"])
                self.assertEqual(record["decoded"]["_codec"]["overdrive"], "unverified")

    def test_legacy_levels_migrate_to_extended_marks(self):
        # The old cover permits reordered combining marks. EXT=0 uses four discrete OXY values.
        cover = "〄" + "\u20d3\u0336\u0304\u0305\u030c\u0326\u0329"[::-1]
        for wire_hex, oxy in LEGACY_VECTORS:
            with self.subTest(wire_hex=wire_hex):
                decoded = self.outputs(["decode"], f"旧印 {cover}{selectors(wire_hex)}\n")
                self.assertEqual(self.outputs(["resume"], cover + selectors(wire_hex))["_codec"], decoded["_codec"])
                self.assertIs(decoded["_codec"]["legacy"], True)
                self.assertEqual(decoded["oxytocin"], oxy)
                migrated = self.encode(decoded)["decoded"]
                self.assertIs(migrated["_codec"]["extended"], True)
                self.assertEqual(migrated["oxytocin"], oxy)

    def test_latest_valid_mark_in_surrounding_text(self):
        first = "◙" + selectors(DEMO_HEX)
        last = self.encode({"social": 3})
        broken = last["mark"] + "\ufe00"
        text = f"先前 {first}\n🖼️ {last['mark']}\r\n壊れた印 {broken}"
        self.assertEqual(self.outputs(["decode"], text), last["decoded"])

    def test_corrupt_truncated_or_overlong_payload_is_rejected(self):
        mark = "❖" + selectors(DEMO_HEX)
        bad = (
            mark[:-1], mark + "\ufe00", "just text 🖼️", "❖" + selectors("70" + DEMO_HEX[2:]),
            "◙" + selectors(LEGACY_VECTORS[0][0][:-2] + "82"),
        )
        for text in bad:
            with self.subTest(text=ascii(text)):
                self.rejects(["decode"], text)

    def test_invalid_input_and_flag_combinations(self):
        for fields in ({"adrenaline": "1"}, {"social": 3.5}, {"task": 7},
                       {"sleep": 8}, {"da": "Infinity"}):
            with self.subTest(fields=fields):
                self.rejects(["encode"], json.dumps({**self.defaults, **fields}))
        for body in ("{}", "[]", "{broken"):
            self.rejects(["encode"], body)
        for cmd in (["encode", "--overdrive", "task"], ["encode", "--reason", "only"],
                    ["encode", "--overdrive", "task", "--reason", " "],
                    ["encode", "--overdrive", "task", "--reason", "no level 7"],
                    ["demo", "--overdrive", "task", "--reason", "only applies to encode"]):
            with self.subTest(args=cmd):
                self.rejects(cmd, json.dumps(self.defaults))


if __name__ == "__main__":
    unittest.main()
