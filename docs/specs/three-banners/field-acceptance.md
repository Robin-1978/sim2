# 《夜路三旗》河谷光照与实战验收

2026-12-12。依据[阵营沙盘第十五、二十章](faction-sandbox.md)和[河谷战役的三类荣誉](river-valley-campaign.md)复查。首季实操发现的最大问题是两单都交了，玩家仍可能错过最后一秒的通行要求。[两局的时间线和回放对照](playtest.md#云岫茶关的两种救车方案)记录了如何发现和复现这个问题。

![Godot 场景预览中的河渡暮色](art/river-dusk.webp)

[固定机位前后对照](art/river-light-comparison.webp) · [实际指挥窗口](art/tea-pass-delivery.webp) · [两队欠餐时的接济入口](art/tea-pass-relief.webp) · [上一轮失牌账本](art/tea-pass-ledger.webp)

## 2026-12-12 复验受阻粮车、季末资产和世界变化

![北岭河谷暮色，渡口两岸的梅杏和碎石车辙](art/orchard-dusk.webp)

[同机位改前与改后](art/orchard-comparison.webp) · [云岫实际指挥窗口](art/three-freight-options.webp) · [鼠标操作与收据](playtest.md#云岫茶关的弃单返营实操)

### 第 15.2 节和云岫切片

原先点粮车只能逐次试算，选车后镜头会把另一端的烽口压在侧栏下。现在受阻的送粮车在节点可直接比较绕行、返营与满足条件的增援方案。实线标出可绕行的路，虚线指向返营点。车标用三点表示排队，叉号表示受阻，并附文字。进入预览后只保留当前选择。已陷在中断路段的车仍要等路段恢复。

| 核对项 | 执行结果 |
| --- | --- |
| 05:20 西渡受阻，东口未开 | 不提供虚假的改道入口。显示还差两木，可跳到工地。派第二队增援，11:56 交付 |
| 06:37 西渡受阻，东口已开 | 以兵力持续占优 60 秒为条件，增援最快 13:13 卸完。绕行 13:33 卸完，保留营中守备。原地等到 14:31 超期。固定对手与规则对手分别验证，共 [10 份分支](../../../artifacts/three_banners/plum-pass/branches/comparison.json) |
| 临界一秒 | 修正原预览漏算命令生效时间的问题。07:35 下令，14:31 压线实交。07:36 下令，预报 14:32，粮单在 14:31 超期。[两份边界用例](../../../tests/test_three_banners_openings.py) |
| 另一种恢复 | 实窗确认弃单前能看到损失。两粮 08:13 回营，09:30 入仓，实交零单。另一个[失单分支](../../../artifacts/three_banners/plum-pass/fair/recovery.json)中，守备在第 721 秒断餐，原单第 871 秒过期。车上两粮分别在第 1141 秒补餐、第 1357 秒入营 |
| 季末和读档 | 账本首屏汇总本人实交、去重合格营业线、资格或首个缺口、营仓和随队粮木。第 2158 秒保存，过季读档，第 2701 秒交新季邀单。连续局与恢复局到第 2708 秒的 [193 条事件及最终状态一致](../../../artifacts/three_banners/plum-pass/rollover.json) |

[十分钟参考局复跑](../../../artifacts/three_banners/plum-pass/fair/report.json)按[切片门槛](playability-evaluation.md#首轮数量预算与逐局记分表)统计。西渡 20 次三选、6 次四选，东口 19 次三选、7 次四选。两局首次机会都在接管时，最长空档均为 41.67 秒。每局 26 次中有 20 次来自茶集，余下六次分布在运输、补给、驻守、物流和工程。该计数检验选项可执行且后果不同。真人能否识别、愿否复玩仍待第 20.3 节的八人检验。

### 第 11、12 章的能力边界

菜单初始选项为「对手 · 本地规则」。选「对手 · 远程 Agent」才使用模型指挥。再次重放了[远程封路对局](../../../artifacts/three_banners/field-pass/seasonal.json)及修订前的对照存档，未重新请求模型。该探针预置了一次封路和一次故意延迟，不能据此估算普通对局的胜率或超时率。

- **临场应对**。第 631 秒封路，灯会在第 713 秒提交并获准改道，沿 W-F、W-T、T-C 在第 1193 秒交货，早于第 1322 秒的期限。早期对照局中，模型把报价附加字段也放进命令，未能救回该单。当前指挥视图提供可直接使用的命令草案。
- **执行短板**。按两季存档的命令来源核对，模型的 80 条指令有 55 条受理、25 条被拒。拒绝中 14 条因单位版本变化，4 条因没有按期抵达的可行线路。另有 7 条受理命令来自规则。4 份路条提议全部撤回。全场共实交 8 单，包含事先安排和规则执行的影响。模型审计的 117 次接受指模型返回通过处理，不能当作 117 条有效命令。
- **长期变化**。在另一组[工程实操](../../../artifacts/three_banners/field-pass/ridge-growth.json)里，两张受阻单先触发议题，石工社交三木并施工 240 秒，第 1040 秒脊地通车，第 1529 秒首笔实交确认采用。去掉施工后这条路不可用。第二季的[会车台对照](../../../artifacts/three_banners/field-pass/ridge-traffic.json)只改变扩建条件，同一辆石工车的回程从第 2984 秒提前到第 2864 秒。这是由压力、出资和使用共同改变通行能力的例子。可建类型、路段和条件由地图定义，尚无证据表明指挥能自行发明新规则或跨局训练。

以上两次远程对局及四个工程存档均已通过[事件重放](../../../artifacts/three_banners/plum-pass/audit.json)。工程实操单独记录，不能算作三位远程指挥自行解决拥堵的证据。

## 作为玩家检查画面和操作

| 在窗口里做的事 | 发现和改动 | 核对方式 |
| --- | --- | --- |
| 从选图进云岫，找被封的车 | 地形、屋瓦和植被在远景混在一起。调整投影、接触处明暗、河面反光和日落灯色。用轮形标记显示己方货物和受阻原因 | 固定机位检查日景与暮景，再在实局点「粮2 · 争夺」，查看已等时长和替代路线 |
| 切队、跟车、放大、回全图 | 先前第四支队伍被截断，右栏会停留在旧位置。加入职业图标，切队回到指令顶部，增编时为队列让出快捷键说明的空间 | 两个实战开局检查四张队卡完全可见。用 F 跟车、滚轮近看、Home 回全图。复玩加到五队，继续核对交粮和返仓的木料 |
| 一地有两队，分别要补粮 | 「已到」掩盖欠餐，接济时看不清收货人。加上守备编号、预计晚到时长和前线接济入口 | 09:45 预报交粮 13:45，实交与补餐同秒。再用 28:52 存档从指引给守备 1 补粮 |
| 季末从记事追到水车渡 | 两分只满足计分要求，营业线还须满足时限。左栏显示时间窗，账本解释连续通行不足，地点提示能否在季末前挂旗 | 桌面两单实交，原线 34:01 才恢复。固定开局仅改变招募一秒，复现 34:00 达标及 34:01 失牌 |

## 第 20.1 节规则

本轮用 4 个隔离进程跑完三旗测试，[280 项全部通过](../../../artifacts/three_banners/plum-pass/complete.log)，包含[季末一秒边界](../../../artifacts/three_banners/field-pass/last-second.log)。以下按检查对象整理，既有覆盖的详细范围见[实现记录](implementation.md)。同一项可以同时有规则测试、Godot 场景和实操证据。

| 编号 | 本次可核对的结果 | 入口 |
| --- | --- | --- |
| T01、T02 | 生产完工入仓、材料争用和失败替换回滚。河渡整季末 10 粮 5 木，与期初、来源和支出相符 | [生产](../../../tests/test_three_banners_camp.py)、[资源与预留](../../../tests/test_three_banners_rts.py)、A |
| T03、T04 | 护送组、双向桥位、入段后通行、停靠及争夺解除。原车原粮可接后续实单 | [队伍与道路](../../../tests/test_three_banners_rts.py)、[前线实测](../../../artifacts/three_banners/field-pass/hold.json) |
| T05、T06 | 核对营仓、载货、集镇和报酬。截止秒卸完有效，仅在截止秒到达仍需卸货 | [订单边界](../../../tests/test_three_banners_rts.py)、A、两局实操 |
| T07、T08、T09 | 同兵力争夺、解围、升旗分开结算。两队按各自餐点耗粮，欠餐后补粮可恢复 | [断供对照](../../../artifacts/three_banners/field-pass/recovery.json)、A、C |
| T10、T11 | 首过付费、到期、在途路段和许可缺失。保通另查实物托管与赔付 | [协议规则](../../../tests/test_three_banners_rts.py)、[保通](../../../tests/test_three_banners_assurance.py)、C、E |
| T12 | 两起不同阵营的阻塞可追至脊地首车。跨档双车压力触发会车台并实际采用 | B |
| T13、T14 | 本方授权视图、同秒替换和版本检查。超时回包不得再生成计划 | [指挥权限](../../../tests/test_three_banners_commander_contract.py)、[冲突](../../../tests/test_three_banners_rts.py)、D |
| T15、T18 | 退出和恢复后对比同输入连续局，含在途、排队、托管、施工和新季邀单 | E |
| T16 | 两单都已交，最后营业线差一秒时失牌，恰好满窗时获牌。另查同分并列 | [一秒对照](../../../tests/test_three_banners_campaign_entry.py)、[授牌规则](../../../tests/test_three_banners_rts.py) |
| T17 | 云岫从已暂停的接管局恢复并发出并行指令。远程交回和控制代次沿用规则回归与[既有接管记录](implementation.md) | [实战开局](../../../prototypes/three_banners/tools/check_campaign_menu.gd)、[桌面检查](../../../artifacts/three_banners/field-pass/scenarios.log) |

## 第 20.2 节端到端场景

以下秒数从存档开始累计。A、B、C、E 通过 Godot 客户端与本地服务核对，D 用远程模型和可回放的封路场景。每份 JSON 的收据编号只在本存档内有效。

- **A 河渡强守**。第 301、1352 秒交货，马帮获牌。跳过首次接济的分支在 721 秒断粮，竞争者可通行。[对账及分支](../../../artifacts/three_banners/field-pass/guarded.json)
- **B 修替代路**。阻塞 #45、#48 触发议题 #49，首车交货 #117，采用 #119。无施工时同单拒绝且保留两粮。从 1540 秒接回，第二季 #266 交货、#268 采用会车台，对照单车道返程节省 120 秒。[脊地](../../../artifacts/three_banners/field-pass/ridge-growth.json) · [续档](../../../artifacts/three_banners/field-pass/ridge-traffic.json)
- **C 断供后重整**。721 秒断粮，727 秒撤退，1344 秒用餐，1469 秒回到烽台，1478 秒过路付费，1538 秒交第二单。无许可分支无法在限时内送达。[交货和无许可对照](../../../artifacts/three_banners/field-pass/recovery.json)
- **D 三方远程指挥**。从预置的在途和封路状态接手，运行到第 4320 秒。三方两季均有实际来自模型计划的正式命令，允许规则在空闲时补位。灯会用授权报价提交改道，计划 #54、命令 #56，途经 W-F、W-T、T-C，第 1193 秒实交 #120，运单 #121，截止 1322 秒。马帮第一季获牌，第二季灯会与马帮各交两单，灯会最后一次实交早 64 秒而胜。共八单，256 条输入重放得到 821 条事件。四次路权报价未签约，实物扣费另见 C、E。[两季实测](../../../artifacts/three_banners/field-pass/seasonal.json)

  首次检查用旧 JSON 解析方式选择延迟请求，未能正确调度模型。改按请求元数据选择后，实际捕获到一次参数越界的改道，后续再尝试已来不及挽救该单。给改道报价附加精确命令草稿并保留原校验后，本次审计记录 117 次接受、4 次墙钟超时、3 次季末结束、1 次跨季失效。4 次超时中只有石工社第 631 秒的请求是刻意延迟的。它的传输尚未返回时，第 871 秒已有新请求，迟到回包没有形成计划。
- **E 季界存档**。从 2158 秒关季，恢复后第 2701 秒交邀单 5。连续及恢复局到 2712 秒的 193 条事件及最终状态一致。退出检查改为等待音效结束并释放场景，复测日志无遗留资源报错。[回放](../../../artifacts/three_banners/field-pass/roll.json) · [复测日志](../../../artifacts/three_banners/field-pass/roll.log)

## 第 20.3 节发布门槛

[Linux x86_64 桌面试玩包](../../../artifacts/three_banners/plum-pass/release/three-banners-linux-x86_64.tar.gz)已用干净用户目录和包内服务通过四图、指挥恢复、第三季结算及跨届保留测试。[导出验证](../../../artifacts/three_banners/plum-pass/export.log) · [校验值](../../../artifacts/three_banners/plum-pass/release/SHA256SUMS)

真人试玩仍待进行。八名未读策划的玩家中，需要至少六人独立完成一季并解释受阻和终局，至少五人在复玩中实际改变部署。这里的 AI 操作、脚本分支、规则对局和模型探针均不计入人数。隔离显示器使用软件渲染，音频回退为静音设备，尚无实体显卡帧率或听感结论。

复核使用仓库启动器。远程命令需本机已有的供应商配置，保存路径应为新文件。

```sh
python scripts/test_parallel.py --workers 4 tests/test_three_banners*.py
scripts/three-banners check
scripts/three-banners check-menu --openings-only
python -m pytest -q tests/test_three_banners_campaign_entry.py -k last_second
scripts/three-banners check-live --river-season
scripts/three-banners check-live --ridge-growth --trace artifacts/three_banners/verify-ridge.json
scripts/three-banners check-live --ridge-traffic artifacts/three_banners/verify-ridge.sqlite3
scripts/three-banners check-live --recovery
scripts/three-banners check-live --season-boundary
scripts/three-banners check-campaign --db artifacts/three_banners/verify-campaign.sqlite
```

## 2026-12-13 指挥与百工坊复验

[跨季指挥、三季自由局、工坊对照及实窗操作](strategy-and-industry.md)。T13、T14 和场景 D 的新证据包括指挥换手后清空承诺、模型回包后逐条复核、两季不停表改道和延迟回复隔离。后续在原时间线上检查了两条被拒的提案。保留上述早期成绩作为对照。三方自主合作完成共同工程、守土和工功路线的稳定表现以及真人体验仍待验证。

## 2026-12-13 两季通商约、连续委托和工序复验

从玩家视角，在「河谷」看署名、签约和实际履约的区别，在「百工坊」看设施、投料、分段进度和成品去向。[实窗截图和复跑方法](strategy-and-industry.md)使用北岭第 3670 秒的接管副本。以下自由局由三个远程指挥决定行动，每 240 秒规划一次，等模型时停表。不同轮次间调整过策略，样本不能合并估算胜率。命令按平台回执统计，首批含模型采用的建议，续步由模型授权后按规则执行。

| 本机存档 | 季数 | 首批受理 / 续步受理 / 退单 | 重放输入 / 事件 | 季末账本 |
| --- | --- | --- | --- | --- |
| north | 3 | 100 / 23 / 1 | 245 / 1275 | 灯会首季守土，马帮第一、三季经营 |
| partners | 3 | 82 / 21 / 13 | 227 / 1141 | 石工社首季工务，灯会三季经营 |
| frontier | 1 | 32 / 5 / 0 | 71 / 353 | 无人得功 |
| relief | 2 | 49 / 13 / 3 | 155 / 853 | 马帮两季经营 |

**工务和外交**　芦湾 partners 中，石工社修通 T–C，马帮与灯会在第 961、1201 秒分别同意，在第 1306、1501 秒分别产生有效使用。第三季重新邀约并签成两份，只有马帮履约，未得工务功勋。另一份早期芦湾自由局也出现首季工务获功。已有一方施工、两方各自签约用路的证据。三方共同筹料施工仍待验证。

**守土**　从 north 第 241 秒复制两局，停止新增决策，仅在一局暂停主岗粮车。推进到第 840 秒，正常局已连续双岗守满 360 秒，另一局失去主岗，未取得资格。原局灯会守到首季结算。relief 同样在第 840 秒取得资格，第 1681 秒断粮，第 1684 秒主岗受争夺，季末失功。取得资格后仍要维持补给。

**退单复查**　用更新后的检查逻辑复查 partners 同时刻的 95 条首批命令，挡住原先 13 条退单中的 5 条，也拦下原本能受理的 1 条取货命令。此为原时间线复查。relief 新局有 1 次库存不足和 2 次名额不足。尚需处理临界时刻的库存预测和并发争单。
