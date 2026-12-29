# 游牧录像核验工具

[查看这场比赛的库存曲线](https://yinita.github.io/aoe2-team-lab/evidence.html?match=493892817#stock) · [比赛页面](https://www.aoe2insights.com/match/493892817/) · [Windows 主机交接说明](WINDOWS_HANDOFF.md)

第一场为 2026 年 7 月 22 日的游牧 4v4，游戏构建 180059，时长 39:47.958。Yo 用埃塞俄比亚，旋律用日本，旋律队获胜。11 场中 3 场为构建 180059，另外 8 场为 188329。对应的原录像、空表和截图始终保存在本机。此公开目录只包含离线脚本和摘要清单。

## Windows 快速开始

1. 解压私人交接包，把整个目录放在本机。目录中应有 Start.cmd 和 yo-xuanlv-4v4.zip。GitHub 公开仓库不含这个内层录像包。已备有内层包时直接放在 prepare.py 旁，不用重新下载。
2. 安装有 Python 3.10 或更高版本时，双击 Start.cmd。工具只准备游牧一局，默认目录为用户主目录下的 AoE2-private。准备和收集结果均不需要第三方 Python 包。脚本不会发起软件下载、变更 Steam、启动游戏或发布任何文件。
3. 用游戏内的录像管理功能打开本地录像目录。把准备好的 build-180059 目录中这场录像复制进去。在可兼容的正版游戏上播放，先核对地图、双方文明和游戏时间。老录像可能需要当时的游戏版本，请保留当前安装。参见 [官方录像说明](https://support.ageofempires.com/hc/en-us/articles/9897722830100-Age-II-DE-Replays-on-PC)。
4. 若能取得相符的独立引擎导出，请按下方结构读取。只有结算画面时，按交接说明保存原图并核对后录入相应表格。双击 Results.cmd 生成待核验的本地结果包。核对后私下传回，避免把录像、账号表及截图推入公开仓库。

私人包另附 reference/roster.csv，可按局号、录像席位、文明和分队核对账号。没有安装 mgz 时，可将 reference/army 内对应的空表复制到工作目录的 army 子目录。请保留已填写的表格。

## 命令行

在本目录用 PowerShell 操作。Linux 上可将 py -3 换成 python3，并指定对应的本地路径。

```powershell
$work = Join-Path $HOME 'AoE2-private'
py -3 prepare.py .\yo-xuanlv-4v4.zip --workdir $work
py -3 analyze.py $work
py -3 results.py $work
```

prepare.py 支持 --savegame 参数，需指向游戏打开的已有本机目录。只复制选中录像，同名录像若内容不同，会保留原件并报错。首局核验成功后，prepare.py 和 analyze.py 可加 --all 处理全部。results.py 会跳过空表，拒绝打包全部为空的结果。工作目录可能含私人信息，应放在本机非同步目录。

## 数据含义与运行条件

- 普通 DE 文件中的指令、时代、操作和同步点用 analyze.py 解析。需要 mgz 1.8.51，离线环境先查本地依赖缓存。缺少 mgz 时，Start.cmd 仍可准备首局。Python 解析器没有运行游戏模拟。
- 分析输出在 audit 目录。stock.csv 每行是一个游戏时点的四资源库存读数，不能当作累计采集。commands_and_stock_only 表示尚未核实引擎指标，JSON 中 engine 为空。未核实的数字保持空白。
- 已有合法 [SAGE](https://huggingface.co/datasets/Siewart/sage) 同结构导出时，把文件放在工作目录 engine/493892817.parquet.zip。需要 pyarrow，实测版本 24.0.0。要求 world、players、entities、events、masters 和 settings 六张同名 Parquet 表。核对账号、双方分队、胜负、地图、时长及可核对的文明。有内置数字局号时也必须一致。匹配后才显示 matched_engine_input。请保留原始导出供完整库再校验。
- 此工具不能直接读取 .caderec。常规 CaptureAge 录制不保证能导出上述数据表。没有导出时，屏幕里的实际结算和时点截图可以独立核验。军队价值必须标明时间与定义，不能用排队、军队人口、总分或资源余额代替。

## 校验与隐私

prepare.py 只接受本次打包时校验过的原始 ZIP。manifest.json 还记录各录像的 SHA-256、构建、游戏内毫秒和分队摘要。解压后重新压缩的 ZIP 无法通过原件校验。无需把其他人的用户名、聊天、原始录像、账号或 Steam 登录信息发到公开渠道。
