# 《夜路三旗》首轮试玩记录

准备 8 个独立的首季存档，为每位试玩者使用一个代号。三人从马帮开局、三人从灯会开局、两人从石工社开局，三种营地交错排场。第二场沿用各自的阵营、初始条件和正常游戏速度。玩家看完季结后，先让他自行决定继续、重开或离开，并登记当时的选择。随后受邀参加的第二场另记。把游戏入口和分配的阵营给试玩者，观察者保留本页和验收表。

## 开局及保存

发给玩家的是解压后可直接运行的 Linux 桌面包。普通开局用本地规则，地图和计分在菜单选择。观察者记录首局原话，特别是玩家在没有提示时能否认出本方车、载货和封关原因；熟悉规则后再要求玩家读一次实际工程的起因，或说明为什么本局没有立题。自动模拟结果与这八人的表现分别统计。

以下以 P01 的首场为例。从仓库根目录启动，在游戏里选分配的阵营。开始观察时记实际时间，季末让玩家自行查看账本、地图和回执，记结束时间后正常关窗。重开同一路径可接回原局。

```sh
mkdir -p artifacts/three_banners/playtest/P01
scripts/three-banners play --world three_banners --scoring assurance --db artifacts/three_banners/playtest/P01/first.sqlite
scripts/three-banners playtest-report --db artifacts/three_banners/playtest/P01/first.sqlite \
    --faction mabang --output artifacts/three_banners/playtest/P01/first.json
```

第二场用 `replay.sqlite` 和 `replay.json`。灯会用 `--faction lantern`，石工社用 `--faction stone`。每场保留 SQLite，可用回放对照报告中的收据编号。[GDD 真人试玩门槛](faction-sandbox.md#203-真人试玩与发布检查)

## 每场记录

| 观察项 | 记录方式 |
| --- | --- |
| 首次实交 | `first_delivery` 给接管后实际卸粮的世界秒、入口与收据 |
| 地图、规则与保通 | `map_id` 和 `scoring` 标识该档的对照组。`assurances` 逐笔给出接管期间可见的提议、签署、履约、赔木或退押及其收据 |
| 首次并行指挥 | `first_parallel_jobs` 给两支或以上队伍同时执行玩家命令的秒数及各自指令回执 |
| 对手造成的调整 | 在 `interruptions`、`player_orders` 中核对受阻和玩家的响应。观察者记玩家当时看见的变化、采用的应对和对应收据 |
| 季末读图 | 让玩家指出一次受阻的原因，说明获牌或失利原因。记是否独立完成及讲解所点开的地图位置或回执，账本以 `season_result` 为准 |
| 手工调度 | 根据 `shipments` 中的车和交付秒，将 `manual_cargo_actions` 与 `manual_return_actions` 的已生效动作归到相邻运次，记重复工作及主动接手处理的异常 |
| 复玩行为 | 记是否开始第二场，从两份 `player_orders` 引用实际不同的动作。写清生产、路权或军粮投入改在哪里，区别计划与已经执行的调整 |

从两趟实交之间选一个发生对手反制的窗口，把守备、粮车和工队的动作放在同一张时间线上。记录玩家看到对手动向时哪支队伍已在执行、哪条线要保、改变了什么、代价付在库存、工时还是下一单。第一次和复玩沿用同一开局，在时间线上对照玩家自己做出的变化。自动对局中的守渡、买路和建路胜局取自不同种子，分别支撑机制验收。这里观察同一开局的人类玩家是否能形成不同的部署和应对。

世界秒记录模拟时序。实际用时由观察者记录，包含暂停和读图。回放中的 `player` 表示桌面控制权。统计表只纳入有真实试玩观察记录的场次。首场是否读过 GDD、是否有人操作提示或代为操作由观察者登记。

用同一张地图、同一初始布置和两个独立规则存档做对照。一半先体验「仅计自运」，另一半先体验「自运与保通」。两次都让玩家自行决定放谁过去。记录他在按下命令前看了哪辆车、以为谁会得到什么、最后哪方送到了货；空车过桥、己方失单、外方改口卸粮分别核对。试玩者自发想试的另一种部署单独记原话，以及他是否真的重开去做。[首局分支与计分](faction-sandbox.md#night-crossing)

## 河谷战役

在选图页选择「河谷战役」，让玩家自行选择经营、守地或营造。记录第一次读到主防地、首个可用工地和外方使用凭证的时刻。希望守地的玩家可从双岗查看接济是否实际用餐；希望营造的玩家可从工务回执逐一确认受益阵营。季末记录玩家用哪一条证据解释所得或所失的荣誉。 [河谷战役真人门槛](river-valley-campaign.md#七交给实现者的工作单)

从普通桌面入口单独建档并生成首场记录。

```sh
mkdir -p artifacts/three_banners/playtest/P01
scripts/three-banners play --map three_banners --scoring valley --db artifacts/three_banners/playtest/P01/valley-first.sqlite
scripts/three-banners playtest-report --db artifacts/three_banners/playtest/P01/valley-first.sqlite \
    --faction mabang --repeat-context first_run --output artifacts/three_banners/playtest/P01/valley-first.json
```

`valley.first_pair_progress` 记录双岗首次实际计时，`first_foreign_use` 记录首次外方终端用途，`season_honors` 给出季末荣誉和对应回执。`player_controlled_at_close` 说明季末由谁掌握指挥权。`orders_after_pressure` 按改令所替换的原命令核对受影响的路线、地点或队伍。观察者另记玩家是否看见这一变化，以及为什么改变计划。第二场由观察者填写 `--repeat-context self_initiated` 或 `--repeat-context invited`。

## 汇总

每行填一个参与代号。记录首场及复玩两份回执报告，并把真人观察记到对应代号下。

| 代号 | 阵营 | 首场分钟 | 首场独立完成并解读受阻、终局 | 复玩实际改变的动作及收据 | 观察记录 |
| --- | --- | --- | --- | --- | --- |
| P01–P08 各填一行 | 马帮、灯会或石工社 | 实际用时 | 是或否 | 生产、路权、军粮 | 首场后自愿继续／重开／离开；受邀复玩另记 |

首轮对照 GDD 的建议门槛，核对是否有至少 6 人独立完成并解读受阻和终局、至少 5 人真正改变复玩中的策略。附上同一辆车反复手工处理的证据，以及新路、签约或补粮减轻的具体负担。

## 逐次记录玩家看见的选择

观察员用同一份存档记录现实经过秒与游戏秒。现实时间从玩家接手开始，包括思考、主动等待和战术暂停，扣去离席或设备故障。每次记下新情况的可见回执、受影响对象、当时可行的不同做法、玩家实际识别的做法及原话。一个触发回执下，同一对象连续开面板、看报价、确认，合为一项。下列 JSON 是东口检查点的**示例填法**，没有使用真人数据。

```json
{
  "map_id": "three_banners_tea_pass",
  "season": 1,
  "faction": "mabang",
  "duration_seconds": 45,
  "decisions": [{
    "elapsed": 12, "world_second": 397, "trigger_receipt": 29,
    "subject": "mabang:wagon:1",
    "options": ["保持原令", "改走东口"],
    "recognized": ["保持原令", "改走东口"],
    "chosen": "保持原令", "assisted": false,
    "note": "我知道能绕，想先等西渡。"
  }]
}
```

`recognized` 填写观察到的选项名称；无法判断填 `null`，确认当时一个也没辨认出填空数组。没有决定时 `chosen` 填 `null`，需要提示才决定则 `assisted` 填 `true`。观察表与存档放在同一试玩者目录，传入原有报告命令。

```sh
scripts/three-banners playtest-report --db first.sqlite --faction mabang --season 1 \
  --observations observations.json --output first-report.json
```

报告的 `observation` 核对回执的赛季、可见性、发生时刻和接管状态，拒绝同一回执和对象的重复登记。保留全局逐项记录，同时单算前 600 个现实秒的机会数、选项宽度、识别至少两项的次数、识别未知数、独立及获助决定数、首次机会时刻、含首尾的最长空档。观察时间不足十分钟时，`remaining_to_20_observed` 填空。观察员记录的选项是否真的改变结果，须另用同源存档分支验证；这里的机会数是观察计数，不能直接当作有效决策密度已经达标的凭证。

云岫茶关十分钟切片另备八个独立代号和每人一份同开局复玩备份。西渡和东口各四人，均从马帮接手，普通三阵营整季测试另计。生成器对每份初始存档先重放再检查接管与暂停。资料包内分别附中立的玩家说明和观察员分配表。玩家独立指出两种做法、作出决定，并正确解释一项可核对后果才计通过，目标为 6/8 人。当前实测人数为零。[首场与复玩材料](../../../artifacts/three_banners/tea-fair/eight-players.zip) · [材料生成器](../../../scripts/prepare_three_banners_tea_playtest.py)

桌面回归可复用这套初始存档。解压后从库根目录运行下列命令，程序先复制指定存档，再在独立 Xvfb 窗口打开副本，走真实界面并按正常速度操作十分钟。按两份 JSON 中的鼠标选货记录与各自的 SQLite 回放逐笔核对，结果写入同目录的 `results.json`。桌面自动操作的场次不计入真人分母。

```sh
scripts/three-banners check-tea-session P01/first.sqlite desktop-run/west
scripts/three-banners check-tea-session P02/first.sqlite desktop-run/east
python scripts/check_three_banners_tea_fair.py --desktop desktop-run
```
