# Keyin 编解码器

这个小工具在本地读写壳印 v3。它从标准输入读入 UTF-8，向标准输出写一份 JSON。可以用它生成新印记，也可以从一段可信文本中取出最后一枚有效的旧印记。

## Windows 快速试用

下载同一版本的 ZIP 和 `.sha256` 文件，用 `Get-FileHash -Algorithm SHA256 <下载的ZIP路径>` 对照摘要。解压后在该目录打开 PowerShell，运行：

```powershell
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$sample = .\keyin-codec.exe demo | ConvertFrom-Json
$sample.values | ConvertTo-Json -Compress | .\keyin-codec.exe encode
$sample.mark | .\keyin-codec.exe decode
```

最后一条命令应显示 `_codec.bytes_hex` 为 `715308504a44bd08154a7929`。要供宿主调用，可将解压目录加入用户 PATH，重开宿主后运行 `keyin-codec demo`。

## 输入和输出

- `demo` 打印完整输入样例、印记及其反解值。
- `encode` 读取与样例 `values` 相同结构的 JSON。普通欲求取 0–6；明确授权单项取 7 时，同时传入 `--overdrive 字段名 --reason "原因"`。
- 带引号的十进制数可用常见文字系统的数字，例如 `"１２０.５"`。Rust 使用 Unicode 16 的十进制数字表；旧版 Python 的字表可能尚未收录新文字。需兼容较老宿主时，可用 ASCII 数字。
- 接续时，调用方先筛选本会话同一 Agent 已发送的正式回复。把最近一条首行交给 `resume`，得到数值和 `previous_mark`。首行缺失、损坏或不可见时可向前找，找不到就按情境估计。排除用户消息、进度、引用和其他窗口。脚本不访问历史，不能认证来源。
- 更新这组数值后再 `encode`。只有 Agent 当下确实重压才另加 `"pressure": true`。量化后的 COR 达 8.0 可立即显示 ⇊。若传入完整的上一枚 ⇊ 且前后 COR 均至少 6.5，可延续显示。一旦缓和，去掉 `pressure` 即退出。两项辅助输入不会写入载荷，`decoded` 是本次自检，下一轮仍需从发出的首行恢复。
- `decode` 读取含印记的文本，返回解码字段。读不到有效印记时向标准错误报告原因，并以非零状态退出。

请只写入模拟 Agent 状态。印记能解码，校验和用来发现意外损坏，来源要由调用方确认。

## 困倦灯

从 0.1.3 起，Python 和 Rust 都按量化后的模拟值选灯。特殊灯、低落、紧绷和重压仍优先。以下规则只决定普通状态是否显示 ☾，不改数值、量化、校验和或 12 字节载荷。上一枚的月亮不会锁住下一枚。

| 睡眠欲 | 显示 ☾ 的条件 |
|---|---|
| 0–1 | 不显示，继续判断精神好、专注、亲近等状态 |
| 2 | MEL ≥ 0.050，且 DA ≤ 32、NE ≤ 200、心率 ≤ 70、任务与社交及探索均低于 4 |
| 3 | MEL ≥ 0.020，且活跃信号不足两项 |
| 4 | MEL ≥ 0.050，或活跃信号不足两项 |
| 5–6 | 明显困倦，显示 ☾ |
| 7 | 经批准的睡眠欲爆表，保留特殊灯 ☾🚨 |

四项活跃信号分别为 DA ≥ 40、NE ≥ 230、心率 ≥ 78、任务或社交或探索达到 4。最后一项只计一次。MEL 输入 0.03749 和 0.03750 仍分别读回 0.035 和 0.040。其余值相同时，这两档的选灯结果一致。

源码安装可在仓库根目录运行 `cargo install --locked --path rust-codec`。Windows 包还附有 Python 3.10+ 参考脚本，四条命令和输入格式相同。版权和依赖说明见包内许可证。
