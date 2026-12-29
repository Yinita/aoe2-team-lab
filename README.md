# 帝国时代 II · 职业团战榜

[Windows 回放采集工具](replay-kit/windows/README.md) · [Windows 实测复验](https://yinita.github.io/aoe2-team-lab/evidence.html#windows)。私有录像和赛前配对文件只在本机分发。

[历史排名](https://yinita.github.io/aoe2-team-lab/) · [火车与旋律](https://yinita.github.io/aoe2-team-lab/duel.html) · [CNZS_KK 与 TheZero](https://yinita.github.io/aoe2-team-lab/kk.html)

页面完全静态，直接打开 index.html 也可使用。数据快照截至 2026 年 12 月 29 日。

职业榜使用已核实出场阵容的 2v2、3v3 和 4v4 对局。默认回看 730 天，半衰期 180 天，正赛和资格赛分别乘以 1 和 0.75。表演赛可选，系数 0.45。每次改变日期或范围时，浏览器都会根据该窗口内的比赛重新拟合模型。详细方法和数据限制见页面底部。选手详情提供对局号或逐图战报链接。

该榜单仅代表收录的赛事样本。部分比赛缺少完整轮换阵容或逐图赛果，未计入个人排名。两份 4v4 对比使用独立数据范围，不能直接与职业赛事分数互换。

数据来源包括 [AoE II Companion](https://www.aoe2companion.com/more/api)、[AoE2 Insights](https://www.aoe2insights.com/)、[Liquipedia](https://liquipedia.net/ageofempires/The_League)、[OpenBracket](https://www.openbrackets.org/games/aoe2/tournaments/the-league-2026) 和 [AoE2 Weekly Recap](https://buttondown.com/aoe2newsletter/archive/aoe2-weekly-recap-august-30-2026/)。本项目为独立的社区数据分析。

## 局内复盘

[Yo、Vivi 对 Hera、Liereyy 的竞技场表演赛](https://yinita.github.io/aoe2-team-lab/?scope=all#match-482577275) · [KK 与 TheZero 同队的竞技场 4v4](https://yinita.github.io/aoe2-team-lab/kk.html#match-482142010)

对照比赛编号、所有参赛者账号与双方分队，提取 AoE2 Insights 的升代时刻、有效操作、市场买卖和前 20 游戏分钟的生产指令。排队可能重发或取消，不能替代实际出兵、击杀和资源采集。缺记录留空。没有上传原始录像、聊天或手填结算表。

[全量团战录像库](https://yinita.github.io/aoe2-team-lab/archive.html) 逐局展示 277 场八人赛前分均达到 1800 的团排，以及职业榜的 488 条正赛和资格赛记录（含一段中断录像）、118 场表演赛。40 场周报记录缺比赛编号，单列、不猜测。其他场次按同场八人或双方完整阵容验证，去重后每局最多计一次。已获得完整录像即停止补查。未能取得时检查全部已知参赛者视角。每种筛选都可导出 CSV。

843 条有编号的记录中有一条被续局替代，合计 842 场独立比赛。360 场有完整录像，5 场有恢复录像，19 场只有指令，3 场录像缺终局，455 场所有已知视角均未找到。共 542,712 条选手库存读数。8 场包含通过核验的局内存档，共 9 个时间点、60 条选手战损与累计采集，59 条可核验军队重造价值。缺项是 #487751525 的一名选手，生命值与状态、单位原型价格无法完全核对。

[Grand Bara 三段录像](https://yinita.github.io/aoe2-team-lab/archive.html?match=506452682#archive-saves) 由 #506445572、#506449792、#506452682 接续。三段的游戏标识、地图、账号、席位和文明一致，13:14.440 和 18:19.030 为两个恢复点。两次被回滚的库存均已排除。两个时点的累计值不能相加。

在 Yo 或旋律参与的 90 场高分团排中，67 场取得具有终局时钟的完整录像，3 场只取得不完整录像，余下 20 场无可用的微软原件。两人直接交手的 [游牧 4v4](https://yinita.github.io/aoe2-team-lab/archive.html?match=493892817#detail) 已核查八个参赛者视角。两份可用视角的 214 个时点和 1,712 条资源库存读数完全一致。两份都没有完整的中途存档。

局内复盘下的两项独立验证使用全期本地 4v4 样本。按比赛池、按月只用此前已结束的战绩训练。先比较同队选手间的升城时间与操作频率，再比较后续对局中加入历史指标前后的胜率预测误差。整体未见稳定改善。未将这些指标直接换算为实力分，未用本场或未来数据预测本场。


## 局内数据与模型验证

[交互验证报告](https://yinita.github.io/aoe2-team-lab/evidence.html)提供高分团排复盘、SAGE 样例时间线和职业比赛的按时间回测。选手对比支持日期、半衰期、赛制和赛事筛选。个人分差区间保留了两人和完整阵容参数的协方差。

普通录像可读出指令、升代与瞬时库存，不能用排队量代替军队价值。公开的 [SAGE](https://huggingface.co/datasets/Siewart/sage) 样例来自 2021 年 King of the Desert IV 的 9 场单挑，全部是 Yo 获胜。只用于展示事件归因、资源与快照校验。存档的单时点数据与连续的引擎导出分开统计。未将任何单挑、结算或指令指标加入职业团战评分。

职业榜默认 487 场比赛合并成 122 组，按开赛日冻结训练数据。Brier 误差由固定 50% 的 0.2500 降至 0.2231。区间和局限见验证报告。复算默认结果可打开 [评分代码](rating.js) 并使用 [对局清单](games.js)，验证结果与敏感性分析保存在 [验证数据](evidence-data.js)。

[黑森林续局](https://yinita.github.io/aoe2-team-lab/archive.html?match=386647206#archive-saves) 与 #386640613 共用同一对局标识，阵容、文明、分队和地图一致。恢复时钟为 33:16.238，早于中断录像末尾 6.132 秒。仅续局记录计入胜负，四名对手依次投降。榜单按完成时间入账，原段不计分。因此 606 条职业赛程记录对应 605 场独立比赛，默认正赛与资格赛合计 487 场。

## 存档、库存与单局证据

[Yo 的非洲林中空地 4v4](https://yinita.github.io/aoe2-team-lab/archive.html?match=512216798#archive-saves) 是第一场从 DE 录像内嵌存档恢复的战斗与经济数据。游戏时钟 45:48.043，距终局 4.780 秒。Yo 击杀 91、被敌军击杀 63、累计采集 62,667.59，军事单位重造成本 6,180。该时点八人收支与战损分别核对，八人的军队价值均通过人口与原型价格核验。按对手交叉核对，Yo 对瓦兰吉人 88 杀 / 63 损，对高丽 3 杀 / 0 损。

[旋律的联赛阿拉伯 3v3](https://yinita.github.io/aoe2-team-lab/archive.html?match=503849810#archive-saves) 从 12:03.306 恢复，旋律使用印加，击杀 2、被敌军击杀 4、累计采集 3,975.94，十名弓箭手的重造成本 700。原段 #503844757 与续局标识相同，原段另有 12:10.470 的存档，已超出实际恢复时点，不计入正式数据。不同比赛、时间和角色的快照并不适合直接排名。

[按存档筛选并导出全部实测](https://yinita.github.io/aoe2-team-lab/archive.html?state=saved#browse)。军队重造成本核验中，先检查总人口和存活单位，再核对分类人口。包括展开及打包的巨型投石机，两种形态均核验训练建筑和重造成本。若死亡中的单位仍计入分类人口，仅在对应实体有死亡原型且逐类一致时剔除，保留原始分类读数及剔除数。live 表示人口直接核对通过，live_with_dying 表示另行核对了死亡实体。单挑对照只验证了计数滞后现象，不能视为团战全体单位价格的外部真值。

[另一场游牧](https://yinita.github.io/aoe2-team-lab/archive.html?match=487751525#archive-saves) 也有局中存档，时钟为 45:25.081，距终局 12.913 秒。该局参赛者不含 Yo 或旋律。两局赛事的续局文件还提供了[黑森林](https://yinita.github.io/aoe2-team-lab/archive.html?match=386647206#archive-saves)与[卫城](https://yinita.github.io/aoe2-team-lab/archive.html?match=494788250#archive-saves)的恢复时点。

[离线解析器及可复现步骤](replay-kit/README.md) 支持批量扫描本地文件。SYNC 记录显示四资源库存合计。用同一场 DE 录像和 SAGE 引擎快照交叉检查，在相差不超过 100 毫秒的 30 个读数中，29 个与当时库存相差不到 1，0 个与累计采集相差不到 1。单挑对照只用于确认字段含义。

[分池验证](https://yinita.github.io/aoe2-team-lab/archive.html#archive-validation) 采用有终局时钟的完整录像，与全期复盘的统计范围不同。库存只比较 19:40 到 20:00 的最后一个实测时刻。原始录像与包含账号的明细保留在本机。GitHub 上首批交接工具对应 11 场，另有本机保存的 67 场独立准备包，供兼容版本回放。
