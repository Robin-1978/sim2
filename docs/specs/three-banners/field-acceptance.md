# 《夜路三旗》河谷光照与实战验收

2026-12-12。依据[阵营沙盘第十五、二十章](faction-sandbox.md)和[河谷战役的三类荣誉](river-valley-campaign.md)复查。首季实操发现的最大问题是两单都交了，玩家仍可能错过最后一秒的通行要求。[两局的时间线和回放对照](playtest.md#云岫茶关的两种救车方案)记录了如何发现和复现这个问题。

![Godot 场景预览中的河渡暮色](art/river-dusk.webp)

[固定机位前后对照](art/river-light-comparison.webp) · [实际指挥窗口](art/tea-pass-delivery.webp) · [两队欠餐时的接济入口](art/tea-pass-relief.webp) · [最终版失牌账本](art/tea-pass-ledger.webp)

## 作为玩家检查画面和操作

| 在窗口里做的事 | 发现和改动 | 核对方式 |
| --- | --- | --- |
| 从选图进云岫，找被封的车 | 地形、屋瓦和植被在远景混在一起。调整投影、接触处明暗、河面反光和日落灯色。用轮形标记显示己方货物和受阻原因 | 固定机位检查日景与暮景，再在实局点「粮2 · 争夺」，查看已等时长和替代路线 |
| 切队、跟车、放大、回全图 | 先前第四支队伍被截断，右栏会停留在旧位置。加入职业图标，切队回到指令顶部，增编时为队列让出快捷键说明的空间 | 两个实战开局检查四张队卡完全可见。用 F 跟车、滚轮近看、Home 回全图。复玩加到五队，继续核对交粮和返仓的木料 |
| 一地有两队，分别要补粮 | 「已到」掩盖欠餐，接济时看不清收货人。加上守备编号、预计晚到时长和前线接济入口 | 09:45 预报交粮 13:45，实交与补餐同秒。再用 28:52 存档从指引给守备 1 补粮 |
| 季末从记事追到水车渡 | 两分只满足计分要求，营业线还须满足时限。左栏显示时间窗，账本解释连续通行不足，地点提示能否在季末前挂旗 | 桌面两单实交，原线 34:01 才恢复。固定开局仅改变招募一秒，复现 34:00 达标及 34:01 失牌 |

## 第 20.1 节规则

最终版在 4 个隔离进程中跑完 19 个三旗测试文件，[277 项全部通过](../../../artifacts/three_banners/field-pass/parallel.log)，包含[季末一秒边界](../../../artifacts/three_banners/field-pass/last-second.log)。以下按检查对象整理，既有覆盖的详细范围见[实现记录](implementation.md)。同一项可以同时有规则测试、Godot 场景和实操证据。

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

[Linux x86_64 桌面试玩包](../../../artifacts/three_banners/field-pass/release/three-banners-linux-x86_64.tar.gz)已用干净用户目录和包内服务通过四图、指挥恢复、第三季结算及跨届保留测试。[导出验证](../../../artifacts/three_banners/field-pass/distribution.log) · [校验值](../../../artifacts/three_banners/field-pass/release/SHA256SUMS)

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
