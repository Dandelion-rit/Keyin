# 上游与差异（UPSTREAM）

- 上游：**keyin / 壳印** v0.1.7
- 作者：**Dandelion-rit**（MIT）
- 来源：Codex 插件缓存 `~/.codex/plugins/cache/created-by-me-remote/keyin/0.1.7`
  （最初是从上游 v0.1.5 包起步移植）
- 许可证：[LICENSE](LICENSE)（与上游相同，Copyright (c) 2026 Dandelion-rit）

## 上游结构（0.1.7）

```
.codex-plugin/plugin.json   Codex 插件清单（skills、hooks、interface；author = Dandelion-rit）
hooks/hooks.json            UserPromptSubmit → node hooks/context.cjs
hooks/context.cjs           从 SKILL.md 截取 <!-- turn --> 段，作为 additionalContext 输出
skills/keyin/SKILL.md       Keyin 规则书（含 <!-- turn --> 每轮段与 HUD/小时模式说明）
skills/keyin/scripts/codec.py  96 位壳印 v3 编解码（标准库）
LICENSE                     MIT（Copyright (c) 2026 Dandelion-rit）
```

## 本仓库的对应关系

| Codex | DSH |
|---|---|
| `.codex-plugin/plugin.json` + marketplace 缓存 | `package.json`（`dsh.bundle.patch`）+ `cordis.patch.yml` |
| `hooks/hooks.json` 的 `UserPromptSubmit` 命令 | 移除；改为 `ctx.systemPrompt.section()` 常驻系统提示段 |
| `hooks/context.cjs` 读取 `<!-- turn -->` 并附加 `additionalContext` | `index.js` 做同样的截取，但作为系统提示段文本（每次组装重新读取 SKILL.md） |
| `skills/keyin/SKILL.md`、`scripts/codec.py` | 安装到 `~/.dsh/skills/keyin/`（规则文本与脚本内容保持原样，仅平台相关段落改写） |
| Codex `automation_update` 每小时 heartbeat | DSH `schedule_create`（`every_seconds: 3600`）/ `schedule_list` / `schedule_delete` |
| Codex Visualize / App Block HUD | DSH 紧凑 Markdown 文本 HUD |
| 宿主 Python 3.10+ | DSH 自带 Python（`load_workspace_dependencies` 给出绝对路径） |

## 0.1.5 → 0.1.7 的同步内容

1. 插件清单及许可证使用项目作者的公开署名。
2. **Agent 喜好食物**：HUD 第三块从「🍮 当前欲求」改为「**所选食物图标＋当前欲求**」；当前 Agent 按自己喜欢的食物选一枚图标，已有偏好就沿用，没有设定时自选，不必问用户，也**不写入壳印**（不占每轮印记的空间）。
3. 其余不变：`<!-- turn -->` 规则、`codec.py`、`hooks` 均未改（codec.py SHA-256 与 0.1.5 相同）。

## 行为差异

- **注入点**：Codex 在每次用户提交时以 additionalContext 临时附加；DSH 把它放进
  常驻系统提示段，因此每个模型步骤都可见，且不会在聊天记录里新增上下文条目。
  代价是该规则文本会作为提示的一部分反复计入请求（与其它系统提示段相同）。
- **规则更新**：DSH 每次组装系统提示时重新读取 `~/.dsh/skills/keyin/SKILL.md`，
  改完规则下一次模型步骤生效，无需重启；停用插件即恢复。
- **图标定制**：HUD 第三块允许各 Agent 选择食物或能量符号，例如 🔋。
- **DSH 显示适配**：可见骨架从上游的 `〄 + 符号组合符` 换成单个单色符号，
  并按当前状态自动选择（⚙专注 ♕亲近 ❖平常 ♪轻快 ☾困 ☀精神好 💧难过 ✿冷静 ⇊压力 ⚡紧绷；睡眠爆表→☾🚨，亲密爆表→💕，食欲爆表→🍽，探索爆表→🧭，社交爆表→♕✦，任务爆表→⚙⇈，超级紧绷→⚡⚡）。
  12 字节载荷与字段语义不变；此前的 `◙`、`● + 组合笔画`、上游 `〄 + 组合符` 三种历史骨架
  仍可解码。
- **编码脚本**：除上述 DSH 显示适配外，编码/量化/校验逻辑与上游逐字相同。
- **内置技能**：插件自 0.2.0 起在包内附带 `skills/keyin/` 副本；优先读用户 `~/.dsh/skills/keyin/`，读不到时回退包内副本，所以只装插件也能用。
