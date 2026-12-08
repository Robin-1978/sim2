# sim2 当前架构与重构边界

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
| Agent | `agents/` | 目标装配、上下文编译、提示、感知、记忆检索、模型交互、工具预算与审计。Agent 提交意图。 |
| Platform | `platform/` | 世界时钟、角色唤醒、BT 实例执行、Action 预留与结算、权限、回执、事务，以及调度两侧的 `simulation/`。 |
| World | `world/` | 世界数据契约、规则、候选求值、BT/Action 定义与绑定、演化配置、意图的数据契约。世界包里声明具体地点、居民、职责、目标、剧情、配方和数值。 |
| DSL | `dsl/` | 表达式与条件求值。输入是显式值和解析函数，输出是结构或求值结果。 |

`platform/instances/` 校验包、建档和打开存档。Agent 与 Platform 通过 `world/intents/` 交换类型化的行动请求。`infra/storage/` 持有 SQLite 仓储，Agent 的记忆检索与摘要在 `agents/memory/`，其持久化在 `infra/storage/repositories/memory.py`。`infra/models/` 提供模型传输、工具 schema 校验和 token 预算，`infra/telemetry/` 负责观测。`api/` 与 `web/` 消费通用入口、选项和回执。`world_builder/` 是独立创作工具，通过自己的模型配置在临时实例中验收草稿。

`World` 解释配置和已提供的状态。以采购为例，它定义什么时候可以买、该扣多少、成功后增加什么，并提供只读的报价和效果计算。`Platform` 在实际世界时刻决定是否接收意图，锁定库存、执行动作、写入结果并通知后续任务。Agent 预演使用同一效果定义和绑定，得到的变化只在本次视图里存在。唤醒、资源划转和提案复验的状态写入都由 Platform 发起。

```mermaid
flowchart LR
  Pack["世界包 YAML"] --> World["World 定义与规则"]
  World --> DSL["DSL 求值"]
  World --> Platform["Platform 时钟与结算"]
  Platform -->|"任务与可见证据"| Agent["Agent 上下文与 ReAct"]
  Agent -->|"意图与证据引用"| Platform
  Agent --> LLM["模型传输与预算"]
  Platform --> Store["SQLite 状态、回执与记忆"]
  Platform --> Client["API、CLI 与 Web"]
  Builder["WorldBuilder"] -->|"草稿及独立验收"| Pack
```

## 执行契约

世界在 `evolution.yaml` 的 `agent_roles` 声明角色 ID、职责与任务。人物配置提供身份、性格、承诺和长期目标。角色从 `tools` 领取注册操作，`task_tools` 可以收窄每个任务的权限，`world_read_tools` 声明有权查看哪些世界级投影。自定义角色可通过任务配置订阅公开事件，声明必需事实、可用历史与有条件的结果。权限同时约束 AgentView、发给模型的工具 schema、原生工具执行与 JSON 提交。工具定义和状态结算设施由代码提供。无角色世界仍可推进时钟、执行规则和玩家行动。

同一种工作流可以有多个配置角色。人物的 `agent_roles.resident_turn` 或 `agent_roles.resident_review` 选择这一人物使用的角色 ID。不同角色分别领取目标、工具、任务预算和模型。同名任务可用 `角色ID/任务ID` 指定触发目标。包内默认提示位于 `world/agent_policies.yaml`，世界可以在自己的提示配置中按角色 ID 定义系统策略及任务目标。

BT 定义声明任务的执行步骤，Action 定义声明开始条件、时长、成本和效果。Agent 的上下文包含其能执行的候选与阻碍。运行中 Platform 对资源与权限重新校验，以实际回执判定进展。模型缺席、超时或结果越权时，当前增长计划按有效期等待下一次复查。Platform 不替模型决定发展方向。

配置任务的系统协议保持稳定，每轮任务只携带当前证据。缺失必需证据或超出预算时先记录原因。工具读取有边界，提交携带来源事件 ID。Platform 在事务中复验任务归属、来源与候选后发出结果回执，后续角色可监听该回执。重复提交返回同一张回执。缓存以稳定输入前缀与完整请求预算为前提，验证同时记录估算、快照复用与供应商返回的缓存 token。

计划复核、增长选择、居民回合、世界变更、纪事和自定义角色共用 AgentEngine 的 ReAct 循环。Director 写一个带证据、目标单元和观察回执的 `season_plan`，God 通过 `task_runtime` 的 `structural` 完成规则补足所需内容，Story 从已结算来源回执续写章节。世界包声明工具、任务预算、结构要求、输出条件和周期。Platform 核对证据、权限、类型与当前世界状态后提交，任务 ID 和配置角色 ID 均可随世界包改变。

角色的 `dispatch` 控制推进前执行、单轮领取上限和待办上限。共享调度按已注册角色读取这些限制。`evidence` 声明触发证据条数、权限受限的章节通知和关系回执投影。模型原生函数与 JSON 结果使用同一套提交授权。缺少明确操作名的 JSON 只在已授权工具中能唯一识别时归入该操作。世界包和创作模板共用角色及项目结构契约，编译时检查字段之间的依赖。

角色 ID 本身不决定行为。运行时先按执行机制分成两类：`actor` 使用人物视角、人物状态和可执行候选，`service` 使用世界级证据并接收事件、周期或手动任务。两类都进入同一个 `AgentEngine` ReAct 循环。上下文再按配置选择 `resident`、`world` 或 `narrative` 投影，`prompt_profile` 决定提示段组合，`max_context_chars` 决定预算。

具体能力由授权的工具及其 Platform 校验器决定。例如计划工具校验世界证据和候选方向，结构工具校验实体、定义和运行时绑定，叙事工具校验来源回执、受众和可执行后续。世界可把任意角色 ID 配置成任意组合，因此代码只分派执行器、投影和工具能力，不按 `director`、`god`、`story` 等名字分支。

任务来源同样是配置数据：事件订阅声明事件类型，周期任务声明 cadence，手动任务由显式调度创建。调度器只把任务交给配置角色，Agent 只接收已编译的证据和工具白名单。计划到期、结构提案验收、叙事证据门和事务回滚仍由 Platform 执行，因为这些是模型无法安全表达的事务边界。

Platform 的公开操作在构造时绑定到对应服务，沿用服务定义的参数与返回值。行为生命周期管理步骤与事务。共享库存调整、提取和预留转入归资源账本，公开回执仍走统一事件入口。

## 角色能力与运行身份

`profile` 声明执行能力，角色配置的键是运行身份。世界可以通过 `director.role` 选择一个已声明的 `planning` 角色。存在多个规划角色而未指定时沿用确定的默认角色。被选中的 ID 用来选模型与任务预算、检查工具、派发模型任务并记录规划回执。世界每天的模型请求总额仍可按居民、规划、营造与叙事能力统计。

结构提案校验注册角色的能力，配置事件角色领取自己的工具与结果契约。同一能力下的多个角色各自保留身份。叙事能力未配置时，事实或行为结算只写原有回执，世界照常推进。

## 通用 Agent 与 Platform 之间的桥接边界

| 模块 | 职责 |
| --- | --- |
| Agent | 通用模型调用、ReAct、JSON 与函数调用、回合预算、错误反馈、缓存和调用指标。输入为已编译任务、可用工具和工具执行接口，输出为回合结果。 |
| Bridge | 从 Platform 的只读视图取出人物可见事实、已授权候选和来源回执，组成任务上下文。将工具调用转换为查询或类型化意图，按注册角色记录模型和结算证据。 |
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

`sim2.bridge.agent.AgentBridge` 把授权后的世界证据和工具组装为一次模型会话。Platform 可用 `ModelTask` 提供已有事实及读写入口，Bridge 通过同一套会话执行。普通居民、事件角色和结构任务共用这条模型路径。分阶段结构任务、角色配额、世界审计和回执投影仍按各自的业务契约处理。

`Platform.step()` 与类型化意图可以独立运行。完整模拟由 `sim2.bridge.simulation.runner.run_simulation(platform, minutes, ...)` 组装 provider 并调度，CLI 与 API 的用法保持原样。世界时钟、角色任务、角色可见记忆、Action/BT 及失败回滚由 Platform 维护。

## 当前边界和验收

- Frontier、借岸七夜及两套专用世界包正式退役，历史策划和存档文件保留。新实例直接走通用时钟与请求路径。
- Director 计划生命周期在通用规划服务中，God、Story 和自定义事件角色复用同一任务调度与 AgentEngine。各领域保留业务验收，例如结构提案检查实体是否真正可用，纪事检查事实是否有对应回执。世界级发展方向由世界的 `director.gaps` 和 `agent_roles` 配置共同决定。
- 运单物品、托管资源、行为权限和回执标签由世界包的 `Family.support` 声明。与其他表格族一样，包编译时由通用展开器处理。存档升级按各世界声明的待结算资源和 Action 条件校验。遇到改变在途条款的升级，保留旧档并要求先完成结算。
- 验收按层覆盖载入配置、通用时钟、角色注册、公开性、请求预算、真实缓存、精确引用、过期输出和事务结算。样例通过机制验收后仍需独立的玩法和首局验收。

从 CLI 新建实例需要显式指定 `--world` 或 `--config`。启动命令、目录与角色选择由用户和世界包提供。
