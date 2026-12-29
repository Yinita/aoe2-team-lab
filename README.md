# 帝国时代 II · 职业团战榜

[历史排名](https://yinita.github.io/aoe2-team-lab/) · [火车与旋律](https://yinita.github.io/aoe2-team-lab/duel.html) · [CNZS_KK 与 TheZero](https://yinita.github.io/aoe2-team-lab/kk.html)

页面完全静态，直接打开 index.html 也可使用。数据快照截至 2026 年 12 月 29 日。

职业榜使用已核实出场阵容的 2v2、3v3 和 4v4 对局。默认回看 730 天，半衰期 180 天，正赛和资格赛分别乘以 1 和 0.75。表演赛可选，系数 0.45。每次改变日期或范围时，浏览器都会根据该窗口内的比赛重新拟合模型。详细方法和数据限制见页面底部。选手详情提供对局号或逐图战报链接。

该榜单仅代表收录的赛事样本。部分比赛缺少完整轮换阵容或逐图赛果，未计入个人排名。两份 4v4 对比使用独立数据范围，不能直接与职业赛事分数互换。

数据来源包括 [AoE II Companion](https://www.aoe2companion.com/more/api)、[AoE2 Insights](https://www.aoe2insights.com/)、[Liquipedia](https://liquipedia.net/ageofempires/The_League)、[OpenBracket](https://www.openbrackets.org/games/aoe2/tournaments/the-league-2026) 和 [AoE2 Weekly Recap](https://buttondown.com/aoe2newsletter/archive/aoe2-weekly-recap-august-30-2026/)。本项目为独立的社区数据分析。

## 局内复盘

[Yo、Vivi 对 Hera、Liereyy 的竞技场表演赛](https://yinita.github.io/aoe2-team-lab/?scope=all#match-482577275) · [KK 与 TheZero 同队的竞技场 4v4](https://yinita.github.io/aoe2-team-lab/kk.html#match-482142010)

对照比赛编号、所有参赛者账号与双方分队，提取 AoE2 Insights 的升代时刻、有效操作、市场买卖和前 20 游戏分钟的生产指令。排队可能重发或取消，不能替代实际出兵、击杀和资源采集。缺记录留空。没有上传原始录像、聊天或手填结算表。

本期职业榜默认 488 局中 3 局有匹配记录，加入表演赛后为 18 / 606。KK 专页五种口径去重后有 23 局，其中 1 局含 KK。火车与旋律在八人 1800+ 的 90 场中有 11 场通过微软公开录像交叉校验，含两人直接交手的 [游牧 4v4](https://yinita.github.io/aoe2-team-lab/duel.html#match-493892817)。可用性随所选范围变化。

局内复盘下的两项独立验证使用全期本地 4v4 样本。按比赛池、按月只用此前已结束的战绩训练。先比较同队选手间的升城时间与操作频率，再比较后续对局中加入历史指标前后的胜率预测误差。整体未见稳定改善。未将这些指标直接换算为实力分，未用本场或未来数据预测本场。


## 局内数据与模型验证

[交互验证报告](https://yinita.github.io/aoe2-team-lab/evidence.html)提供高分团排复盘、SAGE 样例时间线和职业比赛的按时间回测。选手对比支持日期、半衰期、赛制和赛事筛选。个人分差区间保留了两人和完整阵容参数的协方差。

已核对的 11 场普通录像可读出指令、升代与瞬时库存，不能用排队量代替军队价值。公开的 [SAGE](https://huggingface.co/datasets/Siewart/sage) 样例来自 2021 年 King of the Desert IV 的 9 场单挑，全部是 Yo 获胜。只用于展示事件归因、资源与快照校验。当前没有已核验的 Yo 或旋律团战引擎数据。未将任何单挑、结算或指令指标加入职业团战评分。

职业榜默认 488 场比赛合并成 122 组，按开赛日冻结训练数据。Brier 误差由固定 50% 的 0.2500 降至 0.2225。区间和局限见验证报告。复算默认结果可打开 [评分代码](rating.js) 并使用 [对局清单](games.js)，验证结果与敏感性分析保存在 [验证数据](evidence-data.js)。

## 游牧 4v4 与 Windows 复核

[查看游牧 #493892817](https://yinita.github.io/aoe2-team-lab/evidence.html?match=493892817#stock) · [离线解析与交接工具](replay-kit/README.md)

已核验 11 场、2,101 个游戏时点和 16,808 个个人库存读数。每局可选两名选手，拖动时间轴并导出完整 CSV。游牧局在 19:58.677 时，Yo 和旋律四资源余额分别为 1,090 和 322。余额受消费、交易和进贡影响，不能从余额还原累计采集。

用一场另有引擎快照的单挑核对记录格式。在相差不超过 100 毫秒的 30 个读数中，29 个与当时库存相差不到 1，和累计采集符合这一条件的有 0 个。不同版本与场次还需独立核验。

以 277 场全员 1800+ 的 4v4 为历史池，逐月冻结赛前评分。在有合格观测的 10 场中，75 次同队可比观测有 38 次由评分更高者持有更多库存。此项只检验库存与评级的关系。击杀、战损、累计采集和军队价值仍缺同场证据，未计入评级。原始录像、回传表和截图保留在本机。
