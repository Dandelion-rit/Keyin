"""Regression checks for the minimal plugin's ADR input boundary."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
import unicodedata

SOURCE = Path(__file__).resolve().parents[1] / "plugin/keyin/skills/keyin/scripts/codec.py"
spec = importlib.util.spec_from_file_location("plugin_codec", SOURCE)
codec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(codec)


class PluginCodecTests(unittest.TestCase):
    def test_mel_alone_cannot_mask_an_awake_cover(self):
        for fields, expected in (({}, "❖"), ({"ne": 160}, "✿"),
                                 ({"task": 4}, "⚙"), ({"da": 40}, "☀"),
                                 ({"social": 4}, "♕"), ({"social": 3}, "♪")):
            for sleep in (0, 1):
                for level in range(16):
                    state = dict(codec.DEFAULT, **fields, sleep=sleep, melatonin=level / 200)
                    self.assertEqual(codec.encode_mark(state)[0][:-12], expected)

    def test_sleep_evidence_and_activity(self):
        # Check each MEL code. More sleep need cannot turn the moon off.
        for fields, minimum_sleep in (
            ({"ne": 200}, (4, 3, 2)),        # quiet
            ({}, (4, 3, 3)),                 # neutral
            ({"task": 4, "social": 6, "explore": 5}, (4, 3, 3)),  # one activity signal
            ({"da": 40, "ne": 230}, (5, 5, 4)),
            ({"task": 4, "heart_rate": 78}, (5, 5, 4)),
        ):
            for level in range(16):
                threshold = minimum_sleep[(level >= 4) + (level >= 10)]
                for sleep in range(7):
                    state = dict(codec.DEFAULT, **fields, sleep=sleep, melatonin=level / 200)
                    with self.subTest(fields=fields, level=level, sleep=sleep):
                        self.assertEqual(codec.encode_mark(state)[0][:-12] == "☾", sleep >= threshold)

    def test_dsh_and_codex_use_the_same_codec(self):
        dsh = SOURCE.parents[5] / "dsh/skills/keyin/scripts/codec.py"
        self.assertEqual(SOURCE.read_bytes(), dsh.read_bytes())

    def test_resume_requires_a_whole_face_for_quote_like_prefixes(self):
        mark, _ = codec.encode_mark(dict(codec.DEFAULT, pressure=True, cortisol=8))
        old, _ = codec.encode_mark(codec.DEFAULT)
        expected = {**codec.read_mark(mark), "previous_mark": mark}
        for face in ("T_T", "ಠ_ಠ", ">_<", "Q_Q",
                     "ヽ(≧▽≦)ﾉ", "٩(ˊᗜˋ*)و", "ᕙ( •̀ ᗜ •́ )ᕗ", "T^T", "ಠ‿ಠ", "o_O", "QwQ", "( •ᴗ• )"):
            with self.subTest(face=face):
                self.assertEqual(codec.resume(f"{face} {mark}\r\n> {old}"), expected)
        for prefix in (">", "> T_T", ">T_T", ">_< text",
                       ">ヽ(≧▽≦)ﾉ", "ヽ(≧▽≦)ﾉ 引用", "QwQx", "T_T 引用", "引用", "a_b",
                       "》", "`", "「", "“", '"', "'"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                codec.resume(f"{prefix} {mark}\n{old}")

    def test_high_cortisol_alone_does_not_mask_everyday_states(self):
        for change, symbol in (({"social": 4}, "♕"), ({"social": 3}, "♪"),
                               ({"task": 5}, "⚙"), ({"sleep": 3}, "☾")):
            for cor in (4.74, 4.75, 5.25, 7.75, 9):
                mark, _ = codec.encode_mark({**codec.DEFAULT, **change, "cortisol": cor})
                self.assertEqual(mark[:-12], symbol)
                self.assertEqual(codec.resume(mark)["cortisol"], codec.read_mark(mark)["cortisol"])

    def test_legacy_mark_accepts_reordered_combining_marks(self):
        raw, _ = codec.pack(codec.DEFAULT)
        legacy = codec.LEGACY_SKELETON + "".join(codec.vs_for(b) for b in raw)
        reordered = legacy[0] + "".join(reversed(legacy[1:8])) + legacy[8:]
        for mark in (legacy, unicodedata.normalize("NFC", legacy), reordered):
            with self.subTest(mark=repr(mark[:8])):
                self.assertEqual(codec.read_mark(mark)["_codec"]["bytes_hex"], raw.hex())
        duplicate = legacy[:1] + legacy[1] + legacy[1:7] + legacy[8:]
        with self.assertRaises(ValueError):
            codec.read_mark(duplicate)

    def test_adrenaline_accepts_only_binary_values(self):
        for value in (0, 1, 0.0, 1.0, False, True):
            with self.subTest(valid=value):
                mark, _ = codec.encode_mark(dict(codec.DEFAULT, adrenaline=value))
                self.assertEqual(codec.read_mark(mark)["adrenaline"], int(value))
        for value in ("0", "1", 2, -1, None, [], {}, float("nan"), float("inf")):
            with self.subTest(invalid=repr(value)):
                with self.assertRaises(ValueError):
                    codec.encode_mark(dict(codec.DEFAULT, adrenaline=value))

    def test_cli_rejects_string_zero_without_emitting_a_mark(self):
        result = subprocess.run(
            [sys.executable, "-B", str(SOURCE), "encode"],
            input=json.dumps(dict(codec.DEFAULT, adrenaline="0")),
            text=True, capture_output=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("adrenaline", result.stderr)


if __name__ == "__main__":
    unittest.main()
