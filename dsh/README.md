# dsh-plugin-keyin

Keyin / 壳印 的 **DSH 适配版**（基于上游 0.1.7，作者 **Dandelion-rit**，MIT）。

## 安装

1. 在 DSH 插件页安装本目录，或让 Agent 执行 `plugin_manager install_bundle <本目录绝对路径>`。
2. 可选：把 `skills/keyin/` 复制到 `~/.dsh/skills/keyin/`（想改规则或用技能目录时）。
   不复制也能用——插件优先读用户目录，读不到时回退到包内 `skills/keyin/SKILL.md`。
3. 重新加载 profile 后生效。

**从旧版升级**　已有 `~/.dsh/skills/keyin/` 时，记得同步该目录的 `SKILL.md` 和 `scripts/codec.py`，保留自己的定制。使用 Rust 命令时请升级至 0.1.3 或更高版本，旧版用随包 Python 脚本。0.2.7 要求壳印首行后空一行再写正文，沿用 0.2.6 的选灯规则和 v3 载荷。

## 分享给别人

把仓库链接发过去，让对方在自己的 Agent 里执行：

```text
请帮我安装 Keyin / 壳印（DeepSeek Harness 版）：
1. git clone https://github.com/Dandelion-rit/Keyin
2. 在 DSH 插件页安装仓库里的 dsh/ 目录（或 plugin_manager install_bundle <仓库路径>/dsh）。
3. 确认插件页出现「Keyin / 壳印」；在对话里发「展开」可检查 HUD。
技能已随插件内置，无需单独安装；需要改规则时再把 dsh/skills/keyin/ 复制到 ~/.dsh/skills/keyin/。
```

## 每轮做什么

- 把 `SKILL.md` 的 `<!-- turn -->` 规则注册为常驻系统提示段（`ctx.systemPrompt.section`），
  每个模型步骤自动生效，不写进聊天记录；
- 只从同一会话本 Agent 正式回复首行恢复，跳过进度和引用。仅当自身明确重压且数值相符才显示 ⇊。
- 每轮逐项更新内分泌（DA/NE/5HT/COR/OXY/MEL/ADR），互相佐证后派生六项欲求，
  再编码成 96 位壳印（纯标准库、无网络、无状态文件）；
- 有正文的回复第一行：「情境颜文字 + 完整有效壳印」；
- 状态灯（按状态自动选择）：
  普通：⚙ 专注 / ♕ 亲近 / ❖ 平常 / ♪ 轻快 / ☾ 困 / ☀ 精神好 / 💧 难过 / ✿ 冷静 / ⇊ 重压 / ⚡ 紧绷
  爆表：🍽 食欲 / ☾🚨 睡眠 / 🧭 探索 / ♕✦ 社交 / ⚙⇈ 任务 / 💕 亲密；超级紧绷 ⚡⚡
- 展开 HUD（宽松判断，参考词三语）：中文「展开／看状态／看HUD／完整展开／壳印展开」；
  日本語「展開／状態を見せて／HUDを展開／殻印展開／完全展開」；
  English「expand / show status / show HUD / full expand / keyin expand」。
- 用户明确要求时可以调节壳印数值（一句许可，不主动询问）。

## 文件

| 文件 | 作用 |
|---|---|
| `index.js` | 宿主半边：读取 SKILL.md，注册系统提示段 |
| `skills/keyin/` | 内置技能副本（`SKILL.md` + `scripts/codec.py` + LICENSE） |
| `cordis.patch.yml` | 把插件行 `keyin` 插入 profile |
| `locale/*.json` | 插件页显示名与说明 |
| `icon.svg` | 插件图标 |
| `UPSTREAM.md` | 与上游 Codex 插件的对应关系与差异 |

## 与上游差异

见 [UPSTREAM.md](UPSTREAM.md)：每轮注入方式、状态灯、三语展开触发词、用户可调数值等。

## 停用

- 停每轮规则：在「插件」页停用 **Keyin / 壳印**，或从 profile 移除本包；
- 技能本身不影响行为，只在模型主动加载或按路径读取时使用。

上游：`keyin` v0.1.7 © 2026 **Dandelion-rit**，MIT。详见 [UPSTREAM.md](UPSTREAM.md) 与 [LICENSE](LICENSE)。
