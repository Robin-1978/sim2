# 《夜路三旗》实现与验收记录

正式范围是 21 章、附录 A 的五项技术契约和附录 B 的三项平衡校准。桌面可选北岭河谷、芦湾水乡、赤峡驿道。每张图均支持三种模式。河谷战役中三季为一届，玩家可以靠守地、营造或经营争冠。已有存档沿用建档规则。 [河谷战役设计与复测](river-valley-campaign.md) · [正式 GDD](faction-sandbox.md) · [原稿图源](reference-images/README.md)

```sh
scripts/three-banners play
scripts/three-banners play --headless
scripts/three-banners check-menu
scripts/three-banners check-live --assurance
scripts/three-banners check-live --regional-map three_banners_red_pass
scripts/three-banners check
scripts/three-banners check-live --movement
scripts/three-banners check-live --agent-takeover
scripts/three-banners check-live --recovery
scripts/three-banners check-live --full-season --rivals
scripts/three-banners check-live --river-season
scripts/three-banners check-live --frontline
scripts/three-banners check-live --forward-depot
scripts/three-banners check-live --relayed-freight
scripts/three-banners check-live --movement
scripts/three-banners check-live --season-boundary
scripts/three-banners check-live --road-obstruction
scripts/three-banners check-live --licensed-freight
scripts/three-banners simulate --db /tmp/night-roads-rules.sqlite3
scripts/three-banners balance --samples 500 --compare-lanes --compare-assets --output artifacts/three_banners/balance.json
python -m pytest -q tests/test_three_banners_rts.py
```

`check` 与 `check-live` 默认无窗口。指定 `check-live --capture PATH` 时，截图由 Xvfb 的独立显示器渲染。以 `play --headless` 启动的客户端已在没有可用 X 或 Wayland 显示会话的环境中连接到本地 Platform 并取得授权视图。 [启动记录](../../../artifacts/three_banners/selection-responsiveness/headless-launch.log)

## 河谷战役桌面验收

三张图分别从独立窗口的新档进入河谷战役，接管马帮，用地点面板的到场预览下令驻守，然后退出续档。北岭在第三季封账后从守土行打开真实凭证，再进入第四季，地图、队伍和历史账仍可查询。 [实窗日志](../../../artifacts/three_banners/valley-final/rendered-menu.log) · [局中界面](../../../artifacts/three_banners/valley-final/valley-hud.png)

从两岗同守第 359 秒、接济消费前、外方终端用途前、第一及第三季封账前分别冷读，再推进一秒，与原时间线逐字段一致。两种旧制整季档和三份旧地图档也已回放核对。 [冷读与换届](../../../artifacts/three_banners/valley-final/resume.json) · [旧档复验](../../../artifacts/three_banners/valley-final/legacy-replay.json)

Linux x86_64 桌面包在独立用户目录用包内服务验证三种模式。解压运行 `./three-banners` 后即可选图。图上从工程页打开烽台工地，石工社实际提交养护，灯会实际提交巡检。第三季账本可追溯外方交粮、接济用餐、建成前哨和完成工程。真人盲测按八人门槛另记。 [桌面包](../../../artifacts/three_banners/valley-final/release/three-banners-linux-x86_64.tar.gz) · [包体验证](../../../artifacts/three_banners/valley-final/release-final.log) · [养护实窗](../../../artifacts/three_banners/valley-final/maintenance-site.png) · [巡检日志](../../../artifacts/three_banners/valley-final/inspection-site-final.log)

## 无人世界的实测

三方都交给规则指挥、玩家全程旁观。三张图各用两种计分，从零连续经营六季。对每条时间线核对命令来源、工料、实际卸粮入口并重新运行输入，还原每季的完工、交付和授牌。普通玩局不要求每张地图都修到最后一项工程，存档保留已发生的变化。[六条无人时间线](../../../artifacts/three_banners/remediation/unattended.json)

种子 72 的无人长局提供另一个结局。新商路实际启用后，两张不同订单又在 R–C 排队；会车台建成并有车交会卸粮。第六季四单集中走 R–C，第七季集镇拿出一木，请三家分流。石工社第 13501 秒经 F–C 实交第 32 单，同时取得正常订单报酬和一份存放在集镇的悬赏木。至第七季结束，共复跑 314 批输入、2594 条事件。[七季实录](../../../artifacts/three_banners/remediation/late-market.json)

同一受控河渡局保持相同的签约记录：玩家暂时让车，灯会第 2102 秒实交，马帮取得保通成绩；只撤去让车命令，马帮第 2085 秒自己实交，灯会逾期。两条结局都能从同一时点重放。[同局操作对照](../../../artifacts/three_banners/remediation/lifecycle/assurance.json)

真实远程 Director 根据已达到条件的事件立题。God 曾因现场条件暂缓，之后又批准同一议题；Story 的报告正文可逐项追到公开记录。规则补位在桌面注明来源。打开三季旧档，季末和战役结果按保存的事实显示，第二次打开保持相同的记录。普通桌面新局默认使用离线规则。显式选择远程服务才会调用模型。[角色运行](../../../artifacts/three_banners/remediation/remote-roles.json) · [旧档复核](../../../artifacts/three_banners/remediation/remote-legacy.json)

三个地区从实际窗口交出第一单，北岭、芦湾、赤峡分别用了 301、481、511 世界秒。三套车装对应不同的篷、吊架和灯架；货厢、渡口号形和施工马架依据世界视图更新。当前共 67 个 GLB 和 8 个音效。[实机对照](art/freight-daymarks.webp) · [三图截图与实交记录](../../../artifacts/three_banners/remediation/maps/)

在保通计分下，芦湾原本有 18 个马帮未获牌的开局。将马帮四木中的一木从营库预存到西浅渡后，规则指挥可当场出保，玩家也能使用这份仓货。首单直达仍为 481 秒，两套计分的三方均有胜局。新配置的 18 个保通开局里，马帮 4 胜、石工 5 胜、灯会 8 胜、1 局空牌。三图两套计分共 108 个首季，54 对相同开局中有 10 对改变了授牌结果。[芦湾对照与旧档](../../../artifacts/three_banners/remediation/reed-balance/summary.json) · [三图配对结果](../../../artifacts/three_banners/remediation/balance.json)

桌面发行物为 Linux x86_64 本地包。解压并运行 `./three-banners` 后可选图、开局及续档。开发机用项目的虚拟环境安装 PyInstaller 6 后运行 `scripts/three-banners package`。打包流程在独立用户目录从导出的游戏加载三图，并通过包内服务接回存档，再产出压缩包。首轮 8 名新玩家的复玩意愿和盲认数据仍待采集。[试玩记录方式](playtest.md)

## 三张地图的三季对照（d1cd59d 基线）

每图采用该包的固定种子，选择「自运与保通」，三方规则指挥从第 0 秒连续经营到第 6480 秒。三份存档均从输入重新生成了相同的事实与终态。表中记录每季实际授予的经营牌。[逐季订单、计分与复跑结果](../../../artifacts/three_banners/campaign-maps/three-seasons.json)

| 战场 | 第一季 | 第二季 | 第三季 | 战役与履约 |
| --- | --- | --- | --- | --- |
| 北岭河谷 | 马帮 | 石工社 | 灯会 | 三方各一牌，两张保通约履约。复跑 158 批输入、1072 条事实 |
| 芦湾水乡 | 石工社 | 石工社 | 灯会 | 石工社第二季达成两牌两入口。一张约退押、一份提议撤回。复跑 142 批输入、1152 条事实 |
| 赤峡驿道 | 马帮 | 未授牌 | 灯会 | 三季结束时无人达成两牌两入口，履约 0 张。复跑 130 批输入、1127 条事实 |

三张图各有一条固定轨迹；胜率、陌生玩家读图与自愿复玩的观察另记。可用下列命令从新路径重跑，例如芦湾。

```sh
scripts/three-banners simulate --world three_banners_reed_delta --scoring assurance --db /tmp/reed-campaign.sqlite
python -m sim2.api.cli rts --db /tmp/reed-campaign.sqlite --verify-replay
```

### 改动有没有影响胜负

每张图用六种策略分配和三种开局优先位组成 18 个开局。同一开局分别用两套计分完整跑首季，共 54 对、108 局。下表每格按马帮、石工社、灯会的顺序记获牌局数。新规中，三家在每张地图都至少拿过一次牌。

| 战场 | 仅计自运 | 自运与保通 | 履约外单 | 改变当季授牌结果的配对 |
| --- | --- | --- | --- | --- |
| 北岭河谷 | 7 / 2 / 9 | 8 / 2 / 8 | 4 | 1 / 18 |
| 芦湾水乡 | 1 / 7 / 10 | 1 / 6 / 11 | 3 | 1 / 18 |
| 赤峡驿道 | 7 / 2 / 9 | 6 / 2 / 9，另 1 局未授牌 | 4 | 2 / 18 |

赤峡最初把石营到料场定为 150 秒，石工在同批两组都为 0 胜。将这一段调至 105 秒后，种子 74 的石工从峡门和西烽口分别交粮，种子 81 则靠两次峡门实交获牌。保通机会出现与否取决于地图、外方接单和资金位置。54 对中有 4 对改变授牌结果，真人是否愿意为此重新部署需另测。可运行 `scripts/three-banners balance --world three_banners_red_pass --scoring assurance --samples 18` 复验。[北岭逐局](../../../artifacts/three_banners/campaign-maps/three_banners-assurance.json) · [芦湾逐局](../../../artifacts/three_banners/campaign-maps/three_banners_reed_delta-assurance.json) · [赤峡逐局](../../../artifacts/three_banners/campaign-maps/three_banners_red_pass-assurance.json)

## 桌面保通与存档

同一份第 1790 秒存档分出两次结果。双方都签署保通约，马帮选择让车时灯会在第 2102 秒实交；只拿掉停靠令，马帮在第 2085 秒亲自交单，灯会逾期。两局以 16 批 / 94 条和 15 批 / 97 条输入与事实重放一致。[互斥结局与收据](../../../artifacts/three_banners/assurance-desktop/race.json)

另一场桌面受控河渡局中，玩家在同一页面让自家粮车停靠、向灯会提议并切换阵营签约。外车第 1142 秒实卸，履约回执关联原单和退回的一木。季末能查看保通方的自运一单、保通一单与合格线路，14 批输入和 88 条事实重放一致。另一次缩时开局交由真实远程灯会指挥，模型同时有权签署或拒绝。它在第 24 秒签署，第 35 秒原车实交，75 条事实复跑一致。[桌面验收](../../../artifacts/three_banners/assurance-desktop/rendered.json) · [远程指挥回执](../../../artifacts/three_banners/assurance-remote/20261210-170033/report.json)

选图页按地图和计分规则列出存档。「开始新战役」另建文件，「继续存档」恢复原阵营和赛季。三张地图均从菜单进入、离开并恢复过。旧版北岭存档按原规则恢复，覆盖从第 0 秒开始的 219 条事实及直至第五季的 1514 条事实。[选图实景](art/campaign-maps.jpg) · [菜单验证](../../../prototypes/three_banners/tools/check_campaign_menu.gd)

## 逐章对照

| GDD | 当前交付和依据 | 需要的验证或补充 |
| --- | --- | --- |
| [1 产品定位](faction-sandbox.md#ch01) | Godot 实时地图连通三方的工队、粮车、守备、仓储、通行与季授权 | 记录陌生玩家怎样理解经营目标 |
| [2 核心玩法](faction-sandbox.md#ch02) | 地图调度、接单、指定入镇口、常设返仓、补兵、合资、续季已接入；受控脚本完成两次授牌和两个入口，第三季有新交付 | 真人从开场到季末操作，核对遇阻后能否找得到回路 |
| [3 阵营设定](faction-sandbox.md#ch03) | 三个营地、原创阵营旗、木粮部署与三种指挥偏好由世界包提供。石工社和灯会会用各自真实库存合资 | 六组策略权重的排序与审计，石工社开局空间 |
| [4 地图](faction-sandbox.md#ch04) | 三图各 8 地点，北岭、芦湾各 12 边，赤峡 11 边，对应权威 ID 和行车曲线。各地区的闸桥、粮埠或驿站在同一地图随工程与控制变化。工程改变通车与容量 | 真实玩家读图与其他目标设备性能 |
| [5 经济](faction-sandbox.md#ch05) | 营地产粮和木料、林场储量、实体装卸、训练预留、前哨、工地材料和奖木已结算 | 继续核对林场并发、仓储守恒和供给曲线 |
| [6 单位](faction-sandbox.md#ch06) | 三类队伍轨迹、护送、交接、在途改令及停复工已接入。正常速度实测采粮、出发、行军和暂停续行。有割粮、伐木、施工和守备动作，双足沿坡面落地，粮车轮轴随行程转动 | 护送、前哨与多工队联合任务的真人操作 |
| [7 运输](faction-sandbox.md#ch07) | 队列、单双线、合法入段、完整通行、调运和中转已接入。实际中断可暂停在途编组，复通继续原行程。Godot 和真实远程指挥分别经烽台救回了另一车的实载订单 | 正常往返的人工干预次数和队列读图 |
| [8 军事](faction-sandbox.md#ch08) | 军粮先扣随身货物，守备面板显示预计缺粮及补给路线。图形场景 C 验证断粮、撤退、晚到实物和重新驻守 | 塔加成的空岗对照和真人场景 C |
| [9 交易](faction-sandbox.md#ch09) | 双方确认同一版本、现场押木、首次通过付费、到期后继续在途；同地交换及合资用真实托管 | 显式违约、续约与第三方争夺的成局对照 |
| [10 订单和胜负](faction-sandbox.md#ch10) | 实交后一次付费。测试覆盖卸货截止秒、货批证明的入镇记录、季末营业线和跨季邀单。两车经河渡仓接力实交并获牌，受控局达成两牌两口 | 末段路权掉线及人机条件下的完整战役 |
| [11 世界成长](faction-sandbox.md#ch11) | 规则、混合和三方远程续局均验证两轮成长。三方远程续局在第二季采用脊地、第五季合资开通会车台并交会实交。同一状态保持共享车道时灯会晚两分钟返程 | 真人能否主动调度用上两项工程，以及完整冷开局中的触发频率 |
| [12 Agent](faction-sandbox.md#ch12) | 受控开局的真实远程三方存档经过受阻、改道实交、规划超时和第二季授牌，再由正式服务接续打完第三季。双边远程路条已实际签订、收费、交粮。Director、God、Story 有独立的远程实测 | 自由开局多季复验，统计在途改令和协议的接受率 |
| [13 Platform](faction-sandbox.md#ch13) | 秒级单写者通过 WorldStore 提交物料、托管和事件。已取授权视图在后续生产和季结后保留读时库存和账本。版本、控制代次、去重重送、定向回滚和授权回查通过验证 | 跨阵营边界的完整历史审计 |
| [14 时钟](faction-sandbox.md#ch14) | 一季 2160 世界秒，桌面每实时秒推进 1.2 秒。显示时钟在重复与晚到的整秒视图之间连续推进。暂停、卸货末刻、半开许可和世界秒级续档已测试 | 多个合同与军粮竞争同一边界的覆盖 |
| [15 界面](faction-sandbox.md#ch15) | 正常入口可以选阵营、框队、画路线、下命令，显示实装货物和会车台。桌面端通过接单、持续运输、授牌和进入第二季，季结账本可说明同单量时谁先完成 | 真人界面实操、事件回溯、色弱检查和首局教学可理解性 |
| [16 战报](faction-sandbox.md#ch16) | 有公开和参与方结果；桌面能点开回执、定位地图，按赛季、地点和对象查较早历史 | 真人能否依战报弄清对手策略和局势变化 |
| [17 存档](faction-sandbox.md#ch17) | 桌面季末退出并接回原阵营。在途货、队列、施工、口粮和合同托管可同时恢复，次季状态与连续运行局逐项一致。多季回放、分支和格式 1 的迁移已有复验 | 实际升级发布时按当时的结算版本继续复验 |
| [18 平衡](faction-sandbox.md#ch18) | 基线分别跑过 500 局标准车道、500 局双向独立车道。三个策略和三个出生点均出过胜局。另有 20 个同种子起始资产对照，守渡、修路、买路各有胜局和省去关键指令的复跑 | 石工社前期运力及连续跨季成长的更多真人和自由对局样本 |
| [19 制作阶段](faction-sandbox.md#ch19) | 桌面及规则对手完成首季，规则与三方远程指挥分别完成战役，三方从同一开局存档继续执行并采用两轮结构工程 | 真人能否在开局独立看懂争点、并行指挥并改变部署，失利后是否会复玩 |
| [20 验收](faction-sandbox.md#ch20) | [规则及集成测试](../../../tests/test_three_banners_rts.py) 和 [Godot 实际交付检查](../../../prototypes/three_banners/tools/check_game.gd) | 对照 T01–T18、A–E 与 12 项发布检查逐个补证 |
| [21 成局](faction-sandbox.md#ch21) | 世界、经济、战略、智能在同一实例产生可核对的事实，桌面默认场景读取真实对局 | 人类操作判断和愿意复玩的证据 |
| [附录 A 五项契约](faction-sandbox.md#appendix-a) | 权威状态、版本指令、证据、秒级结算、跨格式恢复和历史回放有正式入口与验证 | 补齐全量授权回归及发布版本迁移场景 |
| [附录 B 三项校准](faction-sandbox.md#appendix-b) | 两种车道配置完成 1000 局对照，补给仍到位时马帮持续封河渡，灯会经石工社建设的公共新路送粮成功；会车台合资及实交亦已验证 | 长期公共工程对垄断的影响，以及人工调度次数的真人对照 |

## 已复验的行为

- **Godot 竞争整季**。桌面以加速测试时钟连接本机 Platform，接管马帮，石工社及灯会由规则指挥。预览并确认河渡粮单，车厢从两粮切换为一件报酬木。持续运输获首季授牌，进入第二季时保留队伍和货物，重开 SQLite 可核对实交和授牌。 [对局画面](../../../artifacts/three_banners/godot-rivals.png)
- **无人战役及继续经营**。修复收货守备撤退和其他工队先完成项目后，等待中的工队现在能脱离旧工作。未额外注入指令的规则对局三季实交 5、5、4 单，马帮、石工社、马帮依次获牌，马帮达成两牌与两个入镇口。第四季继续完成 4 单。
- **两轮道路成长**。同一命令流先封河渡，让两辆实载车到同一口岸受阻，自动发议题。勘察、施工、首次走新线完成订单。第二季两张实际订单在脊地共享车道排队，两方各托管一木，完工后相向两车交会，后一辆完成粮单，并以真实出段回执确认会车台采用。
- **战役可继续**。受控场景第一季走河渡获牌，第二季走当时已真实修复的烽台获牌，满足两个入口。进入第三季又完成实际交付。
- **跨边界恢复**。一辆载粮车已按许可入段，烽台正在施工，守备的下一餐已约定，路条费用和保证金在托管。复制存档后推进两个分支 440 世界秒，状态和事件一致。
- **真实模型探针**。通过交互 Bash 启动 `remote`。三方首轮各有生效命令，一些草案因对象和动作不合法被拒绝。另一个受控对局提供真实的双车受阻证据，Director 在 629 秒立题，Story 在 631 秒登记战报，God 在 651 秒批准，1194 秒实际完工，1675 秒由实交确认采用。这些探针分别验证了策略提交和结构因果。
- **无人远程一季**。三个真实指挥从 0 秒运行到 2160 秒。马帮、灯会和石工社分别实交 1、2、2 单，灯会较早完成末笔交付获牌，Story 留下 8 份有回执的战报。30 条模型指令生效，72 条被拒绝。随后将对象版本和改令前置改由 Bridge 从授权快照提取，新开局有 6 条生效、2 条接单竞争失效及 1 条驻守目标无效。整季改善程度仍需复测。
- **平衡基线**。单线组 500 局中马帮、灯会和石工社分别获牌 266、206、28 局，贸易、工程、合作作为分配策略分别获牌 264、108、128 局。双向独立组分别为 280、192、28 局。用同一到货序列改按三单先达判断，分别有 310 局改变结局。两组均未观察到自由对局采用脊地新路，受控工程验证与此项分开记录。本记录采用首次规则基线，后续进行了策略和道路估算调整。 [逐局基线数据](../../../artifacts/three_banners/balance-baseline.json)
- **平衡复跑**。按同一批配置再跑 500 局，马帮获牌 258、灯会 209、石工社 30，另有 3 局无人获牌。贸易、工程、合作策略分别获牌 225、103、169 局，各出生点在三种策略下都出现胜局。脊地 17 局完工、3 局实际采用。 [逐局复跑数据](../../../artifacts/three_banners/balance-current.json)
- **运输恢复复测**。修复等待失效后，同一批 500 局中实际路费交割从 7 笔升至 43 笔。石工社仍为 30 局获牌，脊地实际采用仍为 3 局。三个采用脊地的种子各继续自由运行到第三季，均未形成会车台。 [逐局恢复数据](../../../artifacts/three_banners/balance-recovery.json)

## 2026-12-10 往返调运和对照复验

- 线路预览给出实交截止、估计往返、通行费用和报酬位置。指定回程会在实交后保留在权威任务里，常设运输逐趟复用。定向测试覆盖单向路条只能用于去程、从集镇受阻时保留木料、同一通行费只结算一次，以及错误回程被拒绝时订单仍可认领。 [桌面路径](../../../prototypes/three_banners/tools/check_game.gd) · [规则回归](../../../tests/test_three_banners_rts.py)
- 默认开局中灯会出实际在场的一木、石工社运来并投入一木，烽台于第 553 秒通车。灯会在己方无优势、关口对各方开放且守备僵持时撤离，留出交付机会。默认三季依次由马帮、石工社和灯会获牌。种子 43 的灯会实际取得两牌和两个入口，同一世界进入第四季继续交货。
- 原 500 局恢复版的前 72 局与新版按同种子比较，马帮由 36 局降为 27 局，灯会由 31 局升为 37 局，石工社由 4 局升为 8 局，无授牌由 1 局降为 0 局。脊地实际采用由 1 局升为 4 局。种子 55 和 73 各做一组只关闭脊地申请的对照，石工社仍获牌，第二单改走烽台。此次有改变真实入口的证据。采用过脊地的多组种子继续到第四季仍未自然触发会车台。 [72 局对照明细](../../../artifacts/three_banners/balance-negotiation-pilot.json)
- 新版 500 局标准车道中，马帮、灯会、石工社获牌 197、238、63 局，2 局无授牌。贸易、工程与合作策略分别获牌 164、149、185 局，各出生点用三种策略均有胜局。脊地 43 局完工、37 局采用，发生 29 笔实付路费。500 局独立车道对照中，三方获牌 205、238、57 局，排队进入等待的回执由 3,640 条降至 2,873 条。 [1,000 局逐局数据](../../../artifacts/three_banners/balance-concession.json)
- 将实际采用脊地的 37 个标准车道种子各续跑至第四季。后三季共 144 趟有运单的入镇车与 3 趟出镇车使用脊地单线。所有会车台仍处于候选，未记录一条达到 120 秒的第二轮实载排队证据。 [续跑明细](../../../artifacts/three_banners/balance-growth-continuations.json)
- 场景 C 的同一规则对局中，灯会第 721 秒断粮并失去在岗准入，第 842 秒守备退回营地。石工社实际占领烽台，两方托管一木并签路条，灯会用一粮补给后再赴烽台。返岗时第二辆载粮队已经合法入段。第 1395 秒付清实物路费，第二单于第 1455 秒验收。前后两次路线预览确认为许可改变了准入。 [场景 C 回归](../../../tests/test_three_banners_rts.py)
- 新的一季远程探针实际跑到第 2160 秒。三方各实交一单，当季无人获牌。远程命令从上次的 30 条生效、72 条拒绝，变为 63 条生效、39 条拒绝，其中 26 条因单位版本改变被拒。产生 7 份 Story 战报，未触发地区新工程。这两回是不同的模型对局样本。 [远程摘要](../../../artifacts/three_banners/remote-round-trip-season.json)
- 全仓四进程回归在上一轮代码上得到 2,285 项通过、8 项失败。已复验 CLI 新入口与按运行时选择居民停滞测试，修复了其中 5 项；相关 CLI 与世界回归 157 项通过。其余 3 项属于《借骨》的居民停滞、苏醒与结构唤醒，在当前提交之前的 Git 快照上独立复现。
- 实际渲染的 Godot 完成命名往返、实交、首季授牌和第二季续档。图形负载下请求曾在服务端响应后丢失，HTTP 请求改用独立线程，接管成功后立即刷新授权视图。最终 RTS、CLI 和运行时相关回归合计通过 188 项，其中 RTS 31 项。世界包校验、Python 编译和 Git 差异检查通过。 [桌面续赛画面](../../../artifacts/three_banners/godot-round-trip.png)

## 2026-12-10 历史复跑和旧档迁移

- 正常命令入口一并持久化已提交输入、已结算回执和事实游标。三季正式规则局从第 0 秒重跑到第 6480 秒，152 批输入与 1,082 个回执逐一复验。从第 3020 秒创建分支，分支保有当时的 71 批输入和 539 条回执，继续同样的规则也重现了终局。另一项测试在同一早期分支提交不同取消命令，验证初次改令因到站时的版本变化拒绝，刷新后取消生效，源档仍照常实交。 [使用方法](rts-state-contract.md#复跑与分支)
- 使用旧版本程序真的跑完首季后，将旧档副本迁移，续跑到第二季末。从迁移时的第 2160 秒重放 54 批新输入，既有与新回执合计 733 条。源档字节校验值未变。旧档迁移之前的事实保留，没有原始输入的区间由迁移点承接。
- 真实远程 Director、Story 和 God 在同一受控实堵场景生成回执 46、49 和 52。之后只读本地存档重算到第 622 秒，16 批输入和 54 条回执一致。
- 三个对照种子分别游玩四季并导出 SQLite。种子 55 和 73 使用了脊地，仍没有第二轮的合格排队。固定采用过的新路作返程的试验产生 66 趟出镇，比原对照多 63 趟，仍未达到门槛。 [对局数据](../../../artifacts/three_banners/balance-replay-check.json)
- 脊地的短时阻塞也按 GDD 的逾期条件处理。两张不同的载粮订单在河渡转入限制，等待均不足两分钟但实际逾期。两个逾期回执共同触发脊地议题。世界仍分别检查同类等待或同类逾期，不把同一订单重复计数。
- 同一在途存档经原线与恢复线各进入第二季，新建烽台完成当季实交，全部权威状态及历史相同。第 949 秒的回放可用输入游标切到新运令提交前或提交后。项目入口也实际在第 456 秒的第 17 批输入处分支，重算后的 84 条回执一致。
- Godot 预览曾因短时连接失败丢失，客户端现会重试只读请求。打开实际渲染的桌面对局，完成往返确认、实交、授牌和原档续季。本作通过 36 项测试，与 CLI、存储和运行时合计通过 199 项相关回归。 [次季画面](../../../artifacts/three_banners/godot-replay-season.png)

## 2026-12-10 移动、动画与河谷地图

- Godot 的显示时钟在重复快照之间持续前进，带上限地纠正迟到视图造成的误差。队伍沿圆滑曲线过弯，按帧平滑转向和入位。粮车按实际显示行程滚动轮轴，经过路段交界也能延续转动。工队和守备有可单独运动的关节，呈现行路、在岗持盾及已经开始计时的作业。 [素材和挂点](../../../prototypes/three_banners/assets/README.md)
- 首图沿 GDD 的 8 个节点、12 条边布置。河面横穿河渡桥与北弯浅渡，草坡和石岸连续，烽台有地形高差，北岭用露出岩层和林缘区分。营地、集镇和林场通过不同建筑和前院识别。已在图形窗口从开局实际调度到第二季。 [真实对局画面](../../../artifacts/three_banners/terrain-pass/live-season.png)
- 工程标线合批，人物每个关节使用一个带顶点色的网格表面。方向光改用单张阴影图，背面投影消除了近景地坪的自阴影条纹。同一预览机位的绘制调用从 1,139 次降到 506 次。GTX 1660 SUPER 在 1440×900 离屏预览中达到设定的 60 FPS。本机软件渲染样本约 8 FPS。 [硬件测试](../../../artifacts/three_banners/terrain-pass/gpu-budget.txt) · [30 FPS 动画演示](../../../artifacts/three_banners/terrain-pass/unit-motion.mp4)
- 回归覆盖 60 FPS 下的重复和延迟视图、断流预测上限、暂停和恢复、独立肢体动作、走道与桥面匹配及跨路段转轮。图形运行有两方规则对手，看到粮车在路上移动并转轮，实交、授牌、继承货物和重开次季存档均通过。RTS Python 测试 36 项通过。 [素材回归](../../../prototypes/three_banners/tools/check_preview.gd) · [实局校验](../../../prototypes/three_banners/tools/check_game.gd)
- 工程页按阵营视野显示候选工程近窗内的有效证据，同一道路上的持续阻塞和实载逾期分别计数，回执可直接查阅。针对逾期触发脊地的测试同时检查了可见阵营与视野外阵营的返回。车道排队按真实优先顺序展示。
- 会车台自由采用仍待验收。试验在 21 个已采用脊地的种子上各跑三种集镇需求周期，共 63 局。记录 202 条等待，6 局各有一条符合条件的实载证据，所有会车台留在候选。该试验用的是独立装运策略及需求参数。 [试验数据](../../../artifacts/three_banners/regional-pressure-pilot.json)

### 行军与地形复验

- 暂停保留屏幕上的位置、朝向和关节。恢复及迟到的在途阻塞回执沿用该段显示进度。路口限制转向角速度，工队与守备以实际行程驱动抬脚、落脚与屈肘。采粮、施工和持盾分别由已确认的作业或驻守状态触发。 [关节与时钟回归](../../../prototypes/three_banners/tools/check_preview.gd)
- 首图包含 8 个地点和 12 条道路。河渡到集镇的两座桥都对齐车道高程，北溪石涵的两端有接坡。新增六块带挡土墙的梯田、集镇北坡民居和摊位、铺石小径与板岩坡面。滚轮围绕光标平滑缩放，无当前命令时右栏收起内容区。 [首图全景](../../../artifacts/three_banners/viewport/after/frontier-overview.png) · [集镇近景](../../../artifacts/three_banners/viewport/after/upper-town.png)
- 地形部件批量实例化，哑光模型保留顶点材质色。渲染同一预览机位时，新地貌的绘制调用从 1,045 次降到 645 次。GTX 1660 SUPER 的 1440×900、四倍抗锯齿预览达到 60 FPS 上限。Xvfb 软件渲染样本约 8 FPS。 [硬件预览记录](../../../artifacts/three_banners/viewport/map-final.log)
- Godot 连本机 Platform 实际采粮、派军、暂停与续行。正常时速的 3.2 秒图形样本记录 24 帧，队伍沿路前进 0.558 个场景单位，位置回退 0 次，脚部抬升幅度 0.271。缩放时的鼠标锚点和三个初始队伍的面板可见性也通过实局检查。原对局完成实交、返仓改道、授牌与续季，RTS 和 CLI 的 164 项回归通过。 [实局检查](../../../artifacts/three_banners/viewport/live-march-final.log) · [整季检查](../../../artifacts/three_banners/viewport/full-season.log) · [行军与采粮近景](../../../artifacts/three_banners/viewport/after/unit-motion.mp4)

## 2026-12-10 返仓改道与两轮自由成长

- 返仓途中再次选择原仓，Godot 用预览的队伍版本提交改道并保留返仓任务。定向场景中，灯会经单向路条入镇，反向受阻，随后经实际修复的烽台回营卸下一木并装入两粮。正式图形入口核对了改道回执与返仓账目，对两位规则对手完成首季授牌，再读档进入第二季。 [桌面回归](../../../prototypes/three_banners/tools/check_game.gd) · [实局图](../../../artifacts/three_banners/dispatch/after-reroute.png)
- 分别试验了路权变化和受阻返仓恢复。12 个种子、四种对照均有 49 趟脊地入镇车，均无符合条件的长等待。让队伍在报价可行时使用已采用的公共商路往返后，同组规则样本出现实际入队和持续两分钟的载粮等待。正式设置用一季长度观察会车台所需的两次等待。12 个先前已采用脊地的种子中，有两局在第四季完成会车台施工。 [对照试验](../../../artifacts/three_banners/growth-network-pilot.json) · [四季正式样本](../../../artifacts/three_banners/growth-verified/four-season-balance.json)
- 正式规则入口的种子 73 在第 2005 秒首次采用脊地。第 6121 秒和第 7561 秒各记录一张载粮单已等满两分钟。第 8365 秒，灯会以实运到场的两木建成会车台。第六季灯会进镇车与马帮返仓车实际交会，灯会于第 11641 秒完成卸粮。到第 12960 秒的 284 批输入及 2,210 个事件经独立回放一致。 [六季回放摘要](../../../artifacts/three_banners/growth-verified/replay-summary.json) · [SQLite 实录](../../../artifacts/three_banners/growth-verified/gdd/seed-73.sqlite)
- 从交会前同一秒的存档切换为共用车道，灯会在第 11701 秒才到镇，逾期并保留车上粮；扩容的原线在截止前卸完。另用同一种子只改回 12 分钟的会车台证据窗，第四、第五季分别由马帮和石工社获牌，采用一季观察窗时两季分别由灯会和马帮获牌。 [车道结算对照](../../../artifacts/three_banners/growth-verified/encounter-counterfactual.json) · [赛季对照](../../../artifacts/three_banners/growth-verified/window-counterfactual.json)
- 从同一自然对局的第 7560 秒分支，用交互 Bash 启用真实远程模型。Director 引用两份实载排队回执立题，God 在回执 1291 批准，Story 战报 1310 引用原议题 1266。三方指挥各有生效命令。工程等公共关键回执优先进入 Story，证据由来件绑定。 [真实模型复验](../../../artifacts/three_banners/growth-verified/model-story-retest.json)
- 交回规则指挥时扫描归档回执，为缺少战报的事实补写。从出现过重复战报错误的同一分支继续，原始 Story 战报保留，灯会在第 8449 秒以两木完成会车台，第五季石工社在实际交会后实交并确认采用。七季复跑共 354 批输入和 2,619 个事件。 [已批准工程的后续对局](../../../artifacts/three_banners/growth-verified/model-approved-continuation.json)
- RTS 和 CLI 合计 146 项回归通过。旧版四季存档的 191 批输入和 1,427 个事件按它记录的参数校验通过。

## 2026-12-10 前哨运输与 Godot 近景

- 粮车未到前哨时就能设置从该仓出发的常设线路。预览列出到仓、入镇和回仓路线，可指定进出口、仓粮底线与路费上限。空车可以等单预装，载车在路条只够单向时停在仓点。前哨满库时，一分钟内提走两粮并收下一木按净库位结算。封存时返还预约粮、保留车货，复通后继续周转。 [对象契约](rts-state-contract.md#一次入段和显示)
- Godot 图形局从马帮营实运一木到河渡，完成前哨，点选仓点启用线路。连续两笔实交后两份报酬木均进前哨，仓里还有两粮。暂停后核对车辆已显示在权威仓点，并重开存档确认库存。该受控场景在河渡预置四粮。首笔交付使用同车载货通过的营地全程，第二笔独立计入实交，跨运输队伍的中转衔接运单仍待验收。 [河渡图形实局](../../../artifacts/three_banners/dispatch/forward-depot.png)
- 重制仓点的遮棚、踏台、挡板、台面与实物货位，前哨扩建件只在实际建成后出现。岸边按河道撒布芦草，北岭加露土色。暂停保留步态和作业姿势，同时对齐最后确认的队伍位置。Godot 定向检查了迟到位置、过桥、抬腿、挥动工具、轮轴和全部 30 个 GLB。 [最新首图](../../../prototypes/three_banners/assets/preview/frontier.png)
- RTS 和 CLI 合计 150 项回归通过。与两位规则对手的整季、首季授牌和续档复验通过。六季旧存档的 284 批输入和 2,210 条回执仍逐项一致。经交互 Bash 使用真实远程模型复测开局，三方分别有三、一、两条命令生效。

## 2026-12-10 中转运单与货批核验

- 粮木货批在仓储、车厢、预留、托管、工程和报酬账之间随实际数量移动。规则对局从马帮营实运两趟粮至河渡，另一辆车接力入镇。第 304 秒关闭并重开存档，已预约两粮的编号和通行历史保持一致。两笔实交都证实同一条营地至集镇线路，马帮在第 2160 秒获牌。混入现场存粮的对照局只计实交。用不同道路送来两批可证粮的对照局分别记录营业窗口，关一段后其余线路继续成立。 [定向复验](../../../tests/test_three_banners_rts.py)
- Godot 图形局使用单位面板建制和直接交接。第二辆车在河渡接过两粮后入镇，集镇的「查粮单的运单」打开同一批粮、原始交接和两次实际通行。地图高亮马帮营、河渡、集镇。关闭客户端后核对原存档仍为同一批粮和两辆车的凭证。交换物资的回归同时验证了对方私有行程回执继续受权限制。 [两车中转实局](../../../artifacts/three_banners/dispatch/relayed-freight.png)
- 旧规则六季源档的 284 批输入与 2,210 条事实仍可复跑。在第 62 秒载货队伍已出发时取独立分支，继续打开分支后自动建立货批，原先的 28 条事实保留。分支推进到第 2160 秒的 43 批输入及 362 条事件一致，旧源档字节校验值保持相同。已启用货批的新版种子 73 再次在六季内采用脊地和会车台。 [旧档续跑](../../../artifacts/three_banners/dispatch/batches-legacy-midroute.sqlite) · [新版自然对局](../../../artifacts/three_banners/dispatch/batch-growth.json)
- 156 项 RTS 和 CLI 回归通过。Godot 与两名规则对手跑完首季，完成返仓改道、经营授权及第二季继承。交互 Bash 启动真实远程指挥。在有实际中转货物的受控局中，远程马帮指挥接单，第 548 秒复查运单，已验收第 10 批粮的马帮营到河渡再到集镇的完整通行。另一场三方远程开局样本到第 1120 秒累计 24 条生效指令，当时尚无实交。

## 2026-12-10 远程指挥的运输连续性

- 用相同开局和 8 倍核验时速，分别跑一场旧版及新版三方远程对抗。旧样本实交两单且无人获牌。新版马帮、石工社、灯会分别实交两单、一单、两单，灯会获牌。新版实录的 170 批输入和 505 条事实可复跑。 [旧样本](../../../artifacts/three_banners/remote-competition/baseline.json) · [新版样本](../../../artifacts/three_banners/remote-competition/freight-commitments.json)
- 定向验证丢单后取得另一张可运粮单、空车去仓恢复循环，连败时规则指挥只补闲置队伍的动作。受控远程局的灯会车在用完单向河渡路条后载木受阻，实际建成烽台后模型在第 915 秒经 `T-C`、`L-T` 保留返仓任务改道。第 1275 秒一木入账、两粮预装。 [受控实录](../../../artifacts/three_banners/remote-competition/one-way-return.json)

## 2026-12-10 实机行军和首图近景

- 正常对局以 1.2 倍世界时间运行。首图定向检查覆盖乱序和重复时钟样本、断流减速、工作姿势、落脚、双向车道和护送间距。真实 Godot 客户端下达采粮和行军令，在田边开始作业，再让工队与守备走入各自道路。最终软件图形窗口的 3.2 秒在途采样显示工队前进 0.507 场景单位，抬脚 0.133 单位，沿道路回退为 0 次。暂停后记录同一足部变换。测试同时用地图投影核对了马帮营、河渡、烽台和集镇的点选。 [实机校验](../../../prototypes/three_banners/tools/check_game.gd)
- 重制谷口和坡面的高程、岩壁、河水、车辙、秋林、田垄及三阵营营地。31 个 GLB 完成导入。全景保持营地、林场、河渡、烽台、脊地和集镇的操作区分。1440×900、4×MSAA 的独立预览在 GTX 1660 SUPER 达到 60 FPS 上限。软件窗口的在途采样约 8 FPS。 [全景](../../../artifacts/three_banners/polish/frontier-overview.png) · [以权威视图录制的近景](../../../artifacts/three_banners/polish/march-and-work.mp4) · [显卡采样](../../../artifacts/three_banners/polish/gpu-budget.txt)
- 在图形窗口对两名规则对手完成整季，实际核对粮车在途、车轮、实交、返仓改道、授牌和原存档进入第二季。RTS 和 CLI 回归共 159 项通过。 [第二季实机画面](../../../artifacts/three_banners/polish/live-season.png)

## 2026-12-10 三位真实指挥运行时接管

- 从图形 Godot 的阵营选择接管正在等远程回包的马帮。三位真实指挥均从世界第 1 秒开始规划。马帮控制代次由 2 变为 3，在第 9 秒暂停。旧规划的真实输出收到后记为过期回执 17，原运单、车货和在途区间都保持在暂停前的权威状态。队伍面板可直接查到开局经正式 Agent 命令接口安排的运单来源。 [图形画面](../../../artifacts/three_banners/control-recovery/agent-takeover.png)
- 交回后控制代次为 4。恢复时钟后新指挥于第 61 秒发起规划，原粮车于第 121 秒实际通过 `M-F`。实录 17 批输入、44 条事实复跑一致。该测试使用开局已有运单和核验时速。 [接管实录](../../../artifacts/three_banners/control-recovery/agent-takeover.json)
- 定向测试把正常回包、已完成但迟于墙钟截止的回包、以及过期后才返回的回包分别放在世界暂停期。实际完成时刻决定是否超时。前代次失败不占用新代次的补位计数。客户端丢弃旧阵营的观战和凭证读请求。最终版本再次连三位真实远程指挥，仍在第 61 秒重新规划、第 121 秒通过同一段路。17 批输入、37 条事实逐项复跑。 [模型回归](../../../tests/test_three_banners_rts.py) · [Godot 回归](../../../prototypes/three_banners/tools/check_preview.gd) · [再次实测](../../../artifacts/three_banners/control-recovery/agent-takeover-current.json)

## 2026-12-10 桌面断供恢复与买路对照

- 场景用正式命令布置开场，图形 Godot 从第 482 秒开始指挥灯会。守备面板能查看下一餐、按现粮预计缺粮时刻、带粮补给点和受阻路段。同仓两队按实物份数和各自饭点预测，授权之外的守备不显示补给数据。
- 烽台守备第 721 秒断粮离岗，玩家暂停后下令，于第 782 秒主动退守。工队第 964 秒带一粮到原驻地，因接收者已撤离而保留这份粮。随后同粮车一起排队回营，第 1466 秒把这份粮交给守备。守备第 1793 秒重新到达烽台。 [图形对局](../../../artifacts/three_banners/control-recovery/recovery.png)
- 第一单第 731 秒实交，报酬木在第 971 秒入烽台账仓。控制变化后，第 1249 秒签订路条并托管现场木料。第二单实际经烽台通行，第 1709 秒支付一木，第 1769 秒卸完。桌面可以打开该单的完整运单。 [回执和时序](../../../artifacts/three_banners/control-recovery/recovery.json)
- 从首次提出路条之前的同一存档分支，重放时钟和同一张粮单的正式指令。没有签订路条时，烽台预览提示需要路条，订单第 1349 秒因无可及时卸粮的线路被拒，营仓三粮保留。正式入口分别复跑原局的 35 批输入、185 条事实，以及对照的 29 批输入、138 条事实。RTS 和 CLI 回归 164 项通过。 [原局](../../../artifacts/three_banners/control-recovery/recovery.sqlite3) · [未买路的分支](../../../artifacts/three_banners/control-recovery/recovery-without-permit.sqlite3)

## 2026-12-10 路条争夺、续约与季末资格

- Godot 路条可约定方向、获准队伍、期限和木料费用，买方查看两程预计入段及季末连续营业窗口。签署、争夺、复通和首过交割均有可查回执。在烽台的受控恢复局中，从界面提出仅准灯会粮车向集镇行驶的八分钟路条。石工社还价为七分钟，买方按新版本签署。实际先付一木，第二单于第 1829 秒实交。由同一前缀重放并移除全部议价指令后，该单拒绝且营仓三粮保留。 [改约和对照凭证](../../../artifacts/three_banners/route-rights/counteroffer-final.json)
- 河渡受控局中，灯会粮车第 502 秒凭路条出发，第 541 秒起关口被石工社争夺，第 622 秒粮车实际出段并交割一木。玩家在 Godot 发出返程，车等到第 752 秒争夺结束才按同一许可进段，第 872 秒实际返回。路条担保仍在托管，首过只结算一次。图形检查包含打开争夺原始回执。 [桌面画面](../../../artifacts/three_banners/route-rights/contest-final.png) · [通行与对账](../../../artifacts/three_banners/route-rights/contest-final.json)
- 三个季末分支共享两次实交，分别在第 301 秒和第 916 秒。限制河渡后，上一期路条于第 2145 秒到期。当下一辆车预计到关口时已赶不上现有路条，营业线于第 2025 秒停止满足发车条件。若新路条第 2150 秒才生效，终局当秒可发车，五秒空档依然中断连续营业条件。玩家在 Godot 提前续签首尾相接的路条后，马帮获牌，次季再凭续约实交一单。次季车第 2281 秒获准入段。路条第 2328 秒到期，车按原准入走完，第 2401 秒出段并付费。 [三支分支及复跑](../../../artifacts/three_banners/route-rights/renewal-final.json) · [次季实交画面](../../../artifacts/three_banners/route-rights/renewal-final.png)
- 本机以 `scripts/three-banners check-live --road-rights`、`--renewal` 和 `--recovery` 走桌面正式命令，相关 RTS 和 CLI 165 项回归通过。定向测试核对回程恰在到期端点的报价、买卖方与旁方的回执权限。六份存档均使用正式 `--verify-replay` 入口复跑。 [测试记录](../../../artifacts/three_banners/route-rights/python-check.log)

## 2026-12-10 季末退出恢复与跨季交接

- 受控场景用正式命令完成两笔实交。第 2158 秒，石工社载粮车在河渡路上，灯会粮车在同路排队，烽台完成 87/180 秒工时，马帮守备将在第 2165 秒用粮，两份已签路条的木料仍在托管，还有一份待议的通行条款。Godot 在默认季末第 2160 秒结算并退出。重开本地服务与桌面窗口后，重新进入马帮，控制代次与已存时点一致。旧季过期订单的两粮保留在原车，未结算的订单报酬回到集镇备用账。 [季末画面](../../../artifacts/three_banners/season-boundary/rollover-final-closed.png)
- 次季第 2161 秒对原提案还价，第 2165 秒实际扣军粮。第 2180 秒路条到期，原车按确认过的准入于第 2192 秒完成通行并只付一次路费，排队车在同秒接上。烽台第 2251 秒正式开通，马帮接下交接窗口里提出的第五号粮单，经烽台于第 2701 秒完成卸粮。重开档与同输入的连续运行档最终状态一致，两个存档各重算了 30 批输入和 193 条事实。 [次季交接界面](../../../artifacts/three_banners/season-boundary/rollover-final-invite.png) · [送达画面与凭证](../../../artifacts/three_banners/season-boundary/rollover-final.png) · [回放对账](../../../artifacts/three_banners/season-boundary/rollover-final.json)
- 经交互 Bash 使用真实远程模型，三方都在第 2158 秒发出规划。换季后三个旧结果均以 `stale_season` 记入回执。第 2220 秒三方基于新季状态发起新一轮，共提交七条经校验的队伍意图。旧 Story 仍能引用已授权的历史回执。远程存档按正式入口复跑 16 批输入及 41 条事实。 [远程规划回执](../../../artifacts/three_banners/season-boundary/planner-season.json)

## 2026-12-10 首图河谷与队伍动作

- 工队和守备离开营地、进出路段、转弯与入位时保持连续的显示速度。路段增容后，粮车逐渐并到新车道。双脚按道路纵坡和横坡落地，暂停时同地点内保留姿势和画面位置，续行从该帧开始。重复视图跳过场景刷新。 [定向检查](../../../prototypes/three_banners/tools/check_preview.gd)
- 工队有镰刀割粮、持斧伐木和挥槌施工动作，守备重新配了持矛、举盾和披肩摆动。Blender 重建并导入了 39 个运行模型。在真实 Platform 对局中，工队从田边作业转入行军。GTX 1660 SUPER 的 3.2 秒画面记录了 193 帧，前进 0.558 场景单位，脚抬起 0.274 单位，沿路回退 0 次。暂停和续行均经过检查。 [图形对局记录](../../../artifacts/three_banners/art-motion/live-hardware-final.log) · [行军与作业画面](../../../artifacts/three_banners/art-motion/unit-motion.mp4)
- 山谷延伸到战区外，北坡有连贯山脊，水面沿原河道向两端延伸。首图增加河渡木栈、采石坡和岔路界石，林场补上锯架，集镇瓦面、门窗及石径有近景细节。战略地图沿用 8 地点和 12 条道路。1440×900 的硬件预览在 4.503 秒内绘制 271 帧，达到测试设定的 60 FPS。该样本使用本机 GTX 1660 SUPER，显示器熄屏时通过进程参数关闭垂直同步。 [首图全景](../../../artifacts/three_banners/art-motion/frontier-overview.png) · [采石坡](../../../artifacts/three_banners/art-motion/stone-district.png) · [河渡](../../../artifacts/three_banners/art-motion/ferry-district.png) · [负载记录](../../../artifacts/three_banners/art-motion/map-final.log)
- 同一游戏入口在两名规则对手参与下完成实交、在途返仓改令、授牌和进入第二季。RTS 与 CLI 回归共 167 项通过。 [对局检查](../../../artifacts/three_banners/art-motion/full-season.log) · [Python 回归](../../../artifacts/three_banners/art-motion/python-check.log)

## 2026-12-10 河渡中断、改道和跨季工程

- 道路结构性中断及复通进入权威输入和回放。Godot 保留已建道路，标记中断，可从地图打开公开回执。受阻队伍在时间运行时保持已走进度，预计抵达时间等复通后重算。护送组定向测试在路条过期后仍从原处复行，初始入段秒保留，通行费只付一次。 [实局停驶画面](../../../artifacts/three_banners/road-obstruction/detour-blocked.png)
- 在受控的两车实载局里，河渡第 631 秒中断，第 1170 秒复通。已经入段的马帮货车于第 1260 秒抵达，第 1320 秒卸完。玩家在 Godot 改派尚在节点的灯会粮车，经林场、已修烽台入镇，第 1164 秒交完原订单。同一存档省去这一条改令，第 1322 秒订单到期，原两粮随车到镇。两个分支均按正式入口复跑至第 1408 秒。 [改道运单画面](../../../artifacts/three_banners/road-obstruction/detour.png) · [两路对照](../../../artifacts/three_banners/road-obstruction/desktop.json)
- 交互 Bash 的真实远程指挥在同一受控路况看见第 1322 秒的真实期限和可用替代路线。第 637 秒的回执接受灯会改令，第 1117 秒实际交货。远程存档复跑 19 批输入、91 条事实。本样本由灯会指挥单独决策。 [远程回执与运单](../../../artifacts/three_banners/road-obstruction/model-detour.json)
- 种子 73 的第四季分支在第 8640 秒同一存档中保留已经修好的烽台、已采用的脊地、建到 146/180 秒的会车台、一份仍有效的路条、原未交单和留镇的两粮。灯会获牌，交接窗口邀发第 23 单。第五季从原进度继续施工，会车台第 8675 秒实际开通。邀单窗口结束后，石工社沿早已修通的脊地送货，第 9241 秒完成验收。重开和连续运行各重算了 190 批输入、1514 条事实并得到相同状态。 [跨季并行工程对账](../../../artifacts/three_banners/road-obstruction/parallel-works-final.json)
- RTS 与 CLI 共 170 项回归通过。快照定向测试验证己方与观战视图的库存、季结账本停在各自读取版本。旧六季存档仍复跑 284 批输入和 2210 条事实一致。 [回归](../../../artifacts/three_banners/road-obstruction/python-final.log) · [旧档核验](../../../artifacts/three_banners/road-obstruction/old-campaign-replay.log)

## 2026-12-10 河渡落脚、粮车和聚落近景

- Godot 以入段秒识别一趟通行。漏掉回程和下一次入段之间的视图时，新一趟使用自己的进度。中断和复通保留原入段秒，已显示的进度不回退。河渡和北溪桥面以缓坡接入，同样采样 2,400 段，中心线最大的相邻高度差从 0.0791 降至 0.0144 场景单位。左右车道也通过连续性检查。 [旧版测量](../../../artifacts/three_banners/valley-refresh/baseline-motion.log) · [定向检查](../../../prototypes/three_banners/tools/check_preview.gd)
- 两脚按地形实际三角面独立落地，更换路段时平滑切换接触高度。粮车增加独立四蹄、头尾和轮轴的动画，车厢保留原货位。三个营地安排路肩停车位，点击驮骡可选中整车。正常速度的实际图形局从割粮转为行军，在 3.2 秒内采到 193 帧，前进 0.684 场景单位，抬脚幅度 0.284，沿路回退 0 次。暂停和续行通过。 [实机画面](../../../artifacts/three_banners/valley-refresh/live-march.png) · [运行记录](../../../artifacts/three_banners/valley-refresh/live-march-final.log)
- 首图改用贴地的营院和田土，河滩增设停靠棚、渡船和垂柳，集镇从货场沿北巷门连到坡上民居。采石坡与营口连通，烽台工程线绕东坡接入。坡巷用于场景呈现，战略地图按 GDD 的 8 个地点和 12 条道路组织。Blender 重新输出 44 个模型，Godot 完成全部导入与状态预览检查。 [首图全景](../../../artifacts/three_banners/valley-refresh/valley.png) · [河渡](../../../artifacts/three_banners/valley-refresh/ferry.png) · [集镇](../../../artifacts/three_banners/valley-refresh/market.png)
- 正常时速回放授权的实际对局视图，录下镰刀割粮、守备行军和粮车过桥。GTX 1660 SUPER 在 1440×900 的地图预览中 4.503 秒渲染 272 帧，达到 60 FPS 测试上限。 [动作短片](../../../artifacts/three_banners/valley-refresh/valley-motion.mp4) · [渲染记录](../../../artifacts/three_banners/valley-refresh/map-render.log)
- 渲染窗口内对两位规则对手跑完一季。实际粮车完成交货和下一趟返仓，确认改令后保留原报酬木，并获得授牌、带着货物进入第二季。 [整季运行记录](../../../artifacts/three_banners/valley-refresh/full-season-final.log) · [第二季画面](../../../artifacts/three_banners/valley-refresh/live-season.png)
- 受控阻塞局重新验证实载车停驶和复通。改道分支于第 1171 秒交粮，原路分支在第 1322 秒超期并保留两粮。两个分支均完成回放。RTS 与 CLI 共 170 项通过。 [阻塞对照](../../../artifacts/three_banners/valley-refresh/obstruction.json) · [Python 回归](../../../artifacts/three_banners/valley-refresh/python.log)

## 2026-12-10 三位远程指挥跨季和路条实物交割

- 从两车载粮、烽台已实际修好的受控开局交给三位远程指挥。第 631 秒关闭河渡，灯会报价给出经林场、烽台入镇的路线，最晚卸货为第 1322 秒。灯会的真实计划回执 51 产生改令 53，第 1150 秒由原粮车卸下两粮。运单 114 逐段证明从灯会营出发的完整线路。第 1320 秒马帮沿复通后的河渡交付原单。 [远程指挥、运单和回放](../../../artifacts/three_banners/remote-campaign/obstruction.json)
- 石工社第 631 秒的真实回包在验收时有意扣留。超时回执 64 生效后，旧传输继续等待，第 871 秒新规划仍能发出。旧回包合法成形，迟到后没有提交计划。定向回归覆盖两个传输都在清理时的限额、空闲规则补位、回包后重试和原运单连续。实际停驶和复通按授权通知拥有该车的指挥。 [调度与视图回归](../../../tests/test_three_banners_rts.py)
- 同一存档完成两个季结。首季实交 2 单，任何一方都未到两单。次季马帮 2、石工社 1、灯会 2。合格的马帮和灯会按最后一笔实交时间比较，灯会以第 3439 秒对马帮第 3575 秒获牌。3 方两季分别有 9、6、8 和 14、8、14 条生效的模型指令。Story 写了 20 份有原始事实的战报。正式入口复跑 269 批输入和 856 条事实。 [季结账本与复跑](../../../artifacts/three_banners/remote-campaign/obstruction-replay.log)
- 单独的受控河渡交易开局实际运到双方各一木并备好守军接济。初次真实探针提出 600 秒路条，被规则拒绝。向模型提供 480 秒上限、本方木料及授权行程报价后，新样本由灯会第 534 秒提议、马帮第 592 秒签署。灯会原车第 638 秒凭约入段，第 758 秒实际完成通行并只付一木，第 818 秒完成两粮交付并收到订单报酬。同一出价前存档重放后续指令，只将持续时间改为 600 秒，提议、签署和原线申领相继被拒，车仍在河渡带着两粮，双方各自的一木留在原账仓。 [原始超限提议](../../../artifacts/three_banners/remote-campaign/market-negotiation-final.json) · [成交与付费](../../../artifacts/three_banners/remote-campaign/paid-agreement.json) · [同档对照](../../../artifacts/three_banners/remote-campaign/same-offer-600s.json)
- 普通单次回放曾能完成，正式分支再次回放时出现改令路线被清空。追踪到在途任务逐段消费了保存的指令数组。路线由任务独立持有后，重复回放保留路线，正式入口从第 4320 秒导出相同的 856 条事实并接入第三季。174 项 RTS 与 CLI 回归通过。路条定向检查覆盖收件方在最短间隔后复盘、双方报价只读自身已授权数据、超限还价保留原条款并触发再次规划。 [回归日志](../../../artifacts/three_banners/remote-campaign/python-verified.log) · [正式入口续赛](../../../artifacts/three_banners/remote-campaign/third-season.log)
- 正式服务由同一条时间线运行到第 6480 秒并评审第三季。马帮、石工社与灯会新增 17、21、10 条生效的模型指令。石工社和灯会各实交两单，石工社末单第 5940 秒实交，早于灯会的第 6360 秒，取得第三季授牌。三季无人获得两次授权，战役没有达标。全线复跑 427 批输入、1365 条事实。 [战役账本](../../../artifacts/three_banners/remote-campaign/third-season.json)
- Godot 从已结算的存档读取最新一季、各方实交和最后一单时刻。第三季界面显示石工社早 7 分钟。复查真实战报发现模型将领取的一木误写作交付物。授权纪事的实交正文现在直接取权威收据的卸粮和领取报酬，原文字及证据可对账。175 项 RTS 与 CLI 回归通过。 [实机结算画面](../../../artifacts/three_banners/remote-campaign/campaign-settlement.png) · [渲染校验](../../../artifacts/three_banners/remote-campaign/final-settlement-render.log) · [本轮回归](../../../artifacts/three_banners/remote-campaign/python-final-all.log)

## 2026-12-10 首车引导与标准开局三季对抗

Godot 开局直接显示实交、营业通路、经营牌和不同入口目标。接管后可从同一面板选中自家粮车及集镇公开粮单，比较最快路线及指定入镇边。去程、卸货截止、回仓、报酬去向与暂停中排队均有可见反馈。开着两名规则对手的桌面对局从这一入口完成实交、返程改令、重复运输、马帮授牌和下一季原货接续。另跑通灯会的断粮、接济、买路和第二趟实交。1440×900 硬件截图核对了开局文字、线路及预览。

Platform 将指定订单预览和实际申领对齐。定向测试覆盖邀单解除的首秒、两辆车对同一阵营在途名额的竞争，以及报价前后状态一致。额外规则对照验证两队同秒申请最后一批林木、营地兼公共账仓时造车与交换争用木料、普通道路双向并行与渡口反向排队、原址烽台在未修、修成有人和修成空岗时的三种结算。

正式服务从默认地图、库存、队伍和公开粮单启动三位真实 `remote` 指挥。仅将播钟加速到每墙钟秒 12 个世界秒，未预布货物、封路、代下指令或人工换季。第 6480 秒共 487 批输入、1582 条事实正式复跑一致。马帮、石工社、灯会各季实交分别为 `3/0/2`、`1/1/2`、`2/2/1`。马帮和石工社各得一枚经营牌。第二季灯会完成两单，但季末缺少合格的持续通路。三方共 149 条实际生效的模型指令，Story 生成 32 条以事实为依据的纪事。

这场自由局的实交都经过河渡，三方无人达成战役目标。同局未产生商务合同或工程。石工社第 359 秒实卸一木到烽台，第 825 秒又把这笔木运回林场。第 3847 秒提交出资时，Platform 按工地缺可用木料退回。该链可以用同一份存档复查。183 项 RTS 与 CLI 回归通过。

## 2026-12-10 工程运料接手与入镇口

Godot 工程面板显示己方可拨木料及预计运木入账时间。玩家先投入烽台现有的一木，再下达一次运木并接手施工的指令。标准开局的灯会工队第 242 秒把第二木实际入工程账并开工，于第 422 秒开通 T–C。灯会粮车随后以正式粮单经 L–T、T–C 于第 1003 秒实交，运单含两段道路回执。7 批输入及 36 条事实复跑一致。

定向测试确认工队随首批材料抵达后等另一方出资、装料预约中存档重开、多人出资时保持工程上限、剩木留在原车，以及对手取不到己方在途项目安排。模型需要明确引用原命令 ID 才能改派已接受工程任务的队伍。授权报价覆盖己方尚未实交的入口，给出完整接单参数和可用返程。

真实远程三方从标准开局运行。灯会在第 51 秒拨入一木，工队另运一木至第 292 秒实投，修复工程第 472 秒开通。石工社在第 1529 秒持两粮经 T–C 实交。同季石工社和马帮均实交两单，马帮依末单次序获牌。修复费用由灯会承担，开放后石工社也可以经新入口竞争。

三方继续自主经营到第 6480 秒，使用标准地图、资源和队伍，播钟加速到每墙钟秒 12 个世界秒。三季合计实交 12 单。灯会第二季经两条入口实交三单，在第二季和第三季各得一枚经营牌，第 1425 条回执确认战役胜利。455 批输入、1429 条事实由正式服务入口复跑一致。此局未产生自发路条、交换或脊地议题。

远程服务从同一开局复跑一季。灯会第 474 秒修好烽台，第 1436 秒经 T–C 实交，返程经同一条路。灯会与石工社同为两单，灯会较早完成末单而获牌。138 批输入、445 条事实复跑一致。最终 Godot 回归在粮车卸货时验证顶部入镇口即时变为 `1/2`，经营牌仍由季末结算。RTS 与 CLI 共 188 项通过。

从三季胜局的原始存档读取 Godot 结算，确认灯会的授牌 `2/2`、入镇口 `2/2` 和胜利消息。长账本在面板内换行，1440×900 画面完整显示三季结果。两位规则对手参与的桌面整季重新跑通实交、改令、授牌和续季。

## 2026-12-10 路口出发、坡面步态与聚落地形

回归从队伍离开站位的第一帧开始。此前 48 种工队及守备出发组合有 23 种沿道路方向倒退超过 0.09 场景单位，最大值为 3.775。站位已在道路前方的队伍现在从附近并入，随后逐步归到真实在途进度。新版同组样本降为 0 种。42 倍速切回原速时旧显示时钟最多倒退 0.853 世界秒，修复后等新一秒到达并接续预测。队伍支撑脚保留世界坐标落点，转弯时髋膝求解横向和前后的位置。脚步、工具、盾牌、车轮、驮骡和旗面均由 Godot 逐帧绘制。

首图加入更连续的峡谷岩脊、河渡急流和桥板、北坡钟楼和石阶、采石运料轨道及九块梯田。游戏默认镜头推进到 61 场景单位。47 个 Blender 模型通过 GLB 导入，重复林石和碎石按材质合批。用 GTX 1660 SUPER 在 1440×900 下以 60 帧为上限测了 4.5 秒，渲染 272 帧。 [当前地图与素材](../../../prototypes/three_banners/assets/README.md)

正常时速的桌面实局经过真实采粮、出发、暂停和恢复。3.2 秒记录 193 帧，沿路推进 0.544 场景单位，脚跟抬升幅度 0.284，0 次回退及 0 帧脱离地表。河渡中断的独立桌面局验证原车冻结与复通，另一辆车经烽台于第 1184 秒交粮。189 项 RTS 与 CLI 回归通过。 [实局行军截图](../../../artifacts/three_banners/animation-pass/live-march.png) · [正常时速的动作和过桥短片](../../../artifacts/three_banners/animation-pass/unit-animation.mp4)

同版图形客户端和两名规则对手跑完首季。路线预览、车轮、实物交割、返仓改令、持续运输、授牌及次季承继通过。 [第二季实局画面](../../../artifacts/three_banners/animation-pass/live-season.png)

## 2026-12-10 自由路条筹备与两轮工程角色

阵营可查看己方关口托管木料、已派运料、守备补给时限、自己可用的载具和可见来车。定向验证从河渡没有木料的标准开局提交守关、现场运料、报价与按顺序签署及派车。凭原始过路和实卸回执核对付木。Godot 提供同一个现场运木指令。

真实远程自由对局中，种子 73 的马帮第 1141 秒与灯会签订路条。粮车当时正在卸货，灯会守备在车能返程前断粮离岗，该约按原期到期。三组自由远程实录合计三次达成路条，尚未产生对应的实际路费支付。另一次两季实录在第 466 秒因载粮车实际受限形成一条新路议题依据。 [签署和到期实录](../../../artifacts/three_banners/remote-campaign/commercial-crossing-73.json) · [实际运输压力](../../../artifacts/three_banners/remote-campaign/commercial-linked-order.json)

从种子 73、轮换起手优先位的开局，三方用规则指挥，Director 与 God 使用真实远程模型，到两角色决策点时定步等待回包。两张实载单的受阻回执 68、71 使 Director 在第 432 秒立题，God 第 444 秒批准。石工社实地勘察、支付三木和施工，第 1513 秒开通脊地，第 2005 秒实交并采用。第二轮由两次实载排队触发，Director 第 7572 秒立题，God 第 7584 秒批准，灯会运两木于第 8377 秒建成会车台，第 11641 秒在对向交会后实交。六季共 300 批输入、2117 条事实复跑一致。 [地貌成长及实际卸粮回执](../../../artifacts/three_banners/remote-campaign/natural-growth-roles-rotated.json)

## 2026-12-10 单向合同、营粮恢复与同局采用脊地

买方可按一份来约连续签署及下达接单或改道。报价覆盖入镇卸粮后的返程，单向河渡来约可与烽台回程配对。两条指令独立核验。受控回归在卖方把最后一木另行预留时拒绝签署及改道，原运单与两粮保留。释放原木后签约可救回同一订单，实际过河付费。Godot 图形用例通过单一操作提交签约与接单，灯会第 732 秒实交，报酬木经烽台回营。17 批输入、87 条事实复跑一致。 [桌面单向报价](../../../artifacts/three_banners/remote-campaign/licensed-freight-offer.png) · [交割与返程凭证](../../../artifacts/three_banners/remote-campaign/desktop-licensed-final.json)

无人接管的自由开局用种子 73、起手优先位偏移 1 和 660 秒订单时限。三位阵营指挥及世界角色使用真实远程 provider，播钟 12 倍。两张实际载粮单在河渡争夺中等候，Director 根据回执 105、153 于第 606 秒立题，God 第 630 秒批准。灯会第 3631 秒完整通过关口，向马帮付一木。同一世界的原局使用三木筹齐脊地预算，第三季结束时完成勘察。

从该局第 4320 秒换上提供勘察和施工草案的新指挥版本。石工社第 4546 秒勘察、实际施工至第 4944 秒开通两边。随后从第 4944 秒换上营地补粮与新路常设往返的报价。石工社第 4996 秒发布产粮和调运，首批实粮第 5296 秒入营，第 5760 秒满足留存条件后接单。粮车携两粮依次经 S–W、W–R 和 R–C，于第 6240 秒实交。采用回执 1425 连接货车通行和交付。三季 454 批输入、1475 条事实由正式入口复跑一致。 [三季实录](../../../artifacts/three_banners/remote-campaign/rotated-adoption.json) · [新路在途回放](../../../artifacts/three_banners/remote-campaign/ridge-live-haul.png)

上述历史两次更换指挥版本后接续。终版用同配置冷开局的首季另有两张载粮单签约后真实付费。粮单 2 第 707 秒过河，卸粮最早第 767 秒，超过第 766 秒的末刻。一木路费照实际通过结算，粮仍在车上。粮单 5 第 1844 秒过河付费，第 1904 秒真实卸粮。193 项 RTS 和 CLI 回归通过。 [终版冷开首季对账](../../../artifacts/three_banners/remote-campaign/rotated-release-first-season.json)

同一次终版冷开局连续运行至第 6480 秒。马帮获首季经营牌，灯会经河渡和烽台实交后在第二、三季获牌并完成战役。工程完工发生在原有烽台，世界角色登记 27 份纪事。同一模型局内由受阻自动成长两轮的证据仍待补齐。正式历史复跑覆盖 509 批输入和 1676 条事实。 [终版三季对账](../../../artifacts/three_banners/remote-campaign/rotated-release.json)

## 2026-12-10 近景跟随、换路脚步和首图分区

已出现的队伍收到抵达或改路快照时，暂停仍保留画面里的原位置和姿势。恢复从该帧继续移动。过渡高度同时用于队伍中心、脚、躯干、轴线和驮骡。原地转身触发脚步，摆动脚起落速度渐变。用 Godot 定向用例复验暂停中收到新站位、恢复首帧、转身抬脚及切换路面时的鞋底高度。 [定向检查](../../../artifacts/three_banners/closeup/check-final.log)

选中一支队伍按 F 跟随，按 Home 恢复全图。地形小地图用同一高程绘制河道和等高线，用当前权限视图绘制通路和队伍。点击可跳转，并保留原队伍选择。实际对局验证从割粮转入行军，沿途跟随、暂停、恢复和跳转。正常速度下，用 GTX 1660 SUPER 在 3.2 秒采到 193 帧，沿路推进 0.706 场景单位，抬脚幅度 0.285，采样中回退和浮空均为 0，单帧最大路程 0.006。 [实机记录](../../../artifacts/three_banners/closeup/live-march.log) · [动作录像](../../../artifacts/three_banners/closeup/unit-motion.mp4)

首图增加河湾水车坊、西谷货廊、南坡引水亭与坡渠，采石坡有两层工面，路面用车辙和碎石路肩区分压实土路与板岩。50 个 GLB 通过导入与材质检查，水车保留独立转轴。首图沿用 GDD 的 8 个指挥地点和 12 条战略道路组织地形。 [地貌近景](../../../artifacts/three_banners/closeup/finished-details.jpg) · [Blender 源文件与挂点](../../../prototypes/three_banners/assets/README.md)

同版桌面实局与两名规则对手完成首季，核对车轮、驮骡步态、至少两单实交、返仓改令、经营牌和第二季的继承载荷。换季提示依据已收到的赛季状态显示。定向实局在服务正常执行换季后丢弃 HTTP 回执，客户端仍显示第二季和确认消息。独立跑了 86 项 RTS 规则与 107 项 CLI 测试，全部通过。 [开局实拍](../../../artifacts/three_banners/closeup/opening.png) · [首季实局记录](../../../artifacts/three_banners/closeup/live-season-confirmed.log) · [丢失换季回执](../../../artifacts/three_banners/closeup/lost-season-reply.log) · [规则回归](../../../artifacts/three_banners/closeup/rts-regressions.log) · [CLI 回归](../../../artifacts/three_banners/closeup/cli-regressions.log)

## 2026-12-10 桌面封关、建路和实交对照

从原始开局在 Godot 接管石工社，安排林场采木并向集镇接第一单。两个对手按验收场景提交合法守关、补给和运输指令。马帮取得正式旗权并封关后，灯会与石工社两辆实载车分别在第 433、481 秒留下满两分钟的受阻回执。规则 Director 当秒登记议题，规则 God 第 482 秒批准。玩家从粮车面板打开原始议题，再由工程面板投入三木、勘察并施工。施工和运料按钮标明各自的工程名称，缺木时显示到场等料。 [桌面首单存档](../../../artifacts/three_banners/desktop-growth/ridge-adopted.sqlite3) · [新路采用界面](../../../artifacts/three_banners/desktop-growth/ridge-adopted.png)

脊地在第 1202 秒开通。石工社的新粮单沿河渡至林场再经脊地的两段新路，第 1802 秒实际卸下两粮。对照档保留原始同批粮、同一粮单和同秒命令，仅撤掉施工。第 1322 秒因无可按时卸货的线路而拒绝接单，货车留在河渡，两粮仍在。首局的 21 批输入、134 条事实以及对照局均完成正式回放。 [两局凭证与回放](../../../artifacts/three_banners/desktop-growth/ridge-adopted.json)

从保存的第 1920 秒重新打开 Godot，保留首份采用回执 #124 和原有的单车道。下一季两张新粮单在脊地各排队满两分钟，第 2857 秒登记会车台议题。石工社和灯会各投入一木，工队于第 3102 秒完工。两车实际对向交会，灯会第 3332 秒卸下两粮，并以回执 #274 确认采用。关闭该次施工的同命令分支仍是单车道，石工社原车第 3452 秒才返到脊地，比有会车台的第 3332 秒晚两个世界分钟。正向存档有 46 批输入及 283 条事实通过正式回放。 [同档续季和两路对账](../../../artifacts/three_banners/desktop-growth/passing-bay.json) · [交会回放](../../../artifacts/three_banners/desktop-growth/passing-bay-encounter.png)

会车台在通车后加宽实际沿坡道路并分开两车轨迹，采用凭证可直接高亮实走路段并打开公开卸货收据。定向测试核验了未授权阵营仍只能访问公开采用路线和卸货记录。Godot 素材、会车和桌面交付检查通过。193 项 RTS 和 CLI 回归通过。 [公开采用画面](../../../artifacts/three_banners/desktop-growth/passing-bay-replay.png) · [Godot 检查](../../../artifacts/three_banners/desktop-growth/renderer-final.log) · [规则回归](../../../artifacts/three_banners/desktop-growth/regressions.log)

```sh
ridge_check_dir=$(mktemp -d)
scripts/three-banners check-live --ridge-growth --trace "$ridge_check_dir/ridge.json"
scripts/three-banners check-live --ridge-traffic "$ridge_check_dir/ridge.sqlite3" --trace "$ridge_check_dir/traffic.json"
```

## 2026-12-10 停车收步、护送队形与首图地貌

旧版的队伍在贴近目标时会从行进突然切到停止，护送方在路段首尾也会和粮车重叠。新版按每帧时长积分受阻尼的位移，护送组在道路入口使用同一进度并保留车后队形。相同停车样本的峰值减速度由 6.164 降到 1.138 场景单位每平方秒。12 条路的双向入口、中央及出口均检查了车与护卫的目标站位间距。选中队伍的轮廓沿脚下坡面取高。 [旧版采样](../../../artifacts/three_banners/visual-polish/before-motion.log) · [新版采样](../../../artifacts/three_banners/visual-polish/after-motion.log) · [定向回归](../../../artifacts/three_banners/visual-polish/check-release.log)

低帧率的加速对局中，权威第 271 秒的画面曾落后到第 90 秒。客户端现在按单调时钟轮询。显示时刻明显落后时，用最近一次确认的秒数重新接续，位置交给阻尼过渡。低帧率回归重放第 93、140、219 和 271 秒的快照。新版独立快进样本在权威第 182 秒时显示至第 176.54 秒。 [原运行采样](../../../artifacts/three_banners/visual-polish/capped-trace.log) · [新版运行采样](../../../artifacts/three_banners/visual-polish/trace-corrected.log)

工队抬臂行走，伐木和施工先收工具再发力。卸货位有独立货工，在实车进入停靠位后弯腰伸手，收到交付回执后更新粮袋和报酬。GTX 1660 SUPER 的正常时速本地对局在第 3 秒显示授权卸货动作，行军采到 193 帧，工队沿路前进 0.557 场景单位，回退和浮空均为 0。暂停、续行和地图跳转通过。短片按实际授权视图重放割粮、行军、护送、过桥及装卸。 [实机采样](../../../artifacts/three_banners/visual-polish/movement-release.log) · [动作短片](../../../artifacts/three_banners/visual-polish/unit-and-freight.mp4)

首图加入渡口信号栈、集镇过秤公仓、林场分料架和烽台北坡板岩工面。集镇货场沿石巷通公仓，林场工队在分料架旁作业，梯田两支水渠沿不同高度布置。河渡的单线石路、烽台的宽石路及脊地通车后的碎石路使用各自的道面。55 个运行模型已由 Blender 导入 Godot。 [指挥地图](../../../artifacts/three_banners/visual-polish/frontier.png) · [河渡近景](../../../artifacts/three_banners/visual-polish/map-ferry.png) · [集镇近景](../../../artifacts/three_banners/visual-polish/map-market.png)

整季加速回归在首张粮单第 301 秒实卸后暂停，由 Godot 发出第 304 秒受理的返仓改令。真实报酬入仓，后续常设发车实交并取得经营牌。同档进入第二季后保留车货，客户端以权威季节视图确认换季。 [整季记录](../../../artifacts/three_banners/visual-polish/season-checkpoint.log)

## 2026-12-10 跨季指挥承诺与试玩回执

从全远程存档第 6527 秒复跑灯会的实际调运计划，只将回程第二段的反向写法 `T-L` 还原成地图编号 `L-T`。原版在第 6528 秒拒绝，校正后的原草案通过并安装该回路。分支回放核对 461 批输入与 1495 条事实。等价线路重复提交的定向测试只保留原调运安排。 [原草案和分支](../../../artifacts/three_banners/commander-commitments/archived-commitment-control.json)

马帮第四季第 6934 秒的现有脊地运单可在第 7316 秒无路费实卸，距截止还有 60 秒。对照保留原线路和其他阵营命令，按预计时刻卸下两粮。原局改回河渡早 60 秒完成。对照分支按各自的事实编号重放，旧战报的引用留在原档。指挥视图在战役结束后继续给出当季运输和工程机会，并列出现有运单的实际可行性。RTS 与 CLI 198 项回归通过。 [对照与回放](../../../artifacts/three_banners/commander-commitments/archived-commitment-control.json) · [回归记录](../../../artifacts/three_banners/commander-commitments/rts-cli-final.log)

`playtest-report` 从正常 Godot 存档提取玩家控制期间的实交、同时执行的队伍任务、受阻、手动调运和季结回执。在定向桌面验收存档中提取出灯会第 1019 秒经烽台的首交，回执 30。同一秒先结算玩家的两支队伍命令再交回指挥时，记录仍按当时的玩家归属统计并行任务和装卸。首轮真人观察使用同一批正式收据。 [试玩操作和记录表](playtest.md) · [桌面验收存档提取样例](../../../artifacts/three_banners/commander-commitments/playtest-workflow-smoke.json)

### 赛季自动对局和续局验收

第 18.3 节的统计以结算后的世界秒计数，每辆车记录装载、排队、通行、空等和卸粮，每支工队记录作业、转场和等待。按季汇总实际首交、两车时间、占领、合同、开工和采用等回执。20 个相同种子各跑 GDD 的共享车道和双车道，共 40 场可复跑季结。种子 73 的授牌方由石工社变为马帮。两局各实交四单，脊地均获采用。原配置六季长跑共 284 批输入、2210 条事实复跑一致，脊地与会车台分别在第 2005 秒和第 11641 秒从真实运单取得采用回执。 [车道对照](../../../artifacts/three_banners/commander-commitments/balance-paired.json) · [六季规则对局](../../../artifacts/three_banners/commander-commitments/balance-growth.json)

同一批 20 个种子用原始资产和两种轮换方式各跑一次，60 场均可复播。起始营库、前沿木料和车中预载粮随资产一起移动。地图、出生点、策略分配和优先位按种子保持一致。两种轮换分别改变 4 场和 6 场授牌归属。 [起始资产对照](../../../artifacts/three_banners/commander-commitments/balance-assets.json)

按发布清单复核守渡、修路、买路三类胜局。每个配对从同一时间线分支，省去指定命令，其余命令照原记录提交。环境变化后，部分命令由规则退回。 [三场原局和对照回执](../../../artifacts/three_banners/commander-commitments/strategy-control.json)

| 战略 | 实际过程和季结 | 对照分支 |
| --- | --- | --- |
| 守住河渡，种子 31 | 马帮在第 241 秒占领，三单均经河渡实交并获牌 | 省去马帮两次派兵驻河渡，马帮实交降为一单，该季无人获牌 |
| 付费借路，种子 37 | 灯会第 1501 秒按路条付一木，原车第 1561 秒完成第二单，末单先于石工社并获牌 | 省去卖方签署，灯会实交降为一单，石工社获牌 |
| 修成替代路，种子 73 | 石工社第 2005 秒经脊地完成第二单，获得采用回执及季牌 | 省去脊地施工，石工社实交降为一单，该季无人获牌 |

三位远程指挥从第 6480 秒起继续接手同一档的第四至第六季，99 条模型命令得到受理，11 单实际交付，其中 7 单经脊地。三次独立实载排队为 3 秒、53 秒和 19 秒。会车台立题要求达到 120 秒的独立实载排队，本段没有产生相应事实。六季合计 886 批输入、2767 条事实已复跑。 [真实远程续局](../../../artifacts/three_banners/commander-commitments/resumed-73.json)

同配置的连续全远程冷开局以 12 倍速跑完六季，27 笔实交和两笔一木路费均有回执。灯会首季从河渡改用修通的烽台，第 1650 秒实交原单，并于第三季以两牌两入口完成战役。第四季灯会付费通过河渡，第 6916 秒实交。第六季石工社付费通过烽台，第 11324 秒实交。仅两条长等待与逾期压力记录，均指向同一订单，脊地立题要求的两张独立运单未出现。存档 985 批输入及 3148 条事实复跑一致。 [连续全远程战役](../../../artifacts/three_banners/commander-commitments/cold-73.json)

工程完工后，指挥规划会收到上轮真实回执以及最新工程状态。定向用例覆盖继续对完工工程出资、运木和提议合作的筛除，以及普通调运仍可结算。第 7445 秒复跑灯会模型，实装上下文包含上轮拒绝回执 1677 和已开放的烽台。本次真实回包没有再提交这项工程命令。分支的 532 批输入、1681 条事实复跑一致。 [工程规划复验](../../../artifacts/three_banners/commander-commitments/funding-receipt-probe.json)

最终 RTS 与 CLI 回归共 200 项通过，Godot 工程导入和脚本检查通过。 [Python 回归](../../../artifacts/three_banners/commander-commitments/verified-rts-cli.log) · [Godot 工程检查](../../../artifacts/three_banners/commander-commitments/godot-project-check.log)

## 2026-12-10 工程通车交接和车队选中响应

工程页把待建道路画成虚线，通车回执用实线标明实际开放或扩容的路段。第一季完工的工程在下一季暂停开场保有回执与指定出入口的常设调运报价。Godot 从封关、查阅原始议题、实地施工一直操作到第 1543 秒完成脊地首交。从已采用脊地的原档续季，交接页查到完工路线及明确的去回程，后续会车台第 3121 秒完工，发生真实对向交会并在第 3361 秒实卸。副本撤去会车台时，同一辆车晚 120 秒返仓。 [建路实交](../../../artifacts/three_banners/growth-handoff/ridge-fast.json) · [续局与返仓对照](../../../artifacts/three_banners/growth-handoff/handoff-traffic.json)

通车投影兼容已有存档。原本道路数组为空的烽台回执现在能标出 T–C。会车台的公共议题仍明确涉及两份运单，原始回执按角色所见展开，公开纪事沿用同样的权限。真实 Story 探针从公开议题生成纪事，51 批输入、160 条事实复跑一致。 [旧档投影](../../../artifacts/three_banners/growth-handoff/after-handoff-evidence.json) · [远程 Story](../../../artifacts/three_banners/growth-handoff/story-sightline.json)

首次选中粮车曾同步生成整面中文按钮和段落。控件在挂上界面前写字会使用系统回退字体，另有整组左侧队伍按钮被重建。现让控件先继承游戏中文字体，选择和队伍状态变化时更新原有列表项。在 GTX 1660 SUPER 上复跑三个同存档样本，开场马帮粮车点选从 1376 毫秒降到 4.6 毫秒，河渡灯会粮车从 3443 降到 18.5 毫秒，烽台石工社粮车从 4321 降到 23.9 毫秒。该数字计点击直到命令面板刷新完成的同步耗时。 [修复前采样](../../../artifacts/three_banners/growth-handoff/selection-before.json) · [修复后采样](../../../artifacts/three_banners/growth-handoff/selection-after.json)

正常桌面入口检查选车前后保留同一批队伍按钮，随后完成返仓改令、常设实交、季牌和原档续季。55 件 GLB 的导入及图形脚本检查通过，RTS 和 CLI 共 200 项通过。 [整季复验](../../../artifacts/three_banners/growth-handoff/season-ui-final.log) · [Godot 工程检查](../../../artifacts/three_banners/growth-handoff/godot-check-final.log) · [Python 回归](../../../artifacts/three_banners/growth-handoff/rts-cli.log)

## 2026-12-10 保留载货再接单与前哨调运

第 420 秒交给真实模型的续局跑完六季，共 26 次实交。脊地由马帮第 3180 秒采用，随后三方累计经脊地实交 14 次，其中石工社 6 次、马帮 5 次、灯会 3 次。三份不同载货订单在 R–C 分别等了 99、42、61 秒，均短于会车台要求的 120 秒。另两个全远程冷开局完成 27 和 23 次实交，主要用修复的烽台和既有河渡。两个冷开局均没有形成脊地议题。 [六季远程续局](../../../artifacts/three_banners/growth-handoff/pressure-73.json) · [种子 43](../../../artifacts/three_banners/growth-handoff/cold-43.json) · [种子 55](../../../artifacts/three_banners/growth-handoff/cold-55.json)

初轮河渡逾期后，原先两个指挥反复提出从关口发车、回营地循环的常设指令。新视图显示原车实载货、下一次市场评估和可接单时刻，并给出从当前位置交一单的有效草案。冷却或邀单窗口放开时可以按现有规划间隔重算。第 901 秒的真实模型分支用石工社原来留在河渡的两粮，沿 W–F、W–T、T–C 于第 1382 秒完成第 3 单。第 787 秒的另一次模型输出仍尝试从 F 发车后返 S，适配层留下拒绝原因，只提交合法的工地命令。 [载货实交](../../../artifacts/three_banners/stocked-circuits/stone-901.json) · [冷却中的复跑](../../../artifacts/three_banners/stocked-circuits/stone-787-screened.json)

已备粮的本方前哨可看到货车去取货、送镇和返回同一仓点的报价。规则对照使用完整的报价草案，从实物前哨连续周转两单，另一方的视图取不到该仓的经营报价。真实模型试验用实际守关、载木、粮车运粮及施工建立河渡前哨。模型第 542 秒选择先做单次交付，粮车用前哨现有粮装车，第 783 秒实卸两粮。 [实仓与模型回执](../../../artifacts/three_banners/stocked-circuits/forward-retry.json)

同一第 420 秒前缀的新版连续复跑已到第二季。首季快照固化了 170 批输入和 570 条事实。原局首季受理入口拒绝了十次源仓与返仓不匹配的常设草案。本次模型提出两次同类草案，均在适配层止住。本次首季实际交付四单，脊地第 1612 秒开通。两次独立调用的模型行动有差异，保留各自原始输入和收据。RTS 与 CLI 201 项通过。 [首季复跑](../../../artifacts/three_banners/stocked-circuits/first-season.json) · [最终回归](../../../artifacts/three_banners/stocked-circuits/verified-rts-cli.log)

这场续局已完成六季。共 26 次实交，脊地第 2760 秒由石工社首单采用，承担其中 11 次。R–C 未记录实载排队，没有形成会车台议题。全局复跑核对 1037 批输入、3075 条事实。 [六季续局](../../../artifacts/three_banners/stocked-circuits/pressure-rerun.json)

## 2026-12-10 行进中选车和无窗口运行

指挥页和集镇页按当前选择、当地道路、相关订单和路条更新。远处施工进度、未显示的关口补给预测不会重建当前按钮。正文由 Godot 原生换行，避免对每段中文先做一次手动排版。正常点选继续显示最新的载粮、排队与入镇报价。

三段实际对局回放各取 30 次状态更新，面板重建合计由 90 次降到 2 次。在 GTX 1660 SUPER 上，标准开局、河渡在途和烽台在途的点选同步耗时分别从 4.7、20.1、24.0 毫秒降到 3.6、16.2、19.8 毫秒。这组数据计入输入处理和面板同步更新。最终无窗口复跑同样只重建 2 次。 [原版采样](../../../artifacts/three_banners/selection-responsiveness/before.json) · [硬件采样](../../../artifacts/three_banners/selection-responsiveness/gpu.json) · [无窗口复跑](../../../artifacts/three_banners/selection-responsiveness/headless-final.json)

桌面对局回归实际从地图、左侧列表点选粮车，核对施工进度更新时保留原控件，并检查附近排队、车上粮数和集镇库存有变时立即刷新。 [桌面对局](../../../artifacts/three_banners/selection-responsiveness/season-final.log)

## 2026-12-10 河渡强守整季验收

守备页按本方仓粮、工队状态和道路估算补给。正在生产的工队可以转送一粮再回工地，复工后接续之前的剩余工时。授权投影在林场同样成立。对手看不到这份补给报价。 [补给视图契约](rts-state-contract.md#守备补给视图) · [林场与护送回归](../../../artifacts/three_banners/river-season/focused-final.log)

Godot 在同场与两名标准规则指挥竞争。预载车与守备第 1 秒编组出营，第 121 秒抵达河渡拆队，守备第 243 秒建旗。粮车第 301 和 1352 秒实卸各两粮，每趟把一木报酬带回马帮营。两支工队轮流生产和补给，共现场交割六粮，守备整季吃足八餐。营仓从六粮四木变为十粮五木，马帮保住河渡的实际营业线路并获牌。自动运行只加快时钟和在下单点暂停。原局的 80 批输入和 414 条事实均可复跑。 [整季账目与回执](../../../artifacts/three_banners/river-season/verified.json)

从同一存档分支撤去第一趟补给，其余已记录命令照原提交。第 721 秒出现缺餐，河渡进入空岗，原先受限的石工社取得通行。原局在同秒成功扣粮并继续守关。 [移除首趟补给的对照](../../../artifacts/three_banners/river-season/verified-without-relief.sqlite3)

本轮 RTS 与 CLI 204 项回归通过。同一版本复验场景 C，灯会在断粮退守后取得实物补给、签约付木并交付第二单。 [回归记录](../../../artifacts/three_banners/river-season/rts-cli.log) · [重整对局](../../../artifacts/three_banners/river-season/recovery-regression.json)

## 2026-12-10 空仓补给与常设装车

六季远程记录中，马帮唯一工队曾被派去集镇的己方空账仓提粮，其后也在空营仓重复待货。常设粮车停在营地。现在指挥可从该状态得到引用原调运指令的复工草案。提交时若新的实物调运能补足原源仓，已过时的复工草案失效。常设车同时显示装载量加保底所需的总粮，以及现有生产持续时的预计备粮时间。这里使用本方账仓和已落实的到货，集镇公粮仍独立。 [状态契约](rts-state-contract.md) · [定向测试](../../../artifacts/three_banners/supply-recovery/focused-final.log)

同一远程存档第 9137 秒的成对单轮探针中，旧版收到驻守令，营仓和粮车持续缺粮。新版收到复工令，第 9225 秒接续产出原工期的两粮，原车在第 10006 秒经脊地实交。集镇空账仓的另一条真实分支在第 7038 秒改令回营，第 7365 秒生产，第 8146 秒经同一原常设路线交粮。两个新版分支的存档均可复跑。 [旧版请求](../../../artifacts/three_banners/supply-recovery/baseline.json) · [营仓复工](../../../artifacts/three_banners/supply-recovery/revised.json) · [集镇工队撤回](../../../artifacts/three_banners/supply-recovery/town.json)

首次加入复工草案的三方远程竞争续局中，马帮恢复了生产，但多次为守备改派唯一工队，第五、六季仍为零交付。从该局第 9385 秒同一快照接入装车量加保底的报价，马帮第 9445 秒用现有粮接下一趟订单，第 9560 秒获准改道，第 9985 秒经河渡实交两粮。第五季马帮一单，石工社和灯会各两单，石工社获牌。该版本分支通过 875 批输入和 2636 条事实复跑。这两场是同一段前缀出发的独立真实模型样本。 [仅复工草案续局](../../../artifacts/three_banners/supply-recovery/competitive-resume.json) · [装车门槛续局](../../../artifacts/three_banners/supply-recovery/reserve-aware.json)

RTS 与 CLI 207 项通过。带完整备粮视图的版本从原规则开局第 420 秒交接后连续运行，三位远程指挥已在第 847 秒以前完成两次实交。第 1178 秒快照通过 85 批输入和 296 条事实复跑。 [回归记录](../../../artifacts/three_banners/supply-recovery/rts-cli.log) · [连续复跑开局](../../../artifacts/three_banners/supply-recovery/growth-opening.json)

## 2026-12-10 常设粮车待发提示

常设调运预览、停在源仓的待发车和阵营指挥使用同一装车门槛。Godot 无窗口实局从河渡前哨交付两单后，指挥和集镇面板均显示仓粮 2 / 4、还差 2、待装 2、保底 2。预览也显示已带齐两粮的车可以使用自己的货，并能显示旧版服务的仓粮和待装量。对手能看见车辆时仍只获得公开队伍数据。9 项定向规则和 207 项 RTS、CLI 回归通过。 [河渡前哨实局](../../../artifacts/three_banners/loading-view/forward-depot-final.log) · [定向回归](../../../artifacts/three_banners/loading-view/focused.log) · [RTS 与 CLI](../../../artifacts/three_banners/loading-view/rts-cli.log)

共享备粮视图接入真实模型后，来自第 9137 秒的同一空仓分支显示待装两粮、保底两粮和缺额四粮。模型受理复工后，首批粮第 9225 秒入仓，两粮于第 10006 秒实卸。734 批输入和 2328 条事实通过回放。 [真实模型分支](../../../artifacts/three_banners/supply-recovery/shared-loading.json)

原第 420 秒交接的三方远程续局在第 1855 秒开通脊地，第二季第 2757 秒首次通过实交采用。第一、二季各实交五单。到第三季第 5311 秒的只读快照中，369 批输入和 1193 条事实复跑一致。 [三方远程续局](../../../artifacts/three_banners/supply-recovery/growth-verified-adoption.json)

## 2026-12-10 同一场远程续局采用两轮工程

种子 73 从开局规则存档第 420 秒交给三名远程指挥及世界职能。本档在交接前有一条合格封路证据，第二条在第 421 秒结算。Director 第 452 秒立题，God 第 479 秒批准。石工社与灯会投入三木，第 1855 秒开通脊地，石工社第 2757 秒经新路实交并采用。

脊地的两辆实载车分别为灯会第 22 单、马帮第 24 单，各在第 8511 和 9301 秒达到 120 秒等待。Director 第 9329 秒引用两笔运单立题，God 第 9354 秒批准。灯会与石工社各运一木出资，灯会工队第 10198 秒建成会车台。第 10318 秒灯会返程车与石工社去程车交会，第 10498 秒石工社实卸两粮，系统登记第二次采用。固定交会前的同一世界状态，只保持共享车道，灯会返程从第 10498 秒推迟到第 10618 秒。 [两轮采用与单车道对照](../../../artifacts/three_banners/supply-recovery/two-growth-cycles.json)

六季打完实交 24 单，灯会取得两牌两口完成战役。接手后全部生效的阵营指令均可追到模型计划。937 批输入和 2954 条事实通过正式回放。当前规则版按同组种子复跑 500 局，马帮 197 局、灯会 238 局、石工社 63 局获牌，另有 2 局无人获牌。石工社仍在三种分配策略下均有胜局，继续校准其前期运力。 [完整远程对局](../../../artifacts/three_banners/supply-recovery/growth-resume.json) · [现版规则平衡](../../../artifacts/three_banners/balance-current-build/baseline.json)

## 2026-12-10 断粮撤退后重整

无窗口 Godot 对局里，灯会守备第 721 秒断粮退守。载粮工队第 909 秒错过交接，玩家从队伍面板指挥原货回营，第 1280 秒一粮实到账仓。守备在营地装粮并重新部署，粮车同时以首单报酬采购路条，第 1545 秒实际交第二单。移去路条的同档对照拒绝申领，原三粮留在营地。38 批输入、180 条事实通过回放。 [客户端操作与对照](../../../artifacts/three_banners/missed-relief/desktop.json)

从真实远程续局第 7980 秒的同一状态使用新增回仓草案，灯会指挥第 7981 秒替换原任务，一粮第 8161 秒入仓。原记录实际入仓在第 8573 秒。受控回归另证明接收守备重新赶往原交接点时保留在等的那一粮，并以原任务完成交割。5 项定向和 209 项 RTS、CLI 回归通过。 [真实回包及回放](../../../artifacts/three_banners/missed-relief/remote.json) · [定向回归](../../../artifacts/three_banners/missed-relief/focused-verified.log) · [RTS 与 CLI 回归](../../../artifacts/three_banners/missed-relief/rts-cli.log)

## 2026-12-10 河渡的实际多队调度

Godot 从标准开局接管灯会，两方继续由正式规则指挥。地图标出可见马帮守备预计第 121 秒抵达河渡。玩家途中按 S 让粮车在下一站停靠，用地图预览让护送队抵达后驻守。原车第 241 秒留在渡头，仍带两粮和第 2 单，护送队同秒参加争夺。工队训练完第二支守备后回营产粮，援军在第 481 秒逼退马帮，第 601 秒灯会升旗。第 2 单因交通窗口不足在第 721 秒过期，原粮留车。玩家在下一次市场窗口用这批粮接第 4 单，第 1143 秒实卸。 [无窗口实局及回放](../../../artifacts/three_banners/frontline-orders/desktop.json)

同一第 183 秒存档仅改变第二支守备的部署目标，改去烽台。到第 486 秒，河渡和烽台都仍在争夺，河渡粮车保留原单和实粮。主局与对照分别复跑 39 批输入、219 条事实和 16 批输入、82 条事实。真实远程马帮从另一段受控留车存档执行恢复指令，第 425 秒完成原第 1 单。定向检查另覆盖途中取消停靠、旧档复跑及到期保留常设调运。 [实际部署对照](../../../artifacts/three_banners/frontline-orders/desktop.json) · [真实指挥恢复](../../../artifacts/three_banners/frontline-orders/remote.json) · [定向用例](../../../artifacts/three_banners/frontline-orders/focused.log)

发令前的调度预览会把预计卸完与货单截止并排显示，并在这一路赶不上时标明。用于比较的第 486 秒，渡口已解围，但对手车仍占着共享车道。虚拟显示器对局同时验证河渡留车的实际站位、错过原单预警和后续实交。同组 10 项 RTS 定向回归通过。 [河渡画面](../../../artifacts/three_banners/frontline-orders/frontline-final-held-at-ferry.png) · [渲染对局](../../../artifacts/three_banners/frontline-orders/desktop-final.json) · [定向回归](../../../artifacts/three_banners/frontline-orders/regression.log)

## 第 20 章规则用例对照

| 用例 | 现有依据 | 待补原场景 |
| --- | --- | --- |
| T01 生产 | 两队同时申请最后一批林木，仅一队保留原批次。该队换岗产粮后返回，以剩余工时完成原木批 | 真人判断有限木料的优先级 |
| T02 资源预留 | 同地前哨与路条争料。营地兼公共账仓时，造车与交换互换先后均只锁一笔，失败回滚，取消返还原木批 | 真人从仓账和合同解释回滚 |
| T03 移动 | 护送组与对向守备在普通边同时通过，同向工队等候。两车从渡口两端同拍入段，仅一车占位，另一车在前车离段的同秒进入 | 真人从地图分辨排队与封路 |
| T04 阻塞 | 图形局验证关口争夺与结构性中断。真实在途车停驶、复通、按原秒记入段。节点上的灯会粮车改走烽台实交，原线对照到期并保留两粮 | 真人从地图诊断中断和作出调度 |
| T05 运输 | 真实装粮、卸粮、报酬、留镇、指定回程、常设调运以及返仓账目。测试覆盖实载改道、前哨满库周转、封存后恢复、无单预装、现场交接与经仓中转 | 真人在未知对手路权下做同样的判断 |
| T06 订单 | 邀单解除首秒的正式预览、首车从暂停排队到实交、双方同时接单、重送去重、末秒实卸。另一车在截止秒才到，原粮留车、订单关闭、报酬未结算 | 真人解释地图里的失单和逾期 |
| T07 争夺 | 平手、增援、一分钟压制与占领时长。图上未修烽台的同兵力相持，实修且有守军时守方迫退对手，修完空岗时两名争夺者仍相持 | 真人使用工程、驻守和补给争点 |
| T08 补给 | 同拍到粮与晚一秒到粮的对照。两支不同饭点的守备共用最后一粮，预测和实际扣减都只供一队，补给预测按阵营授权 | 真人是否按预计缺粮时刻提前安排接济 |
| T09 断粮 | 现场缺餐、退出势力与实物接济。场景 C 在同一桌面对局完成退守、原粮回仓、营地补粮及再次驻守。接收守备重新赴约时原交接仍可完成 | 真人解释退守和再次部署的时机 |
| T10 协议 | 桌面约定方向和车辆，卖方更改期限后买方按新版本签署。实物托管和首过结算已复验。首尾相接的续约支持次季实交 | 实局中用多期续约维持多趟回程 |
| T11 违约与到期 | 卖方撤约赔付、入段半开区间、到期后在途交割。图形局查争夺回执，在途车照常走完，返程车等复通后依原约入段，费用只结算一次 | 真人从状态与凭证说明争夺、到期和违约的后果 |
| T12 工程 | 两次实际长等待或两张载粮订单在同一受限路段逾期均能触发脊地。种子 73 的规则对局采用两轮工程，原地切回单车道使交会后的粮单逾期。Godot 和真实远程标准局均已验证烽台现场运料、出资、施工和通车后实交 | 在更多自由远程对局中观察压力诱发的共同出资、脊地与会车台采用 |
| T13 权限 | 命令版本、队伍归属、对手库存边界及不公开成交回执 | 完整历史链上的跨阵营观察回归 |
| T14 命令冲突 | 幂等键、接管前排队指令、替换前置检查和物资回滚。回放在途分支重现按版本拒绝与重新提交 | 桌面提示与真实模型迟到计划复验 |
| T15 存档恢复 | Godot 在季界退出并接回原阵营，保存了在途粮车、排队、施工、军粮、谈判和托管。真实远程档通过重复回放分支并接入正式第三季，历史改令、运单及 1365 条事实可核对 | 后续结算版本发布时再做旧档矩阵验证 |
| T16 赛季结算 | 并列、交付先后、资格的规则回归。两单实交有续约、到期以及五秒空档三个可复跑分支。真实远程同一赛局第二季实交 2、1、2，灯会依最后实交时间获牌 | 真人用季结界面解释胜负 |
| T17 接管 | 三位远程指挥在途时经 Godot 选择阵营，暂停拒绝旧回包，交回后新代次接续。原粮车完成同一段通行，存档可复跑 | 真人理解接管后的任务来源和控制状态 |
| T18 换季 | 首季桌面交接覆盖到期单、在途车、口粮、谈判和邀单。第四季同一存档保留已修烽台、已采用脊地、146/180 秒的会车台、有效路条和镇中载粮车。第五季续工并经原脊地实交，连续与恢复档一致 | 生产发布版迁移与真人完整战役验证 |

## 第 20 章场景验收

| 场景 | 现有证据 | 待验收条件 |
| --- | --- | --- |
| A 河渡强守 | 同一无窗口桌面对局通过编组、分队升旗、两趟实交和回仓、六趟现场补给、季末获牌。原档与撤去首趟补给的分支均可复跑 | 真人同时使用护送、守关与补给，并解释季末线路 |
| B 封路后建替代路 | 图形局从标准开局完成封关、两张运单受阻、脊地首季实交。续读同局后有两笔真实排队、会车台合资和对向交会实交。缺施工的对照档分别失去首季的送达机会和两分钟返程收益。另有规则指挥与真实 Director、God 的混合局连续采用两项工程 | 真人从受阻原始记录决定何时筹料、施工及安排第二趟运输 |
| C 断供后重整 | 图形实局完成灯会断粮退守、工队运回实物、以首单报酬买路、第二车实交及返回驻地。相同开局分支撤去路条后，实单申领被拒且原三粮保留 | 真人连续操作并解释两方的补给、路权和损益 |
| D 三方自主管理 | 全远程冷开局连续六季，实际修复烽台、从受阻改道并交粮、两笔路费实付和交割。种子 73 从第 420 秒规则档交接后，三方远程指挥在同一连续对局完成战役，两个独立议题均由实交采用。受控样局验收超时旧回包 | 完整冷开局中两轮工程同时自然触发的追加样本 |
| E 季界存档 | 桌面在季末关闭并冷启动同一存档，保持原指挥阵营。队列、施工、军粮及两笔托管实际结算，原提案可继续还价，次季邀单经新开烽台交付。重开与连续运行的状态及回执一致 | 后续结算版本发布时复跑旧档和较长战报 |

一场首图试玩可用真实订单、现有道具和对手策略开始。发布规则按 GDD 的真人条件要求招募 8 名未读策划的玩家，记录整季、失利恢复与复玩。当前尚无这批真人数据。
