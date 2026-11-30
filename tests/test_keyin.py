"""Standard-library regression suite for Keyin v3 wire format and runtime."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'keyin' / 'scripts' / 'keyin.py'
spec = importlib.util.spec_from_file_location('keyin_codec', SOURCE)
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)


class KeyinCodecTests(unittest.TestCase):
    def test_exact_wire_layout_and_bijective_roundtrip(self):
        mark, normalized = k.encode_mark(k.DEFAULT)
        self.assertEqual(sum(x[1] for x in k.FIELDS), 96)
        self.assertEqual(len(mark), 8 + 12)
        data = k.read_mark(mark)
        for name in k.DEFAULT:
            self.assertEqual(data[name], normalized[name], name)
        self.assertTrue(data['_codec']['extended'])
        self.assertEqual(len(bytes.fromhex(data['_codec']['bytes_hex'])), 12)

    def test_quantization_round_half_up(self):
        self.assertEqual(k.quantize(1.0, 5, 0, '2'), 1)
        self.assertEqual(k.quantize(3.0, 5, 0, '2'), 2)
        self.assertEqual(k.quantize(-1.0, 5, 0, '2'), 0)
        self.assertEqual(k.quantize(1000.0, 5, 0, '2'), 31)

    def test_alternate_mark_order_decodes(self):
        mark, _ = k.encode_mark(k.DEFAULT)
        alternate = k.CORE + ''.join(reversed(mark[1:8])) + mark[8:]
        self.assertEqual(k.read_mark(alternate)['da'], k.read_mark(mark)['da'])

    def test_corruption_and_invalid_mark_rejected(self):
        mark, _ = k.encode_mark(k.DEFAULT)
        self.assertRaises(ValueError, k.read_mark, mark[:-1])
        self.assertRaises(ValueError, k.read_mark, mark.replace('\u20d3', '', 1))
        wrong = mark[:8] + k.vs_for(99) + mark[9:]
        self.assertRaises(ValueError, k.read_mark, wrong)
        self.assertRaises(ValueError, k.read_mark, '〄' + 'other text')
        self.assertRaises(ValueError, k.read_mark, mark + '\ufe00')
        # A corrupted previous candidate does not conceal the latest valid mark.
        self.assertEqual(k.read_mark(wrong + ' hello ' + mark)['da'], k.DEFAULT['da'])

    def test_legacy_ext0_migrates_to_extended(self):
        q, _ = k.norm_values(k.DEFAULT)
        q['oxyhi'] = 2
        q['oxylo'] = 0
        q['version'] = 3
        q['ext'] = 0
        q['crc'] = k.crc(q, legacy=True)
        n = 0
        for name, width in k.FIELDS:
            n = (n << width) | q[name]
        raw = n.to_bytes(12, 'big')
        legacy_mark = k.SKELETON + ''.join(k.vs_for(x) for x in raw)
        obj = k.read_mark(legacy_mark)
        self.assertEqual(obj['oxytocin'], 5.0)
        self.assertTrue(obj['_codec']['legacy'])
        migrated, _ = k.encode_mark(obj)
        self.assertTrue(k.read_mark(migrated)['_codec']['extended'])

    def test_reserved_overdrive_does_not_become_ordinary_level(self):
        state = dict(k.DEFAULT, social=7)
        self.assertRaises(ValueError, k.encode_mark, state)

    def test_state_does_not_include_real_human_health(self):
        mark, normalized = k.encode_mark(k.DEFAULT)
        self.assertNotIn('user', json.dumps(normalized))
        self.assertNotIn('patient', json.dumps(normalized))
        self.assertNotIn('project', json.dumps(normalized))


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.t0 = datetime(2026, 10, 30, 8, tzinfo=timezone.utc)

    def test_elapsed_time_and_idempotent_tick(self):
        r = k.new_runtime(self.t0)
        result = k.step_runtime(r, self.t0 + timedelta(hours=5), [], 'run-a')
        self.assertGreaterEqual(result['values']['social'], r['values']['social'])
        self.assertEqual(k.read_mark(result['mark'])['social'], result['values']['social'])
        duplicate = k.step_runtime(result, self.t0 + timedelta(hours=6), [], 'run-a')
        self.assertTrue(duplicate['_idempotent'])
        self.assertEqual(duplicate['time'], result['time'])
        updated = k.step_runtime(result, self.t0 + timedelta(hours=6), [], 'run-b')
        old_replay = k.step_runtime(updated, self.t0 + timedelta(hours=7), [], 'run-a')
        self.assertTrue(old_replay['_idempotent'])
        self.assertEqual(old_replay['time'], updated['time'])
        self.assertRaises(ValueError, k.step_runtime, result, self.t0, [], 'run-c')

    def test_actions_only_settle_with_explicit_events(self):
        r = k.new_runtime(self.t0)
        a = k.step_runtime(r, self.t0 + timedelta(hours=1), [], 'first')
        b = k.step_runtime(r, self.t0 + timedelta(hours=1), ['socialized'], 'first')
        self.assertLessEqual(b['values']['social'], a['values']['social'])
        self.assertGreater(b['values']['oxytocin'], a['values']['oxytocin'])
        self.assertRaises(ValueError, k.step_runtime, r, self.t0, ['imagined-contact'], 'bad')

    def test_scheduled_silence_default_and_quiet_override(self):
        r = k.new_runtime(self.t0)
        self.assertEqual(k.recommend(r, scheduled=True, quiet=False, now=self.t0)['action'], 'silent')
        self.assertEqual(k.recommend(r, scheduled=True, quiet=True, now=self.t0)['action'], 'silent')
        self.assertEqual(k.recommend(r, scheduled=False, quiet=False, now=self.t0)['action'], 'respond')

    def test_atomic_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / 'private' / 'state.json'
            k.save_file(target, k.new_runtime(self.t0))
            old = k.load_file(target)
            self.assertEqual(k.read_mark(old['mark'])['heart_rate'], old['values']['heart_rate'])
            self.assertEqual(len(list(target.parent.iterdir())), 1)


if __name__ == '__main__':
    unittest.main()
