# Keyin / 壳印 · Antigravity 原生插件

这里是插件根目录。安装后，Keyin 在首次调用模型前提供简短规则，回复以「颜文字＋空格＋壳印」独立成段，空一行再写正文。两个换行符能避免 Markdown 把正文并入首段。`resume` 仍只读第一行。状态可从印记解码，请勿放入个人资料。

## 安装

只选一个位置。若已有同名插件，先核对本机定制和备份，避免覆盖或同时加载两份。

| 环境 | 准备插件目录 |
| --- | --- |
| Windows | 直接使用本目录。需允许本地脚本运行的 Windows PowerShell 5.1。钩子不依赖 Node 或 Python。 |
| macOS / Linux | 把本目录复制到暂存位置，将副本里的 `hooks/posix.json` 复制为根目录的 `hooks.json`。需要宿主能找到 Python 3.10+ 的 `python3`，只用标准库。 |

两端均优先用 PATH 中的 `keyin-codec` 0.1.3 或更新版本处理壳印。未安装时，编解码需真实的 Python 3.10+ 运行 `skills/keyin/scripts/codec.py`。Windows 的商店占位程序不能代替解释器。可用 `keyin-codec --help` 或 Python 执行脚本的 `demo` 命令检查。

有 Antigravity CLI 时，在仓库根目录按平台选择一组命令。安装前请检查脚本和钩子权限，安装目录按只读使用。

Windows PowerShell

```powershell
agy plugin validate ./antigravity
agy plugin install ./antigravity
```

macOS / Linux

```sh
stage=$(mktemp -d) &&
  cp -R ./antigravity "$stage/keyin" &&
  cp "$stage/keyin/hooks/posix.json" "$stage/keyin/hooks.json" &&
  agy plugin validate "$stage/keyin" &&
  agy plugin install "$stage/keyin"
```

也可以将准备好的插件目录以 `keyin` 为目录名放在工作区的 `.agents/plugins/` 或全局的 `~/.gemini/config/plugins/` 下。确认 `plugin.json`、`hooks.json` 和 `skills/` 同级。按[官方安装说明](https://antigravity.google/docs/plugins/)查看、启用或停用。不要另外注册全局钩子。

## 运行与验证

- [原生钩子](https://antigravity.google/docs/build-plugins/)以插件目录为工作目录。Windows 使用 `cmd.exe` 调用 PowerShell，macOS 和 Linux 使用 `sh` 调用 Python。两个配置中都只有一项 `PreInvocation`，超时 5 秒。
- 只在 `hookEventName` 等于 `PreInvocation` 且 `invocationNum` 为整数 0 时，注入 [SKILL.md](skills/keyin/SKILL.md) 的完整每轮规则。后续编号、缺失字段或规则不可读时返回 `{}`。钩子不读取聊天文件、不保存状态、不联网。
- [官方事件说明](https://antigravity.google/docs/hooks/)将首次调用编号定义为 0。注入的系统消息会保留在历史中，每次收到符合条件的事件都会注入。此处只按编号过滤，不做跨轮去重，也不保证所有版本的编号重置时机相同。
- 在仓库根目录运行 `python tests/test_antigravity.py` 进行本机脚本自测。真实验收还要在宿主里连续对话两轮，其中一轮包含工具调用。查看首调用是否注入、工具返回后是否跳过，核对正文从第三行开始，并让下一轮从上一条正式回复首行恢复。脚本通过不代表宿主已经挂载或模型一定遵循排版。
- 小时模式默认关闭。仅按用户要求用 [`/schedule`](https://antigravity.google/docs/commands/schedule/) 安排当前会话每小时一次行动机会，电脑和会话需保持运行。先查重，只取消本会话对应的提醒。安装不会创建任务。

维护时同步 Codex 版的 LICENSE 与 codec.py。每轮规则与 DSH 保持一致，宿主入口、运行环境和小时模式按各自文档维护。
