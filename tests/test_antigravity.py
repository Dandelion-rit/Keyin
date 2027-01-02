"""Exercise the packaged commands without installing a plugin or contacting a host."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "antigravity"
SKILL = Path("skills/keyin/SKILL.md")
CODEC = SKILL.parent / "scripts/codec.py"
EVENT = {"hookEventName": "PreInvocation", "invocationNum": 0}


def turn(text):
    return text.split("<!-- turn -->", 1)[1].split("<!-- /turn -->", 1)[0].strip()


class AntigravityTests(unittest.TestCase):
    def test_package_and_shared_rules(self):
        manifest = json.loads((PLUGIN / "plugin.json").read_bytes())
        self.assertEqual(set(manifest), {"name", "displayName", "description", "version", "author"})
        self.assertEqual(manifest["name"], "keyin")
        self.assertFalse((PLUGIN / "hooks/hooks.json").exists())
        for name in ("hooks.json", "hooks/posix.json"):
            hooks = json.loads((PLUGIN / name).read_bytes())
            command = hooks["keyin-turn"]["PreInvocation"][0]["command"]
            handler = {"type": "command", "command": command, "timeout": 5}
            self.assertEqual(hooks, {"keyin-turn": {"PreInvocation": [handler]}})
            self.assertTrue((PLUGIN / command.split()[-1]).is_file())
        codex = ROOT / "plugin/keyin"
        self.assertEqual((PLUGIN / "LICENSE").read_bytes(), (codex / "LICENSE").read_bytes())
        for folder in (PLUGIN, ROOT / "dsh", codex):
            self.assertEqual((folder / CODEC).read_bytes(), (codex / CODEC).read_bytes())
            text = (folder / SKILL).read_text(encoding="utf-8")
            self.assertIn(r"空一行接正文（连续两个换行符 \n\n", turn(text))
            self.assertIn(r"空一行接正文（连续两个换行符 \n\n", text.split("<!-- /turn -->", 1)[1])
        self.assertEqual(turn((PLUGIN / SKILL).read_text("utf-8")),
                         turn((ROOT / "dsh" / SKILL).read_text("utf-8")))

    def test_native_hook(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "壳印 test"
            shutil.copytree(PLUGIN, root)
            if os.name != "nt":
                shutil.copyfile(root / "hooks/posix.json", root / "hooks.json")
            group = json.loads((root / "hooks.json").read_bytes())["keyin-turn"]
            command = group["PreInvocation"][0]["command"]
            skill = root / SKILL
            rules = turn(skill.read_text(encoding="utf-8"))
            message = f"Keyin 每轮入口已触发。\n{rules}\n需要转印或设置小时模式时读取：{skill}"

            def invoke(event):
                data = event if isinstance(event, bytes) else json.dumps(event, ensure_ascii=False).encode()
                proc = subprocess.run(command, cwd=root, shell=True, input=data,
                                      capture_output=True, timeout=5, check=True)
                self.assertEqual(proc.stderr, b"")
                return proc.stdout

            output = invoke(dict(EVENT, lastUserInput="私有文本🍊\n", cwd="ignored"))
            self.assertEqual(json.loads(output.decode("utf-8")), {
                "injectSteps": [{"systemMessage": {"systemMessage": message}}],
            })
            for value in (1, 2, -1, None, False, "0", 0.0):
                with self.subTest(number=value):
                    self.assertEqual(invoke(dict(EVENT, invocationNum=value)), b"{}")
            for event in ({"hookEventName": "PreInvocation"}, {"invocationNum": 0},
                          dict(EVENT, hookEventName="PostInvocation"), [EVENT], b"{"):
                with self.subTest(event=event):
                    self.assertEqual(invoke(event), b"{}")
            skill.write_text("<!-- turn -->broken", encoding="utf-8")
            self.assertEqual(invoke(EVENT), b"{}")

    def test_blank_line_keeps_first_mark(self):
        def run(action, body=""):
            result = subprocess.run([sys.executable, "-B", PLUGIN / CODEC, action],
                                    input=body.encode("utf-8"), capture_output=True,
                                    timeout=5, check=True)
            return json.loads(result.stdout)

        sample = run("demo")
        other = run("encode", json.dumps(dict(sample["values"], task=5)))["mark"]
        for newline in ("\n", "\r\n"):
            reply = f"ヽ(≧▽≦)ﾉ {sample['mark']}{newline * 2}正文{newline}> {other}"
            self.assertEqual(run("resume", reply),
                             {**sample["decoded"], "previous_mark": sample["mark"]})


if __name__ == "__main__":
    unittest.main()
