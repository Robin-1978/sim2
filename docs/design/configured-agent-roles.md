# sim2 当前架构与重构边界

## 重构前

世界定义、行动求值、行为树、演化配置和运行时散布在多个同级目录。在通用路径上，Agent 读 `agent_view` 产出的候选，经 `prompting` 渲染后通过 ReAct 提交意图。平台校验并推进分钟。记忆、感知和模型协议横跨这些目录。原 `platform/director.py` 同时负责发模型请求、选择结构目标、写计划和派任务。Frontier 与借岸七夜拥有另一套时钟、决策协议、结算、API 和网页。作品内容因此可能在代码、配置和界面中各写一遍。

| 位置 | 主要耦合 |
| --- | --- |
| `agent_view`、`prompting`、`agents`、`memory` | 同一次 Agent 回合分散在多个同级包 |
| `platform/director.py`、`platform/director_agenda.py` | 模型交互、待办派发和事务进展混合 |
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

BT 定义声明任务的执行步骤，Action 定义声明开始条件、时长、成本和效果。Agent 的上下文包含其能执行的候选与阻碍。运行中 Platform 对资源与权限重新校验，以实际回执判定进展。模型缺席、超时或结果越权时，议题按其有效期保持待复核。Platform 不替模型决定发展方向。

配置任务的系统协议保持稳定，每轮任务只携带当前证据。缺失必需证据或超出预算时先记录原因。工具读取有边界，提交携带来源事件 ID。Platform 在事务中复验任务归属、来源与候选后发出结果回执，后续角色可监听该回执。重复提交返回同一张回执。缓存以稳定输入前缀与完整请求预算为前提，验证同时记录估算、快照复用与供应商返回的缓存 token。

议题复核、增长选择、居民回合、世界变更、纪事和自定义角色共用 AgentEngine 的 ReAct 循环。Platform 的议题和增长服务生成可验证的任务输入，在同一循环接收原生函数或 JSON 提交后，核对证据、权限和当前状态。世界包通过 `task_runtime` 声明回合限制、结构验收与世界任务周期，通过 `director.agenda_followups` 和 `director.growth_task` 绑定具体任务。议题可只观察回执，也可按配置交给介入任务和纪事任务。纪事可按来源事件选择只读取结案回执。任务 ID 可以随世界包改变。

## 当前边界和验收

- Frontier、借岸七夜及两套专用世界包正式退役，历史策划和存档文件保留。新实例直接走通用时钟与请求路径。
- 议题观察与结案在 `platform/agenda/`，由 `agents/agenda.py` 接入共享执行器。计划和议题复用回执及任务调度。各领域保留业务验收，例如结构提案检查实体是否真正可用，纪事检查事实是否有对应回执。世界级发展方向由世界的议题策略负责，独立角色能通过指定任务、事件或日程参与。
- 运单物品、托管资源、行为权限和回执标签由世界包的 `Family.support` 声明。与其他表格族一样，包编译时由通用展开器处理。存档升级按各世界声明的待结算资源和 Action 条件校验。遇到改变在途条款的升级，保留旧档并要求先完成结算。
- 验收按层覆盖载入配置、通用时钟、角色注册、公开性、请求预算、真实缓存、精确引用、过期输出和事务结算。样例通过机制验收后仍需独立的玩法和首局验收。

从 CLI 新建实例需要显式指定 `--world` 或 `--config`。启动命令、目录与角色选择由用户和世界包提供。
