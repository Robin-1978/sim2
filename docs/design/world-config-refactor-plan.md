# 世界配置重构总方案

Status: **IMPLEMENTED**
Last updated: 2026-12-02

本文把包契约、文件结构、具名角色、岗位/合同、LLM 决策语义和迁移顺序整合成一份可执行方案。包契约的细节见 [world-package-architecture.md](world-package-architecture.md)，行为与验证基线见 [social-authority-loop-goal.md](social-authority-loop-goal.md)。

## 0. 一句话

把世界包从“按引擎 target 切的 45 个 YAML”收敛成“按领域切的 15–20 个文件”；把“具名实例”和“岗位/合同”分开；把 LLM 需要的决策语义从结构化事实投影出来，而不是手写多份文案。

目标不是让内容变少，而是让**一次业务改动只触及一处声明**。

## 1. 现状审计

### 1.1 体量

| 项目 | 数值 |
| --- | --- |
| 门下小镇 YAML | 45 个文件 / 12,647 行 |
| 其中 <100 行 | 17 个文件 |
| 其中 >=500 行 | 9 个文件 |
| `setting.yaml` | 2,315 行，占全包 18% |
| `intents/` | 10 个文件 / 4,426 行 |
| `rules/` | 14 个片段（另有根目录入口）/ 2,188 行 |
| 展开后 | 228 个 offer、29 个 Action、238 个 kind、119 个 resource、41 个 object、26 个 agent、12 个地点 |

结论：**绝对体量是中等，不是灾难；但结构同时存在“碎”和“肿”。** 17 个不到 100 行的文件和 9 个超过 500 行的文件说明切分维度不一致。

### 1.2 变更耦合

| 业务改动 | 当前要动的地方 |
| --- | --- |
| 新增一条货运线路 | `intents/freight_routes.yaml` + `objects.yaml` + `resources.yaml` + `rules/labels.yaml` + `setting_defaults.yaml` + `player_template.yaml`（6 个文件，约 9 条支撑声明） |
| 更换客栈值班采购人 | 8 处身份条件，另有职业门槛、个人授权、排班、关系端点和回执收货人 |
| 新增第二个厨子 | 当前无法直接支持：多处 `actor.id == 'cook_xunlian'` 把岗位绑死在一个人身上 |
| 修改一条货运报价 | 改行本身即可，但托管、在途货、回执、授权仍分散 |
| 新增一个广场摊位 | 需要复制 `civic.yaml` 的命名行、事件、条件、文案 |

### 1.3 具名角色

- 26 个 agent，全部在 `agents.yaml` 之外被引用。
- **205 处**文本字段（`label`/`summary`/`purpose`/`description`）提到具体人名。
- **28 处**机械条件 `actor.id == '...'`：
  - `storefront.yaml` 11、`civic.yaml` 5、`kitchen.yaml` 4、`inn.yaml` 3、`actions/kinds.yaml` 3、`livelihoods.yaml` 2。
  - 按人：`host_hefeng` 8、`cook_xunlian` 8、`orderly_fenghe` 3、`grower_xujie` 3、`miner_guhe` 2、`server_mizhao` 2，其余各 1。
- **5 个**直接声明的具名世界属性：`hefeng_buyer`、`hefeng_misses`、`hefeng_last_supplier`、`hefeng_visit_last`、`fenghe_supper_choice`。

资源 `hefeng_deposit` 另行投影为世界余额，参与 80 分托款的预扣、交付与退款，应与上述 5 个标量分别迁移。

不是所有人名都是债。合理的引用包括：肖像、cast、排班成员、对话对象、阵营领袖、关系端点、具体故事节拍、具体事件参与者。真正的债是**把实例 ID 当成岗位**，以及**把个人状态写成全局世界属性**。

### 1.4 LLM 语义

- 当前报告统计 228 个已编译、带 `bt` 的 offer，其中 35 个满足当前报告的四项检查 `summary`/`purpose`/`success`/`failure`（27 个货运阶段 + 1 个委托饭 + 7 个零售商品）。
- 193 个仍待补：114 个四项全缺，79 个只有独立 summary。
- 货运原型已经改为结构化 `decision_facts`，由决策视图生成 `summary`、`why_now`、`history`；零售商品已有可选语义字段。
- `offer_semantics` 报告已进入 `describe_config` / `describe-world`。

### 1.5 已经做对的部分

- 货运、零售、生产订单使用表格行 + 模板，23 个手写 offer + 173 条表格行生成 228 个入口。
- 定义校验覆盖引用、条件、效果、美术、来源和语义报告。
- `bootstrap/package.py` 提供来源定位、源摘要、语义摘要和 `authoring/plan`。
- 货运/零售的决策语义已经开始从事实投影，而不是继续手写。

## 2. 根因

1. **按引擎 target 切文件，而不是按领域切。** `rules/` 和 `intents/` 是加载桶，不是业务模块；同一业务散在多个桶里。
2. **实例与岗位混在一起。** 何风（`host_hefeng`）是值班采购人，南巷东家梁照的实例 ID 为 `innkeeper`；缺少可替换的值班采购岗位。
3. **个人状态写进世界属性。** `hefeng_misses` 默认世界上只有一个何风、一个客栈。
4. **事实没有投影。** 业务行里有数量、金额、分成，但 LLM 视图只拿到标题；作者只好再写一份 summary/回执。
5. **叙事和机制混在同一文件。** 广场五个具体代表的差事，看起来和通用经济入口一样。
6. **没有 lint 区分“合理具名引用”和“机制债”。**

## 3. 目标模型

### 3.1 五层对象

| 层 | 职责 | 例子 |
| --- | --- | --- |
| 原型 | 定义一种东西是什么 | 物品、设施、地形、Action 家族 |
| 实例 | 开局有哪些具名对象 | 何风、荀莲、松坳谷仓、南巷驿舍 |
| 岗位 | 把实例绑定到一个可替换的职责 | `inn_supply_duty -> host_hefeng`、`cook -> cook_xunlian` |
| 合同 | 一次业务关系的持续状态 | 客栈补货合同、货运线路、铺面租约 |
| 投影 | 面向玩家/LLM 的语义视图 | `summary`、`why_now`、`history`、`requires`、`cost` |

### 3.2 引用分类

| 引用 | 例子 | 处理 |
| --- | --- | --- |
| 身份/表现 | 肖像、cast_order、spotlights | 保留具名 ID |
| 叙事 | 故事节拍、具体对话、具体事件参与者 | 保留，但放在 `story/` 或标 `cast` |
| 岗位 | 客栈值班采购人、主厨、登记员、合作社代表 | 岗位派生的能力、授权和排班 |
| 合同 | 补货次数、最后供应商、最后到访 | `contract.<id>.<field>`，不要 `world.<人名>_*` |
| 通用机制 | 任何 grower 都能赶集 | `profession` / `faction` / `capability` |
| 事件 payload | `principal_id: medic_qinyi` | 具体事件可保留；通用机制用角色/合同引用 |

**硬规则：** 通用业务条件按职责判定。需要限定具体执行者的剧情声明显式引用 cast（如 `cast: fair_herb_representative`），编译后的身份条件可追溯到该声明。肖像、初始关系等具名实例引用沿用各自的字段契约。

### 3.3 文案策略

- **通用岗位**：`label` 用模板，例如 `"{actor.name}替合作社赶药集"` 或 `"替合作社赶药集"`；事件用 `"{actor.name}..."` 或角色名。
- **专属剧情**：静态 `label` 可以保留人名，但必须标 `cast`，并放在 `story/errands.yaml` 或 `intents/fair_cast.yaml`。
- **LLM 摘要**：优先从 `decision_facts` 投影；只有无法推导的 `purpose`/`risk` 才手写。

## 4. 目标包结构

目标不是机械压到固定数字，而是让每个文件有单一领域职责。第一阶段先到 25 个以内，第二阶段到 15–20 个。

```text
worlds/gate_town/
  manifest.yaml
  world.yaml                 # 世界身份、日历、world_state、player_template
  places.yaml                # locations、初始资源、objects
  people.yaml                # 居民、阵营、关系、岗位、cast 与合同状态
  economy/
    goods.yaml               # 物品原型、item labels、recipes、retail
    freight.yaml             # 货运线路 + 派生的在途货/托管/回执/授权
    kitchen.yaml             # 炊坊、委托饭、生产班次
    inn.yaml                 # 客栈、旅床、补货流程
    storefront.yaml          # 铺面、柜台与租约
    production.yaml          # action kinds、production_orders
    market.yaml              # 价格、账户、市场目录
  society/
    civic.yaml               # 公共工程、议会、联署
    everyday.yaml            # 日常、生计、采猎
    residents.yaml           # 居民排班、对话、决策策略
    rules.yaml               # 生存、成长、分钟效果、资源再生
  story/
    errands.yaml             # 剧情、成长与具名差事
  presentation.yaml          # UI、指南、经营面板、场景、编年史、肖像
  actions.yaml               # 共享 Action
  behavior_trees.yaml        # 共享 BT 模板
  intents.yaml               # 只做 includes/索引
```

说明：

- `intents/` 10 个文件不强行合并成 1 个；按玩法领域保留 6–8 个是合理的。
- `rules/` 从 14 个收敛到 4 个领域文件，是第一阶段最明显的收益。
- `setting.yaml` + `setting_defaults.yaml` 收敛为 `world.yaml` + `presentation.yaml`；不是把 2.3k 行继续塞在一个文件。
- `economy/freight.yaml` 最终可以同时声明 `resources`、`objects`、`labels`、`offers`、`tables`、`action_variants`、`grants`，一条线路只写一行。
- `presentation.yaml` 只放表现，不参与决策；LLM 需要的语义在 offer/decision_facts 里。

## 5. 配置契约

### 5.1 manifest

```yaml
format_version: 2
layout: domains
world_id: gate_town
content_version: gate-town-0.16.0
documents:
  agents.yaml: people.yaml#agents
  setting.yaml: presentation.yaml#setting
sources:
  - world.yaml
  - places.yaml
  - people.yaml
  - economy/
  - society/
  - story/
  - presentation.yaml
  - actions.yaml
  - behavior_trees.yaml
  - intents.yaml
files:
  - assets/gate-square.webp
```

- `sources` 只登记 YAML，`files` 只登记素材。
- v2 的条目支持显式 YAML 路径及目录。编译器按相对路径排序收集目录内 YAML，检查重复路径和包外路径。展开清单供读取、摘要、工作台和导出共用。
- 领域包声明 `layout: domains`，并用 `documents` 把逻辑文档映射到文件或 `文件#章节`。省略布局标记时沿用固定文件布局。`intents.yaml` 按玩法声明入口顺序。
- 构建及实例元数据保存 world_id、format_version、content_version、源摘要、语义摘要和编译器版本。新建与升级优先读 content_version，并兼容旧包的 config_version。

### 5.2 岗位与 cast

以下为目标源契约。岗位属于设施，成员引用现有 agent。单人岗换任时替换成员，多人岗追加成员。一人可兼岗。岗位只授予履职所需的能力、入口和排班片段，原有个人授权单独保留。

```yaml
# people.yaml，示意节选
positions:
  inn_supply_duty:
    location: south_inn
    occupancy: single
    members: [host_hefeng]
    capabilities: [inn_supply_duty]
    offers: [restock_inn, review_supper_supply, pledge_counter_meals]
    routine: inn_supply_duty
  kitchen_cook:
    location: river_kitchen
    occupancy: multiple
    members: [cook_xunlian]
    capabilities: [kitchen_cook]
    offers: [cook_shift]
cast:
  fair_herb_representative: grower_xujie
```

业务条件可沿用 `actor.can_inn_supply_duty`。能力、入口和排班须从同一绑定登记。多设施使用同类岗位时，还须按业务绑定校验设施。换任重新计算岗位贡献，保留来自其他岗位或个人的授权。检查 `restock_inn` 原有的 `profession == 'host'`、Action kind 条件、`initial_bt_ids` 和 resident routines，确保继任者从正常控制器入口获得任务。

剧情行声明 `cast: fair_herb_representative` 并在条件引用 `cast.fair_herb_representative`。编译时解析执行者 ID、标签中的 `{actor.name}`，以及岗位文字中的 `position.<id>.holder_name`。

### 5.3 合同与状态归属

```yaml
contracts:
  inn_supply:
    buyer_position: inn_supply_duty
    escrow_resource: hefeng_deposit
    initial_state:
      enrolled: 0
      misses: 0
      last_visit: -1440
      last_supplier: none
    storage_keys:
      enrolled: hefeng_buyer
      misses: hefeng_misses
      last_visit: hefeng_visit_last
      last_supplier: hefeng_last_supplier
```

| 当前数据 | 目标归属与迁移规则 |
| --- | --- |
| `hefeng_buyer` | 签约标记 0/1 → `enrolled`；买方身份另由岗位解析 |
| `hefeng_misses`、`hefeng_visit_last`、`hefeng_last_supplier` | 按原值迁入同一合同。保留分钟以及 `plot/river/refunded/none` 等原有值 |
| `hefeng_deposit` | 保留资源 ID、实有金额、预扣和退款记录，按合同引用该资源 |
| `fenghe_supper_choice` | 归属丰禾的剧情选择，迁移已有分支值，同时更新对话、打断检查和玩家触发的写入 |

P1 优先把 `contract.inn_supply.misses` 等源路径编译为现有受保护的世界属性和现有效果；明确合同 ID 与存储键的稳定映射，覆盖条件、写入、对话、排班、唤醒和状态展示。Platform 在业务动作的同一事务内更新状态。运行时新增 DSL 根或持久化原语需要单独论证。合同随岗位延续；已发生的关系和事件保留原参与者，交货时记录该笔业务实际收货人，预扣后的订单固定本单当事人和金额。

### 5.4 Offer 语义与决策事实

```yaml
# economy/freight.yaml
freight_routes:
  rows:
    grain:
      origin: reed_fields
      destination: river_kitchen
      stock: grain_stock
      receiving_stock: kitchen_grain
      parcel: parcel_kitchen_grain
      parcel_name: 在途炊坊用谷
      payer: kitchen_cash
      supplier: coop_cash
      units: 2
      payment: 90
      wage: 20
      dispatch_limit: 5
      receive_limit: 16
      return_limit: 34
      label: 给炊坊运谷
      return_label: 退回在途炊坊用谷
      unit_label: 谷
```

线路声明两端库存及操作地点。可选项包括 `extra_load_checks`（如炊坊运水要求水源至少 20），发运、验收和退回分别检查对应门槛。校验付款账户、金额范围与供货分账；工资等于总款时允许无供货账户。派生 ID 需逐条与现包比对，特殊旧 ID 允许显式映射。

编译器派生：

- `parcel_kitchen_grain` 在途货物对象
- `carry_grain_escrow` 托管资源
- 装货/验收/退货三条回执
- 三个玩家授权
- `decision_facts`：route、units、payment、wage、supplier_payment、stage

LLM 视图生成：

```text
summary: 线路：芦田药圃到河滩炊坊，2 份谷；总款 90 分，承运 20 分，供货方 70 分。
why_now: 炊坊用谷当前 4，低于补货线 5；本单可补 2 份谷。
history: 近 24 小时你完成 2 次、失败 0 次、中断 0 次。上次在世界第 123 分钟完成。
purpose: 把货源库存装车并预留本单托管；到目的地验收后才结工钱和货款。
```

### 5.5 领域文件多集合

P2 引入多集合分发。各集合的类型和归属示意如下：

```yaml
# economy/freight.yaml
objects: [...]
resources: [...]
labels: {...}
offers: [...]
tables: [...]
action_variants: {...}
grants: [...]
```

按类型和稳定 ID 登记；同类型手写与派生 ID 冲突时报出双方来源。先收集声明并派生 ID，再校验跨文件和派生引用；BT 步骤、条件分支及排班候选保留执行顺序。派生字段记录行、模板和覆盖来源。这样新增一条线路只改一个文件。

## 6. 编译器与校验

### 6.1 阶段

| 阶段 | 输入与产出 |
| --- | --- |
| 加载 | 严格 YAML、目录展开、文件/行/列来源 |
| 校验源契约 | 字段类型、默认值、显式 ID 查重、单位和范围 |
| 编译 | 集合合并、岗位/cast 解析、合同展开、货运派生、Action/BT 绑定；校验完整定义图的引用、冲突与循环 |
| 计划 | 语义 diff、来源跳转、发布预览 |
| 初始化/运行 | 一次消费编译结果；God 提案走同一套定义校验 |

### 6.2 必须新增的诊断

| 诊断 | 作用 |
| --- | --- |
| `mechanical_person_refs` | 列出业务条件里的 `actor.id ==`，只允许 `cast`/`story` 模块 |
| `person_named_world_properties` | 按字段归属识别具名世界属性；已映射的兼容存储键和保留 ID 的托管资源记录来源 |
| `offer_semantics` | 列出缺少投影/摘要/目的/结果文案的可见 offer |
| `undeclared_sources` | 包内存在未登记的 YAML |
| `duplicate_declarations` | 同一类型内显式或派生 ID 重复，或跨类型竞争同一运行时键 |
| `unreachable_offers` | 在初始授权、岗位或剧情中无入口；运行时授权单列其可达前提 |
| `raw_ids_in_visible_text` | 可见文本中出现裸 ID |

### 6.3 运行时

Platform 只读编译后的定义；God 提案通过同一套 `definition_validation`。任何跨集合派生（货运、岗位、合同）要么在编译期完成，要么在事务内整体提交，失败整体回滚。

## 7. LLM 决策投影

### 7.1 字段来源

| 字段 | 来源 | 是否需要手写 |
| --- | --- | --- |
| `summary` | 路线/数量/金额/分成，从 `decision_facts` 和实体名称生成 | 否，特殊文案可覆盖 |
| `why_now` | 当前库存、价格、缺口、目标标签 | 否 |
| `requirements` | 条件 + 当前值 + 实体名称 | 否 |
| `steps` | BT 节点 + 地点名 | 否 |
| `cost`/`impact` | Action reserve/effects + 名称 | 否 |
| `history` | 最近完成/失败、上次价格、上次库存变化 | 否 |
| `purpose` | 家族模板或作者声明 | 是，按家族复用 |
| `risk`/政策取舍 | 规则或作者声明 | 是 |

### 7.2 原则

固定价格商品的名称、摘要、成功或失败结果以及收据摘要可使用 `{price}`。编译器从同一商品行生成文案与扣款条件。由世界状态驱动的价格使用「按当前报价」等文案，决策视图读取当前价格。

- 用确定性模板，不用 LLM 生成摘要；避免幻觉、成本和不确定性。
- 先按角色有权知道的个人记录或公开记录、behavior 和模拟时间窗过滤，再聚合；展示条数限制只作用于样本。窗口外的上次记录单独标日期。库存与缺口同样声明公开或观测来源；未知值用“未知”或省略。
- 可见文本不出现裸 ID；实体名称从目录解析。
- 投影字段进入 `executable_behaviors`，并受现有 prompt compaction 约束。

## 8. 迁移计划

### P0 固定编译入口与迁移基线

以下验收用例来自 2026-12-02 的评审复现。

| 复核结果 | 交付与验收 |
| --- | --- |
| 从临时 starter_village 的 sources 移除 agents.yaml，再改一个角色名，包仍通过校验，读取返回新名字，源摘要不变 | v2 的所有读取以解析清单为边界；未登记 YAML 给出路径诊断。验证、描述、新档、升级和工作台使用同一编译结果。分别测试漏登、重复、素材变更和仅移动源文件 |
| 只改 world.properties 的数值，semantic_plan 返回 unchanged，但前后语义摘要不同 | diff 覆盖世界初值、规则、授权、提示和嵌套 kind；仅对契约明确无序的集合按 ID 规范化。测试规则参数变化、排班优先级交换和纯文件移动。任何语义变化均有对应差异项 |
| 当前索引能定位手写 ration_meal，不能从 carry_grain 跳回 grain 行 | 生成时记录业务行与模板的字段来源；从报价、生成 kind 及授权可追溯，冲突显示两个位置 |
| 13 个包已有新档校验记录 | 搬迁前固定 13 包的展开基线，包含稳定 ID、授权、执行顺序、初值、报价和回执。另保留有托款、在途货和运行中行为的旧档样本，用于 P1/P3 升级测试 |

### P1：岗位、cast 与合同

先在现有布局接入岗位和合同声明，经编译输出当前运行时能消费的定义。迁移广场五个 cast，逐项分类其余 23 处身份条件；检查职业条件、排班、事件 payload、关系效果和世界属性消费者。迁移前冻结第 5.3 节的字段映射。

验收用正式入口，分别覆盖以下场景。

1. 把值班采购岗交给职业不同的居民。继任者能自动排班、补货、订餐；原任者失去专属入口。新订单的收货人、信任变更和回执均指向正确的人，梁照保留东家职责。
2. 同一炊坊追加第二名厨子，两人均可接班；同时争用同一份库存或席位时预扣和结算正确。非成员无法直接提交受限 Action。
3. 五个剧情摊位各自保留指定执行者；换执行者被拒绝，各层可见文本均已解析姓名。
4. 从覆盖签约、欠供记录、80 分托款和已有剧情选择的旧档样本分别执行升级。验证交货、退款、排班及唤醒；比较升级两次的状态，注入中途失败后核对完整回滚。保留进行中的动作版本和 God 动态授权。
5. 两项具名引用诊断给出源位置及归属，所有机械条件完成分类。授权、排班、效果和事件参与者各有行为断言。

### P2：文件按领域收敛

范围：

- `rules/` 14 → 4：`society/rules.yaml`、`economy/market.yaml`、`society/residents.yaml`、`presentation.yaml`（标签）。
- `intents/` 10 → 6–8；广场具名差事移到 `story/errands.yaml`。
- `setting.yaml` + `setting_defaults.yaml` → `world.yaml` + `presentation.yaml`。
- `resources.yaml` 按 `stocks / escrow / slots / projects` 分区，或把货运派生移入 `economy/freight.yaml`。
- 先交付目标布局的目录发现、跨集合分发和合并，再移动文件。P2 完成多集合读取；P3 在其上实现货运派生。更新 schema、工作台源文件往返和 wheel 的 package-data（当前未收录 economy/、society/、story/）。清点属性、角色 prompt、世界时钟和初始授权在新结构中的位置。

验收：

- 文件数 45 → ≤25。
- 从独立安装的 wheel 读取所有展开路径；工作台打开、编辑、导出再导入，源文件与素材齐全。搬迁前后比较展开基线，逐项解释有意差异；同时验证平铺模板导出往返。
- 现有回归通过；不要求行数下降。

### P3：多集合领域文件与货运单源

范围：

- 使用 P2 的多集合读取，为线路登记库存、托管、标签、offer、kind 和授权。
- 货运从 6 个文件收敛到 `economy/freight.yaml`。
- 派生在途货、托管、回执、授权、`decision_facts`。
- `sim2 world plan` 显示新增/删除/变更的 ID。

验收：

- 复制门下小镇，只追加一条 `freight` 行；不修改其他 YAML。
- 校验通过；CLI 完成装货、验收、退货；金额和托管守恒。
- diff 精确列出线路、派生 ID 及被追加授权或 kind 的共享定义，其他业务无差异。逐条对照现有 9 条线路的 ID、门槛、受众和结算。覆盖零供货余款、运水额外门槛、库存恰在边界、中断与重复交割。
- 在旧版本装货，再升级到调价版本，原单按原条款验收或退款，新单使用新价；核对货物、托管和各方账户。

### P4：LLM 投影覆盖

范围：

- `decision_facts` 扩展到零售、客栈、店面、生产。
- `why_now`/`history` 覆盖所有交易类 offer。
- 剩余 193 个语义缺口按领域补 `purpose`/`risk`，或由家族模板生成。
- `offer_semantics` 改为“投影完整性”报告。

验收：

- 报告分别给出已编译入口、各受众已授权入口和实测可见交易入口的分母；固定角色、世界状态和交易家族，按唯一 offer ID 去重。交易入口 ≥80% 在实际视图中具备有效摘要、用途、成功/失败结果；逐项报告 why_now/history 的覆盖和不可见原因。
- 历史原型目前从全世界最近事件中取样（仓储层上限 30 条），且窗口为空时回退到旧记录。测试同一日超过 30 条其他行为、仅有昨天的记录、他人私有行为、中断和无历史；两个知识范围不同的角色应看到各自可见的库存和结果。
- 可见文本无裸 ID；prompt 仍在预算内。
- 抽样远程运行，检查实际 decision_view 和模型选择。

### P5：工作台、清理与发布

范围：

- 工作台显示来源、cast/position、合同、投影缺口。
- 对 format 1 源包提供转换及诊断：保留素材和源文件，比较升级前后编译结果。外部包及历史工作台草稿通过转换往返后，再决定旧读取入口的退役版本。
- 13 个世界包、wheel 安装、一周确定性模拟、远程探针。

验收：

- 全量回归只在发布门禁跑。
- 13 个包从新档初始化并推进一轮。
- 运行完整并行测试、compileall、平台基准与一周确定性模拟；用长夜当铺验证非货运家族的例外事件，用小世界验证单文件布局。远程探针保存脱敏的 decision_view、实际 prompt、模型选择和执行回执，对照目标台账的合法链、见证唤醒和动态成长基线。God 新增定义后从正常入口执行，并验证无效引用导致整笔提案回滚。

## 9. 验收矩阵

| 场景 | 当前 | 目标 |
| --- | --- | --- |
| 新增货运线路 | 6 个文件、约 9 条支撑声明 | 1 条业务行（P3 后 1 个文件） |
| 修改货运报价 | 行内改，但托管/回执/授权分散 | 只改行 |
| 更换客栈值班采购人 | 身份条件、授权、排班、合同与回执 | 1 个 position 绑定 |
| 新增第二个厨子 | 不支持 | 赋予 position 即可 |
| 新增具名剧情差事 | 混在通用入口 | `story/errands.yaml` + `cast` |
| LLM 摘要 | 全体 228 个配置入口中 35 个满足静态检查 | 交易类 ≥80% 有投影语义 |
| 文件数 | 45 | ≤25（P2）→ 15–20（P3） |
| 全量测试 | 已采用定向迭代 | 只在发布门禁跑 |

## 10. 不做的事

- 不为了文件数硬合并无关领域；不把 700 行领域文件拼成 2,000 行。
- 不删除叙事里的人名；只把“岗位/机制引用”与“故事引用”分开。
- 不把 `terms`/`requires`/`effects` 搬进 Python；继续数据驱动。
- 不用 LLM 生成投影摘要；用确定性模板 + 编译事实 + 历史聚合。
- 不破坏旧存档；`upgrade_instance` 需要处理 cast/position/contract 的新结构。
- 不在普通迭代跑全量 1,400+ 测试。

## 11. 实施结果

迁移前门下小镇有 45 个 YAML、12,647 行、28 处直接身份比较。228 个已编译 offer 中 35 个通过原静态语义检查，114 个缺四项，79 个仅有独立摘要。

迁移后 `gate-town-0.16.0` 使用 20 个 YAML。增加线路时只编辑 `economy/freight.yaml` 中的一行。旧档使用原合同状态键及订单当事人，改价前已提交的订单继续按原条款结算。发布前可用 `sim2 world plan` 比较编译后的定义，并用 `sim2 world convert` 校验后转换旧源包。

具体验证结果见 [目标台账](social-authority-loop-goal.md)。
