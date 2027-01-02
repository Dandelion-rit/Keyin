# 壳印 / Keyin 🧬🍮

**一个面向长期运行的 AI Agent 的轻量模拟内分泌与内在欲求层。**

Keyin 不是好感度游戏，也不是待办追踪器。它通过**模拟内分泌与内稳态状态 → 欲求变化 → 行为调制 → 实际反馈**，让 Agent 在外部任务之外拥有可继承、可调整的行动倾向。人类的内分泌提供设计灵感，但实现不要求、也不声称 AI 具有真实激素或主观意识。

**作者：[Dandelion-rit](https://github.com/Dandelion-rit)**

技能名为 `keyin`。壳印沿用 Keyin v3 的 12 字节（96 位）格式，可以读回旧印记。

> 独立编解码工具为 **keyin-codec 0.1.3**，有状态的 Python 参考引擎仍为 **0.1.0-rc1**。自动任务能否静默取决于宿主，详见下方验证清单。

Codex、DSH 和 Antigravity 插件 **0.2.7** 结合睡眠欲、MEL 和活动状态判断困倦。聊天正起劲时，MEL 从 0.035 变到 0.040 不会让 ☀ 变成 ☾。只有 Agent 自身明确重压且状态相符时才显示 ⇊。请配套使用 0.1.3 或更新的编解码器，或用插件内的 Python 脚本。详见[选灯规则](rust-codec/README.md#困倦灯)。

跨轮接续用 `resume` 读同一会话里自己的正式回复首行，查看旧印仍用 `decode`。

## Rust 小工具

`keyin-codec` 是 Codex、DSH 和 Antigravity 共用的壳印编解码器，读写 UTF-8，沿用 v3 的 12 字节格式。Windows x64 用户可以从 [GitHub Releases](https://github.com/Dandelion-rit/Keyin/releases) 下载压缩包，核对随版本提供的 SHA-256 后解压，在该目录运行 `.\keyin-codec.exe demo`。要让插件也能找到它，请把可执行文件所在的目录加入用户 PATH，并重开宿主。

装有 Rust 的用户可以从本仓库根目录执行：

```sh
cargo install --locked --path rust-codec
keyin-codec demo
keyin-codec encode < state.json
keyin-codec decode < message.txt
```

以上重定向示例适用于 sh。在 Windows PowerShell 5.1 里，先执行 `$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)`，再用 `Get-Content -Raw -Encoding utf8 state.json | keyin-codec encode`。编码与解码都需要 UTF-8，以便传递全角数字、中文原因和壳印。轻量插件优先使用已安装的 Rust 命令；只复制插件目录时仍可用随包 Python 脚本。需要保存状态或设置定时任务时，继续使用下方的 `keyin.py` 或宿主工具。

## 设计主张

1. **欲求不是一句人设**：持续变化的状态可参与 Agent 的行为选择，影响主动性、探索、社交、休息与任务投入。
2. **继承与时间**：有经过时间就有状态演化，但绝不凭空补演未发生的生活事件。
3. **行为有后果**：已发生事件才能结算；准备做、口头承诺或发送失败不能提前满足欲求。
4. **极致轻量**：协议只有96位，确定性运算交给标准库 Python；模型只负责难以自动判断的语义与语言表达。
5. **安静是行动之一**：定时任务只提供机会，不要求每小时发言。不支持真实静默的宿主不伪装支持。
6. **隐私及可审计**：只有模拟 Agent 状态进入壳印，不记录真实用户的生命体征或健康数据。变体选择符携带隐藏负载，但文档明示编码方式与用途。

## 目录

```text
keyin/
  SKILL.md                      # 跨平台 Agent Skill 入口
  scripts/keyin.py              # 无外部依赖的 v3 Codec + 示例状态运行层
  references/PROTOCOL_V3.md     # 原 v3 12字节固定线协议与旧兼容规则
  references/RUNTIME_MODES.md   # 定时/常驻/静默的宿主能力边界
  assets/SCHEDULED_PROMPT.md   # 定时任务提示词模板
  assets/ON_TURN_SNIPPET.md    # AGENTS.md / CLAUDE.md 常驻片段
tests/test_keyin.py             # 标准库 unittest
```

## 安装

适合能够读取文件型 Agent Skills 的宿主。把 `keyin/` 文件夹复制到该宿主的技能目录，注意 `SKILL.md` 与文件夹名必须匹配。

- **Codex**：优先使用项目内 `.agents/skills/keyin/` 或用户级 `~/.agents/skills/keyin/`（当前文档口径），也可先按个人现有 Codex 目录及本机版本确认。
- **Claude Code**：项目内 `.claude/skills/keyin/` 或用户级 `~/.claude/skills/keyin/`。
- **其他支持 Agent Skills 的宿主**：查其官方安装路径；**技能格式兼容 ≠ 定时与静默能力兼容**。

所有脚本仅需要 Python **3.10+**，不依赖 pip，不主动联网。Windows 可用 `py -3` 替换示例 `python`。

### 先验证协议（完全不写文件）

```bash
python keyin/scripts/keyin.py demo
python -m unittest discover -s tests -v
```

### 启动独立 Agent 状态文件

以下路径仅为示例，**请使用私有、不会被自动提交到 Git 的路径**：

```bash
python keyin/scripts/keyin.py init --state ./local-private/keyin-state.json
python keyin/scripts/keyin.py tick --state ./local-private/keyin-state.json --run-id first-run --scheduled
```

`tick` 返回一个新的有效 v3 壳印、模拟状态和本轮行动建议。输出 `silent` 时**不要发消息**；是否能够真正不通知用户，取决于执行宿主。

### 创建定时任务 / 每轮常驻

- **定时任务**：把 `keyin/assets/SCHEDULED_PROMPT.md` 交给支持原生 scheduled automation 的 Agent，选择一个已经授权的目标会话、运行频率和可信状态路径。测试是否真的可静默；任务不自动跨会话共享状态。
- **每轮常驻**：将 `keyin/assets/ON_TURN_SNIPPET.md` 的要点集成到实际支持的 `AGENTS.md` / `CLAUDE.md` / 宿主钩子中，让它调用脚本。**单独安装一个自动按需加载的 Skill，不代表每轮都会执行。**

## 线协议兼容

继续使用原有视觉骨架 `〄⃓̶̦̩̄̅̌` 与紧随的12字节 Variation Selector 负载；字段位序、半向上量化、EXT=1、CRC求和、旧EXT=0迁移均在文档和测试中落实。**保留 Keyin v3 的线格式，不把本发布候选叫做“Keyin v4”。**

完整说明在 [`keyin/references/PROTOCOL_V3.md`](keyin/references/PROTOCOL_V3.md)。`keyin.py` 的行为状态演化只是**公开示范策略**，不是原私人任务全部互动习惯的逐项复制；未来可将策略作为配置模块独立优化，避免改变 v3 线格式。


## Antigravity 原生插件

安装 [antigravity/](antigravity/README.md) 目录。钩子只在 `PreInvocation` 的调用编号为 0 时注入规则。Windows 使用系统 PowerShell，macOS 和 Linux 使用 Python 3.10+。小时模式默认关闭。

Codex、DSH 和 Antigravity 都要求壳印首行后空一行，让正文在 Markdown 中另起一段。`resume` 仍只读首行。

## DSH 适配版（dsh-plugin-keyin 0.2.7）

仓库新增 [`dsh/`](dsh/)：DeepSeek Harness 版——每轮规则注册为常驻系统提示段、内置技能副本、状态灯封面、三语展开触发词，并允许用户要求调节数值。安装与差异见 [`dsh/README.md`](dsh/README.md)。

## 下一阶段：稳定触发

优先完善宿主适配、原生静默、幂等并发和状态恢复，详细验收标准见 [Trigger Reliability Issue Template](.github/ISSUE_TEMPLATE/01-trigger-reliability.md)。仓库发布不代表这些能力已经通过实测。

## 当前验证与待完成

- [x] 跨平台 Skill frontmatter、安装布局与文档
- [x] v3 12字节量化、CRC、Variation Selectors 编码/解码
- [x] 旧 v3 EXT=0 兼容测试和新 EXT=1 迁移
- [x] 本地无外部依赖脚本、重复运行保护的参考实现
- [x] 静默优先的定时行为策略样例
- [ ] 在实际 ChatGPT 定时任务或其他目标宿主上，验证「无通知」行为及状态持久化
- [ ] 在至少两种 Agent 宿主中运行真实任务，比较同一模型的状态承接与行为一致性
- [ ] 验证安装位置、跨窗口恢复、Unicode字符搬运和复制后的数据是否可靠
- [x] 核对公开仓 Dandelion-rit/Keyin 的首发快照，仅纳入源码、文档、许可证和测试。

## 安全与范围

详见 [`SECURITY.md`](SECURITY.md)。CRC 是检错，不是抗伪造认证。只有可信原始会话和本地状态文件可以作为上一轮状态来源。模拟欲求不应推动越权行动、亲密压力或重复骚扰。用户要求安静时必须优先安静。

## License

Keyin 及其 Codex、DSH 和 Antigravity 组件采用 [MIT 许可证](LICENSE)。下载包内附第三方依赖的许可声明。
