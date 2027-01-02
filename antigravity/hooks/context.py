"""Antigravity native PreInvocation hook for POSIX hosts."""
import json
from pathlib import Path
import sys


def response(event):
    if not isinstance(event, dict) or event.get("hookEventName") != "PreInvocation":
        return {}
    number = event.get("invocationNum")
    if type(number) is not int or number != 0:
        return {}

    skill = Path(__file__).resolve().parents[1] / "skills/keyin/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    start, end = "<!-- turn -->", "<!-- /turn -->"
    if text.count(start) != 1 or text.count(end) != 1:
        return {}
    rules, closed, _ = text.partition(start)[2].partition(end)
    if not closed or not rules.strip():
        return {}
    message = f"Keyin 每轮入口已触发。\n{rules.strip()}\n需要转印或设置小时模式时读取：{skill}"
    return {"injectSteps": [{"systemMessage": {"systemMessage": message}}]}


if __name__ == "__main__":
    try:
        result = response(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))
    except (OSError, ValueError, RecursionError):
        result = {}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode())
