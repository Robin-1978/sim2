# sim2 当前架构与重构边界

Status: **ACTIVE**。本文描述当前运行边界。提交身份、事务恢复、候选投影、分层验收和计划复核见验证台账 G-15 至 G-20。
Last updated: 2026-12-08
原审查基线为 `56ea051`。

本文用 `planning`、`structure`、`narrative` 表示执行能力。世界包声明角色 ID，例如 `director`、`god`、`story` 或 `river_director`。运行时按角色 ID 找到声明，再用 `profile` 选择执行路径。

## 重构前

世界定义、行动求值、行为树、演化配置和运行时散布在多个同级目录。在通用路径上，Agent 读 `agent_view` 产出的候选，经 `prompting` 渲染后通过 ReAct 提交意图。平台校验并推进分钟。记忆、感知和模型协议横跨这些目录。原 `platform/director.py` 同时负责发模型请求、选择结构目标、写计划和派任务。Frontier 与借岸七夜拥有另一套时钟、决策协议、结算、API 和网页。作品内容因此可能在代码、配置和界面中各写一遍。

| 位置 | 主要耦合 |
| --- | --- |
| `agent_view`、`prompting`、`agents`、`memory` | 同一次 Agent 回合分散在多个同级包 |
| `platform/director.py` | 模型交互、待办派发和事务进展混合 |
| `platform/frontier`、排班战役与网页分支 | 具体玩法直接拥有状态机和入口 |
| 原 `bootstrap/freight*` 和角色工作流 | 运单的包编译、存档升级和部分角色校验曾依赖领域专用代码 |

## 重构后

| 主干 | 目录 | 所有权 |
| --- | --- | --- |
| Agent | `agents/` | 模型回合、ReAct、原生函数调用和 JSON、上下文预算与缓存前缀。 |
| Bridge | `bridge/` | 角色任务装配、提示渲染、工具到意图的映射、模型回合调度和运行报告。 |
| Platform | `platform/` | 世界时钟、角色任务、授权视图与记忆、BT 实例执行、Action 预留与结算、权限、回执和事务。 |
| World | `world/` | 世界数据契约、规则、候选求值、BT/Action 定义与绑定、演化配置、意图的数据契约。世界包里声明具体地点、居民、职责、目标、剧情、配方和数值。 |
| DSL | `dsl/` | 表达式与条件求值。输入是显式值和解析函数，输出是结构或求值结果。 |

`platform/instances/` 校验包、建档和打开存档。Bridge 将模型提交转换成 Platform 接收的类型化意图。`platform/view/`、`platform/perception/` 和 `platform/memory/` 提供经授权的世界事实、感知和角色记忆。`infra/storage/` 持有 SQLite 仓储，`infra/models/` 提供模型传输、工具 Schema 校验和 token 预算。`api/` 与 `web/` 消费通用入口、选项和回执。`world_builder/` 是独立创作工具，通过自己的模型配置在临时实例中验收草稿。

`World` 解释配置和已提供的状态。以采购为例，它定义什么时候可以买、该扣多少、成功后增加什么，并提供只读的报价和效果计算。`Platform` 在实际世界时刻决定是否接收意图，锁定库存、执行动作、写入结果并通知后续任务。Agent 预演使用同一效果定义和绑定，得到的变化只在本次视图里存在。唤醒任务、资源划转和提案复验的状态写入由 Platform 发起。决策与互动的游标由 Platform 持久化，Bridge 在当前运行中使用已授权的调度视图。

```mermaid
flowchart LR
  Pack["世界包 YAML"] --> World["World 定义与规则"]
  World --> DSL["DSL 求值"]
  World --> Platform["Platform 时钟与结算"]
  Platform -->|"任务、授权视图与回执"| Bridge["Bridge 任务装配与调度"]
  Bridge -->|"查询与类型化意图"| Platform
  Bridge -->|"系统指令、上下文与工具"| Agent["Agent 模型回合"]
  Agent -->|"工具调用与回合结果"| Bridge
  Agent --> LLM["模型传输与预算"]
  Platform --> Store["SQLite 状态、回执与记忆"]
  Platform --> Client["API、CLI 与 Web"]
  Builder["WorldBuilder"] -->|"草稿及独立验收"| Pack
```

## 执行契约

世界在 `evolution.yaml` 的 `agent_roles` 声明角色 ID、职责与任务。人物配置提供身份、性格、承诺和长期目标。角色从 `tools` 领取注册工具，`task_tools` 可以收窄每个任务的权限，`world_read_tools` 声明有权查看哪些世界级投影。自定义角色可通过任务配置订阅公开事件，声明必需事实、可用历史与有条件的结果。权限同时约束 AgentView、发给模型的工具 schema、原生工具执行与 JSON 提交。工具定义和状态结算设施由代码提供。无角色世界仍可推进时钟、执行规则和玩家行动。

同一种工作流可以有多个配置角色。人物的 `agent_roles.resident_turn` 或 `agent_roles.resident_review` 选择这一人物使用的角色 ID。不同角色分别领取目标、工具、任务预算和模型。同名任务可用 `角色ID/任务ID` 指定触发目标。包内默认提示位于 `world/agent_policies.yaml`，世界可以在自己的提示配置中按角色 ID 定义系统策略及任务目标。

BT 定义声明任务的执行步骤，Action 定义声明开始条件、时长、成本和效果。Agent 的上下文包含其能执行的候选与阻碍。运行中 Platform 对资源与权限重新校验，以实际回执判定进展。模型缺席、超时或结果越权时，当前增长计划按有效期等待下一次复查。Platform 不替模型决定发展方向。

配置任务的系统协议保持稳定，每轮任务只携带当前证据。缺失必需证据或超出预算时先记录原因。工具读取有边界，提交携带来源事件 ID。Platform 在事务中复验任务归属、来源与候选后发出结果回执，后续角色可监听该回执。配置事件结果按来源回执去重。结构任务在恢复时返回已持久化的完成回执。缓存以稳定输入前缀与完整请求预算为前提，验证同时记录估算、快照复用与供应商返回的缓存 token。

计划复核、增长选择、居民回合、世界变更、纪事和自定义角色共用 AgentEngine 的 ReAct 循环。`planning` 角色写一个带证据、目标单元和观察回执的 `season_plan`，`structure` 角色通过 `task_runtime.<task>.completion: structural` 补足所需内容，`narrative` 角色从已结算来源回执续写章节。世界包声明工具、任务预算、结构要求、输出条件和周期。Platform 核对证据、权限、类型与当前世界状态后提交。

角色的 `dispatch` 控制推进前执行、单轮领取上限和待办上限。共享调度按已注册角色读取这些限制。`evidence` 声明触发证据条数、权限受限的章节通知和关系回执投影。模型原生函数与 JSON 结果使用同一套提交授权。缺少明确操作名的 JSON 只在已授权工具中能唯一识别时归入该操作。世界包和创作模板共用角色及项目结构契约，编译时检查字段之间的依赖。

角色 ID 本身不决定行为。运行时先按执行机制分成两类：`actor` 使用人物视角、人物状态和可执行候选，`service` 使用世界级证据并接收事件、周期或手动任务。两类都进入同一个 `AgentEngine` ReAct 循环。上下文再按配置选择 `resident`、`world` 或 `narrative` 投影，`prompt_profile` 决定提示段组合，`max_context_chars` 决定预算。

具体能力由授权的工具及其 Platform 校验器决定。计划工具校验证据和候选方向，结构工具校验实体、定义和运行时绑定，叙事工具校验来源回执、受众和可执行后续。包校验、事件分发、计划复核、叙事交接和生成配图都使用注册角色或其声明的能力。

任务来源同样是配置数据：事件订阅声明事件类型，周期任务声明 cadence，手动任务由显式调度创建。调度器只把任务交给配置角色，Agent 只接收已编译的证据和工具白名单。计划到期、结构提案验收、叙事证据门和事务回滚仍由 Platform 执行，因为这些是模型无法安全表达的事务边界。

Platform 的公开操作在构造时绑定到对应服务，沿用服务定义的参数与返回值。行为生命周期管理步骤与事务。共享库存调整、提取和预留转入归资源账本，公开回执仍走统一事件入口。

## 角色能力与运行身份

`profile` 声明执行能力，角色配置的键是运行身份。世界可以通过 `director.role` 选择一个已声明的 `planning` 角色。新包为同一能力声明多个角色时，必须通过 `default: true` 选定一个默认角色。规划能力也可沿用 `director.role`，两个字段同时使用时须指向同一个角色。被选中的 ID 用来选模型与任务预算、检查工具、派发模型任务并记录规划回执。世界每天的模型请求总额仍可按 resident、planning、structure、narrative 能力统计。

结构提案校验注册角色的能力，配置事件角色领取自己的工具与结果契约。同一能力下的多个角色各自保留身份。叙事能力未配置时，事实或行为结算只写原有回执，世界照常推进。

## 通用 Agent 与 Platform 之间的桥接边界

| 模块 | 职责 |
| --- | --- |
| Agent | 通用模型调用、ReAct、JSON 与函数调用、回合预算、错误反馈、缓存和调用指标。输入为已编译任务、可用工具和工具执行接口，输出为回合结果。 |
| Bridge | 从 Platform 的只读视图取出人物可见事实、已授权候选和来源回执，组成任务上下文。将工具调用转换为查询或类型化意图，按注册角色提交模型调用与结算证据。模型调用审计由 Platform 记录。 |
| Platform | 维护世界时钟、角色任务、Action/BT 运行、权限与事务。收到意图后按当前状态复验，结算结果以公共或受限回执返回。 |
| World 与 DSL | 声明世界数据、任务、规则与实体。为 WorldBuilder 和 Platform 提供共享配置契约。 |

```mermaid
flowchart LR
  Bridge["Bridge"] -->|任务与工具| Agent["通用 Agent"]
  Agent -->|调用与回合结果| Bridge
  Bridge -->|查询与类型化意图| Platform["Platform"]
  Platform -->|只读视图、校验及结算回执| Bridge
  World["World 配置与 DSL"] --> Platform
```

`sim2.agents.engine.AgentEngine(provider).run(AgentTask(...))` 接收系统指令、上下文、工具函数和输出 Schema，可以独立运行。函数结果进入下一轮，JSON 结果按 Schema 验证。原生函数调用与 JSON 工具请求进入同一套回复解析。回合记录包括实际请求预算、缓存前缀是否复用和交互历史。

`sim2.bridge.agent.AgentBridge` 把授权后的世界证据和工具组装为一次模型会话。Platform 可用 `ModelTask` 提供已有事实及意图提交入口。普通居民、事件角色和结构任务共用这条模型路径，并使用各自的校验契约。

`Platform.step()` 和类型化意图提供独立世界运行入口。`Platform.residents.start_background_behavior()` 读取当前候选，按居民控制器和世界配置提交例程或候选行为。完整模拟由 `sim2.bridge.simulation.runner.run_simulation(platform, minutes, ...)` 组装 provider 并安排模型回合。世界时钟、角色任务、授权记忆、Action/BT 和失败回滚都由 Platform 维护。

Bridge 经 Platform 业务接口读取角色任务、授权事实与规则。`view` 和 `perception` 负责候选、可见名称与回执投影。配置角色输入和历史归角色服务，项目复核事实归项目服务。演化服务按注册角色解析任务契约，复核当前世界是否满足派工条件。

Platform 提供类型化的居民、互动和演化回合信息，并持久化调度游标、互动确认、阶段检查点和模型审计。Bridge 使用这些信息选择 provider、处理模型退避和组织提示。调度数据的存档格式与读取事务由 Platform 封装。

议局按配置周期选择新计划。已开始的计划按登记回执的分钟和 `director.followups` 的等待时间派发复核。Platform 步进检查相关居民回执并推进计划，派工和结算使用已登记的角色身份。

## 角色运行与结算

### 1. 统一角色身份与提交校验

Bridge 同时保留注册角色 ID 和 workflow key。前者用于授权、模型路由和审计，后者用于选择执行路径和归集配额。调度方持有 Platform 发出的领取凭证。模型输出提供操作及业务参数。

世界规则用同一处解析获得最终派工的 `(role_id, actor_id)`。显式服务角色及能力别名得到服务角色自身的身份，人物 ID 与唯一显示名都采用该人物配置的决策角色。缺少实际人物的居民角色和无法解析的目标返回 `rule_wake_target`。自唤醒、重复信号和链式信号比较解析后的身份。规则登记保存作者身份，在后续派工时仍检查该作者，防止包升级或角色重绑使旧别名指回自身。

Python 直接入口可以按服务身份或居民绑定推导角色。已注册角色统一经过当前任务的 `propose_world_change` 授权和世界规则校验。`intent`、提案及回执可通过 `role_id`、`model_call_id` 和 `intent_id` 关联。模型审计记录失败时，业务回执仍按原语义结算。

新包必须为有多个实例的能力声明默认角色。旧存档可直接打开，保留已经编译的事件订阅与已有任务。没有显式默认的旧档按其原运行时规则解析能力别名，即优先同名角色，其次按角色 ID 字典序。包升级在验证新声明后写入新的配置，已经保存的运行时规则仍随存档保留。

### 2. 将世界持久化和事务归回 Platform

任务上下文使用领取时绑定的来源回执。Platform 按领取凭证核对角色、人物、任务类型、来源和计划有效期，并在同一事务内提交提案与检查点。模型请求在事务和 SQLite 写锁之外执行。结构任务结算后保存完成回执，有阶段和无阶段的任务都可在恢复时返回它。周期任务每次到期有单独的执行标识，重试延续同一次执行。

规则编译器等进程内投影在数据库事务提交后替换。检查点写入失败时，保持原有规则，继续推进同一个 Platform 实例也不会发出回滚规则的信号。迟到的模型输出不能越过任务失效或计划到期边界。

互动消费使用 Platform 维护的实例互斥与 `interaction_claim`。互斥期可以执行模型请求，回复提交和消费确认只在短事务内执行。旧存档按原有兼容逻辑载入互动确认。Platform 也持有居民唤醒扫描、调度状态、复盘证据游标和 `llm_call` 模型审计。Bridge 的结构代码负责渲染阶段说明及反馈，Platform 独立检查事实与阶段完成条件。

### 3. 为纯 BT 调度提供结构化候选

行为投影在 `parameter_candidates` 中声明类型、必填状态、默认值和当前可选项。`options: null` 表示可手填，空数组表示该参数有枚举来源但当前没有选项。审批和撤销选择来自当前授权，选择多个待审回执时要求明确填写对应 ID。纯 BT 只选有合法选项或由 Platform 提供默认值的必填参数，Web 提供自由输入，模型提示渲染同一候选事实。最终准入依据提交时的实际状态。

现有 `parameters`、`parameter_options` 和 `numeric_parameters` 继续供原消费者使用。候选中新字段仅代表输入参数，Action 的内部运行时绑定由 Platform 求值。

### 4. 验证正常入口与独立模块

| 验收路径 | 通过条件 |
| --- | --- |
| 独立 Agent | 通过内存工具完成多轮并校验原生函数与最终 JSON。无需加载世界或 Platform |
| 独立 Platform | 直接提交类型化意图并推进分钟，验证 BT、资源结算、回执、回滚和恢复。无需加载 Agent 或 Bridge |
| Bridge 接口 | 使用屏蔽仓储访问的 Platform 入口处理真实互动。架构测试检查存储导入、连接、事务和私有服务访问 |
| 《改道》便桥 | 实际验收回执立即排编年任务。议局在配置的复查时点引用同一回执，观察计划只跟踪后续通行和交付 |
| 《改道》结构增长 | 连续真实急送回执唤醒营造角色，确认提案、持久检查点、居民采用和回执事实 |
| CLI 与 Web | 正常启动并执行玩家操作，使用同一结算与行为候选契约 |

独立性测试在子进程中阻止跨层导入。定向回归和真实模型样本记录在[验证台账](social-authority-loop-goal.md)。合并验收包含四进程全量回归、源码编译和千人步进基准。

## 当前边界和验收

- Frontier、借岸七夜及其专用世界包已退役。原策划可从 Git 历史查阅。新实例直接走通用时钟与请求路径。
- 规划能力（planning）的计划生命周期在通用规划服务中，结构（structure）、叙事（narrative）和自定义事件角色复用同一任务调度与 AgentEngine。各领域保留业务验收，例如结构提案检查实体是否真正可用，纪事检查事实是否有对应回执。世界级发展方向由世界的 `director.gaps` 和 `agent_roles` 配置共同决定。
- 运单物品、托管资源、行为权限和回执标签由世界包的 `Family.support` 声明。与其他表格族一样，包编译时由通用展开器处理。存档升级按各世界声明的待结算资源和 Action 条件校验。遇到改变在途条款的升级，保留旧档并要求先完成结算。
- 验收按层覆盖载入配置、通用时钟、角色注册、公开性、请求预算、真实缓存、精确引用、过期输出和事务结算。样例通过机制验收后仍需独立的玩法和首局验收。
- `director.followups[*].for` 可以使用已配置的 `structure` 或 `narrative` 角色 ID，也可以使用能力别名。叙事交接根据目标角色的 `narrative` 能力判断，居民证据按人物作用域分配。配图使用已登记的 `structure` 角色筛选实体创建回执。

从 CLI 新建实例需要显式指定 `--world` 或 `--config`。启动命令、目录与角色选择由用户和世界包提供。

## 2026-12-08 模块评审

模块化单体适合当前的单实例事务。Agent 和 Platform 的独立入口均经过阻断跨层导入的进程测试。Bridge 使用 Platform 的公开操作串联角色任务、模型回合与结算。世界包和 DSL 为不同玩法复用同一执行内核。 [分层测试](../../tests/test_architecture_layers.py) · [运行协议](runtime-protocols.md) · [世界包契约](world-package-architecture.md)

| 边界 | 发现 | 收敛方向 |
| --- | --- | --- |
| API 到 Platform | `ControlService`、HTTP 服务与运行监督器仍直接读仓储和运行时字段。读模型、存储对象和 HTTP 协议一起演进，存档字段调整会波及调用方。 | 平台提供玩家视图和运行状态所需的业务读操作。协议层保留鉴权、HTTP/SSE 与响应映射。 [玩家视图](../../src/sim2/api/service.py#L997) · [HTTP](../../src/sim2/api/http.py#L636) · [运行监督](../../src/sim2/api/runtime_supervisor.py#L111) |
| Platform 的配图工作 | `ArtworkWorker` 同时领取任务、渲染模型提示、调用文本和图像供应商并写入结果。独立步进路径可以无模型运行，配图路径仍由 Platform 编排外部调用。 | Platform 持有任务领取、公开事实和结果事务。工作进程持有模型及图像传输。 [配图工作器](../../src/sim2/platform/artwork.py#L27) |
| Platform 内部服务 | `ActivityRuntimeMixin` 同时维护 BT 生命周期、批次效果、知识和故事结果。它与社会服务和时钟服务存在双向调用。`PlatformContext` 的共享依赖表允许任一服务取得完整仓储和服务注册表。 | 保留统一事务。优先把已同时服务互动和行动的关系效果归到社会服务，通过明确参数传递事实。 [活动结算](../../src/sim2/platform/activity.py#L634) · [社会效果](../../src/sim2/platform/social.py#L802) · [服务依赖](../../src/sim2/platform/services.py#L18) |
| World 到存储 | 增长证据匹配在 World 中直接执行 SQLite 查询。静态包依赖通过，下层规则仍需要存储的具体接口才能运行这条路径。 | Platform 读取后传给 World 证据行。World 负责匹配、去重与归因。 [增长证据](../../src/sim2/world/growth_evidence.py#L106) |
| WorldBuilder 到 Agent | WorldBuilder 使用同一模型协议，模板校验和提交由独立的循环管理。该循环也处理消息裁剪、用量和工具预算。 | 保留创作阶段和草稿语义。出现协议或预算上的实际差异时，在公共层合并重复实现。 [创作服务](../../src/sim2/world_builder/service.py#L76) |

Web 使用 Platform 投影的行动参数，世界创作使用包校验和隔离实例。存储按仓储划分，模型 transport、工具协议与 Agent 回合各自可测试。千人步进五次的 P95 为 395.806 毫秒，200 毫秒性能目标尚未达到。 [玩家客户端](web-client.md) · [世界创作](../world-authoring.md) · [验证台账](social-authority-loop-goal.md)
