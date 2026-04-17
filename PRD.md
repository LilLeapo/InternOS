# AI 原生产供销协同控制塔 · 产品需求文档（PRD）

> **代号**：Supply Control Tower（以下简称 SCT）
> **版本**：v1.0（开发启动版）
> **状态**：已确认架构方向，进入开发阶段
> **文档目标**：为工程团队提供从架构设计到第一版可交付产品的完整指引

---

## 目录

1. [产品定位与核心命题](#1-产品定位与核心命题)
2. [总体架构](#2-总体架构)
3. [基础设施层（Agent OS）设计](#3-基础设施层agent-os设计)
4. [第一个 Domain：产供销协同](#4-第一个-domain产供销协同)
5. [Module 1：订单评审与交期承诺（首个实现模块）](#5-module-1订单评审与交期承诺首个实现模块)
6. [Module 2-6：其余模块概要设计](#6-module-2-6其余模块概要设计)
7. [Traces 与 Observability 设计（为未来自进化做准备）](#7-traces-与-observability-设计为未来自进化做准备)
8. [分阶段交付计划](#8-分阶段交付计划)
9. [技术选型决策清单](#9-技术选型决策清单)
10. [非功能需求](#10-非功能需求)
11. [风险与应对](#11-风险与应对)
12. [附录](#12-附录)

---

## 1. 产品定位与核心命题

### 1.1 是什么

SCT 是一个**事件驱动、有状态、规则与 AI 混合、带人工介入点、全程可审计**的业务运行时，用于承接以"订单承诺"为核心的产供销协同业务。

### 1.2 不是什么

- **不是一个通用 Agent 平台**（不和 Dify、n8n 竞争）
- **不是一个数据分析看板**（它是决策系统不是观测系统）
- **不是流程自动化工具**（RPA 不解决这里的问题）
- **不是一个聊天机器人**

### 1.3 核心命题

> 把一家企业里本来分散在**会议、文档、经验**里的订单承诺机制，拆成**可计算、可解释、可问责**的系统能力；让机器承担确定性计算，AI 承担信息翻译和建议生成，人承担不确定且高风险的裁决。

### 1.4 核心设计原则

| 原则 | 含义 |
|---|---|
| **事件驱动** | 一切外部信号、内部变化、人工动作都是事件；系统没有"轮询",没有"定时批处理" |
| **状态与执行分离** | 业务状态存在 Runtime 里；Agent、策略、工作流都是无状态执行者 |
| **规则与 AI 分工** | 阈值、分类、约束计算交给规则引擎；信息抽取、解释、方案生成交给 AI |
| **人是一等公民** | 人的决策以事件形式进入系统，和 AI 输出地位对等 |
| **一切可回溯** | 每个决策都有完整的因果链；任何时间点的系统状态都可重建 |
| **轻量零依赖** | 单进程 + 单数据目录即可启动；不引入需要运维的中间件 |

### 1.5 对标参考

**架构灵感**：Unix/Linux 操作系统
**业务范式**：Order Promise Engine（类 SAP ATP/CTP,但轻量且 AI 原生）
**技术栈灵感**：Event Sourcing + Actor Model + Embedded Database

---

## 2. 总体架构

### 2.1 分层视图

```
┌─────────────────────────────────────────────────────────────┐
│                    User Space · Domains                     │
│   产供销协同 Domain (本期唯一,含 6 个 Module)              │
│   ├─ Module 1: 订单评审与交期承诺 [本期实现]                │
│   ├─ Module 2: 需求预测与计划 [后期]                        │
│   ├─ Module 3: 供应与采购协同 [后期]                        │
│   ├─ Module 4: 生产排程与执行 [后期]                        │
│   ├─ Module 5: 风险监控与应急 [后期]                        │
│   └─ Module 6: 会议协同 [后期]                              │
└────────────────────────────┬────────────────────────────────┘
                             │ Syscalls
┌────────────────────────────▼────────────────────────────────┐
│                         Kernel · Agent OS                   │
│                                                             │
│  Scheduler (编排)   IPC (事件总线)   VFS (状态抽象)         │
│  Signal (人工中断)  Process Mgr (Agent) Module Loader(Policy)│
│  Syslog (审计)                                              │
└────────────────────────────┬────────────────────────────────┘
                             │ Drivers
┌────────────────────────────▼────────────────────────────────┐
│              Hardware Abstraction · Drivers                 │
│  LLM Driver (Claude/OpenAI SDK)                             │
│  Storage Driver (SQLite + Memory + File)                    │
│  External System Driver (ERP/WMS/MES/Email adapters)        │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 数据流视图

```
外部事件源                     Kernel                     Domain
─────────                     ──────                     ──────

ERP 订单变更 ──┐
供应商邮件   ──┤
WMS 库存变化 ──┼──▶ External Driver ──▶ IPC ──▶ Scheduler ──▶ Workflow
MES 产能更新 ──┤                       │                       │
定时触发     ──┘                       │                       ▼
                                       │                    Policy Engine
人工决策 ──────────────────────────────┤                       │
                                       │                       ▼
                                       │                    Agent Runtime
                                       │                       │
                                       ▼                       ▼
                                   Event Log              State Store
                                  (SQLite)               (Memory + Snapshot)
                                       │
                                       ▼
                                   Observability
                                  (Traces + Metrics)
```

### 2.3 核心组件职责速览

| 组件 | 层级 | 职责 | 实现要点 |
|---|---|---|---|
| Scheduler | Kernel | 事件→工作流调度、Agent 资源分配 | async 事件循环 + 持久化状态机 |
| IPC (Event Bus) | Kernel | 所有通信都通过事件；发布订阅、持久化、重放 | 进程内 pub/sub + SQLite 持久化 |
| VFS (State) | Kernel | 统一状态读写接口；屏蔽底层存储 | 驱动接口 + 多实现 |
| Signal (HITL) | Kernel | 工作流挂起/恢复,等人工响应 | 特殊事件 + 状态持久化 |
| Process Mgr (Agent) | Kernel | Agent 生命周期、工具网关 | 包装 Claude Agent SDK |
| Module Loader (Policy) | Kernel | 策略函数注册与调用 | 代码级 registry |
| Syslog (Audit) | Kernel | 决策链追踪、可观测性 | 复用 Event Log,加视图 |
| LLM Driver | HAL | 统一 LLM 调用接口 | Claude SDK 主,OpenAI SDK 备 |
| Storage Driver | HAL | 存储抽象 | SQLite + Memory + File |
| External Driver | HAL | 外部系统适配 | 每个系统一个驱动 |

---

## 3. 基础设施层（Agent OS）设计

### 3.1 Scheduler（调度器）

#### 职责
- 监听事件总线,识别应触发的工作流
- 管理工作流的执行、暂停、恢复
- 调度 Agent 的执行(并发控制、资源配额)
- 工作流状态的持久化

#### 核心接口

```
register_workflow(name, trigger, steps)
start_workflow(workflow_name, input) → workflow_id
pause_workflow(workflow_id, reason)  # 挂起,等待外部事件
resume_workflow(workflow_id, signal_data)
query_workflow(workflow_id) → status, current_step, history
```

#### 实现要点
- 工作流用 **Python async 函数** 或 **TypeScript async 函数**定义,不引入 DSL
- 每一步执行后,工作流状态立即持久化到 Event Log
- 遇到 `await signal(...)` 自动挂起,释放进程资源
- 被信号唤醒时,从 Event Log 重建工作流状态继续执行

#### 不做什么
- 不提供可视化编排 UI(早期不需要)
- 不做分布式调度(单进程够用)
- 不引入 Temporal/Airflow

---

### 3.2 IPC / Event Bus(事件总线)

#### 职责
- 提供发布-订阅能力
- 事件持久化到 Event Log(同时写)
- 支持事件重放(恢复现场、调试)

#### 核心接口

```
publish(event)
subscribe(pattern, handler) → subscription
replay(from_event_id, to_event_id, handlers)
```

#### 事件结构(强制 schema)

```json
{
  "event_id": "uuid",
  "trace_id": "uuid",           // 一次业务处理的完整链路
  "parent_event_id": "uuid",    // 因果链
  "domain": "supply_chain",
  "module": "order_promise",    // 属于哪个子模块
  "type": "OrderReceived",
  "actor": {
    "kind": "system | agent | human | external",
    "id": "...",
    "name": "..."
  },
  "payload": { ... },           // 业务数据
  "context_ref": "state_version_xxx",  // 关联的状态版本
  "timestamp": "ISO-8601",
  "schema_version": "1.0"
}
```

**关键字段说明**:
- `trace_id`:贯穿整条因果链,用于回溯一个订单/一次决策的全过程
- `parent_event_id`:显式父子关系,便于构建决策树
- `actor`:区分事件来自谁,对审计和自进化都至关重要
- `context_ref`:关联到当时的状态快照,让"时间旅行"可行

#### 实现要点
- 进程内:Python `asyncio.Queue` / Node `EventEmitter`
- 持久化:SQLite(每个 Domain 一个文件,只追加表)
- 持久化必须是**同步**的:先写日志后发送,保证不丢

---

### 3.3 VFS(状态抽象层)

#### 职责
- 给 Domain 提供**统一的状态读写接口**
- 屏蔽底层是内存、SQLite 还是外部系统
- 支持挂载多个命名空间

#### 核心接口

```
read(path) → entity
write(path, event)              # 所有写都是事件,VFS 负责应用到状态
query(path_pattern, filters) → list
watch(path_pattern, callback)   # 状态变化订阅
mount(path, driver)             # 挂载存储驱动
```

#### 挂载示例

```
/orders/          → MemoryProjection(from event log)
/inventory/       → MemoryProjection(from event log)
/external/erp/    → ErpAdapter(read-only)
/external/wms/    → WmsAdapter(read-only)
/snapshots/       → FileSystemDriver
```

#### 实现要点
- **写永远是事件**:没有 `UPDATE`,只有"产生一个变化事件,状态层投影"
- **读从内存投影**:微秒级响应
- 投影用**应用层内存对象**(Python dict / JS object),不要用 Redis(多一层网络)
- **快照**:每 N 个事件或 M 分钟生成一次,加速启动

---

### 3.4 Signal(人工中断)

#### 职责
- 工作流到需要人工介入的节点,挂起并产生一个 Decision Task
- 持久化挂起现场
- 人响应后,以事件形式唤醒工作流

#### 核心接口

```
raise_signal(signal_type, data) → signal_id          # 从工作流内发出
wait_for_signal(signal_id) → response                 # 工作流挂起
respond_signal(signal_id, response)                   # 外部(通常是人)响应
list_pending_signals(filter) → list                   # 人机界面用
```

#### Decision Task 结构

```json
{
  "task_id": "uuid",
  "signal_id": "uuid",
  "workflow_id": "uuid",
  "domain": "supply_chain",
  "module": "order_promise",
  "trace_id": "uuid",
  "title": "高风险订单承诺审批",
  "context": {
    "order_id": "...",
    "customer": "...",
    "ai_recommendation": "空运 + 按期",
    "alternative_options": [...],
    "risk_level": "red",
    "reason": "..."
  },
  "decision_schema": {
    "options": ["approve_ai_recommendation", "choose_alternative", "reject", "request_info"],
    "required_fields": ["decision", "reason"]
  },
  "routing": {
    "role": "sales_director",
    "fallback_after_minutes": 120
  },
  "created_at": "..."
}
```

#### 实现要点
- Signal 本质是事件:`SignalRaised`、`SignalResponded` 都进 Event Log
- UI 不由 Kernel 提供,Kernel 只开放 API
- 超时升级用定时任务 + 再次 Signal

---

### 3.5 Process Manager(Agent 运行时)

#### 职责
- 加载 Agent 声明(spec)
- 管理 Agent 实例生命周期
- 工具调用网关(统一鉴权、记录、限流)
- 适配不同 LLM SDK

#### Agent Spec

```yaml
name: DeliveryOptionAgent
version: 1.0
sdk: claude_agent_sdk  # 或 openai_agent_sdk
model: claude-sonnet-4-6
purpose: |
  基于订单约束和可用方案,生成 3-5 个候选交付方案并说明理由
system_prompt: |
  (...)
tools:
  - simulate_delivery
  - get_logistics_options
  - get_outsourcing_capacity
input_schema:
  order_id: string
  constraints: object
output_schema:
  options:
    - method: string
      eta_date: date
      cost: number
      risk: enum
      reason: string
limits:
  max_iterations: 5
  max_tokens: 8000
  timeout_seconds: 60
```

#### 核心接口

```
register_agent(spec)
invoke_agent(agent_name, input, trace_id) → output
list_tools() → list
register_tool(tool_spec)
```

#### 工具网关

每个工具调用统一经过网关,做三件事:
1. **鉴权**:这个 Agent 有权调这个工具吗
2. **记录**:工具调用是事件,进 Event Log
3. **限流**:防止工具被 Agent 失控调用

工具本身是纯函数,不带副作用(除非显式声明)。副作用型工具(比如"发一封邮件")必须走 Signal 流程,不能 Agent 直接调。

---

### 3.6 Module Loader(策略引擎)

#### 职责
- 注册策略函数
- 按名称调用,返回决策结果
- 版本管理和策略回滚

#### 策略规范

```python
@policy("inventory_sufficiency", version="1.0")
def inventory_sufficiency(context: Context) -> Decision:
    """
    判断订单是否有足够库存
    输入: order, inventory_state
    输出: sufficient (bool), gap (dict[sku -> qty])
    """
    order = context.read("order")
    inventory = context.read("inventory")
    # 纯计算,无副作用
    return Decision(
        sufficient=...,
        gap=...,
        policy_version="1.0",
        confidence=1.0
    )
```

#### 核心接口

```
register_policy(name, version, fn)
evaluate(name, context, version="latest") → decision
list_policies(domain) → list
rollback_policy(name, to_version)
```

#### 设计约束(硬性)
- **策略必须是纯函数**(输入相同输出必定相同)
- **策略不能调用 Agent**(策略比 Agent 更"内核态")
- **策略不能有副作用**(不发事件、不写状态)
- 所有策略输出必须带 `policy_version` 字段

---

### 3.7 Syslog(审计与可观测性)

#### 职责
- 事件检索与过滤
- traceId 下的完整决策链回放
- 关键指标统计

#### 核心接口

```
trace(trace_id) → DecisionChain    # 获取完整决策链
explain(entity_id) → Explanation    # 解释某个实体的当前状态怎么来的
query_events(filters) → list
metrics() → metrics_summary
```

#### Decision Chain 结构

```
trace_id: abc-123
events (time-ordered):
  1. OrderReceived (external) ── payload: {...}
  2. MaterialReadinessCalculated (policy: material_readiness v1.2)
     └─ input_state_ref: ...
     └─ output: {ready_date: "2026-05-10"}
  3. EarliestDeliveryCalculated (policy: earliest_delivery v1.0)
  4. DeliveryOptionsGenerated (agent: DeliveryOptionAgent v1.0)
     └─ tool_calls: [simulate_delivery × 3, get_logistics × 2]
     └─ output: [option_A, option_B, option_C]
  5. SignalRaised (signal: high_risk_approval)
  6. SignalResponded (human: sales_director_zhang)
     └─ decision: option_B
     └─ reason: "客户关系优先,成本接受"
  7. CommitmentCreated
```

这份数据**就是未来自进化的燃料**。本期不做自进化,但数据模型必须这样设计。

---

## 4. 第一个 Domain:产供销协同

### 4.1 Domain 概述

**名称**:产供销协同(Supply-Demand-Production Coordination)
**英文代号**:`sdp_coord`
**业务范围**:覆盖从需求预测、订单承诺、供应协同、生产排程,到风险监控、会议协同的全链路

### 4.2 模块划分与优先级

| 编号 | 模块 | 核心能力 | 实现优先级 |
|---|---|---|---|
| M1 | 订单评审与交期承诺 | 订单可承诺性计算、候选方案生成、审批流 | **本期实现** |
| M2 | 需求预测与计划 | ABC 分类预测、人工修正、滚动计划 | P1(下期) |
| M3 | 供应与采购协同 | 长中短周期物料策略、供应商 ETA 跟踪、风险预警 | P1(下期) |
| M4 | 生产排程与执行 | 产能约束排程、齐套检查、异常处理 | P2 |
| M5 | 风险监控与应急 | 红黄绿风险分级、应急 playbook | P2 |
| M6 | 会议协同(月/周/日) | 简报生成、异常清单、决议追踪 | P2 |

### 4.3 Domain 级核心实体

以下实体是**整个 Domain 共享**的主数据,各模块读写。

| 实体 | 说明 | 关键字段 |
|---|---|---|
| `Customer` | 客户 | id, name, priority_tier, credit_terms |
| `SKU` | 产品 | id, code, name, abc_class, bom_id |
| `BOM` | 物料清单 | id, sku_id, version, items |
| `Material` | 物料 | id, code, name, lead_time_days, supply_type(long/mid/short) |
| `Supplier` | 供应商 | id, name, risk_level, rating |
| `Inventory` | 库存 | sku_id, warehouse_id, available, allocated, in_transit |
| `Order` | 订单 | id, customer_id, lines, required_date, priority, status |
| `OrderLine` | 订单行 | id, order_id, sku_id, qty, committed_date, status |
| `PurchaseOrder` | 采购单 | id, supplier_id, material_id, qty, eta, status |
| `ProductionOrder` | 生产订单 | id, sku_id, qty, planned_start, planned_end, line_id |
| `Capacity` | 产能 | production_line_id, week, planned_hours, available_hours |
| `LogisticsOption` | 物流方式 | code, transit_days, cost_per_unit, available_routes |
| `Commitment` | 订单承诺(系统产出核心) | order_line_id, committed_date, method, cost, risk, version |
| `RiskEvent` | 风险事件 | id, level, category, entity_ref, description, status |

### 4.4 Domain 级核心事件

这些事件**跨模块流动**,模块间通过事件协作而非直接调用:

**外部事件(External)**:
- `OrderReceived` / `OrderChanged` / `OrderCancelled`
- `SupplierETAUpdated`
- `InventoryChanged`
- `QualityIssueReported`
- `CapacityUpdated`
- `ProductionOrderStatusChanged`
- `ShipmentDeparted` / `ShipmentArrived`
- `CustomerForecastReceived`

**内部事件(Internal)**:
- `DemandForecastGenerated` (M2)
- `MaterialReadinessCalculated` (M3/M4)
- `EarliestDeliveryCalculated` (M1)
- `DeliveryOptionsGenerated` (M1)
- `RiskLevelChanged` (M5)
- `ProductionScheduleUpdated` (M4)
- `CommitmentCreated` / `CommitmentChanged` (M1)
- `MeetingBriefGenerated` (M6)

**命令事件(Command)**:
- `CommitOrder`
- `TriggerOutsourcing`
- `EscalateRisk`
- `RequestForecastAdjustment`

---

## 5. Module 1:订单评审与交期承诺(首个实现模块)

这是**第一个要做出来**的模块,本节写到工程可以直接动工的详细程度。

### 5.1 业务目标

接收订单后,系统在**秒级**内给出:
- 可否承诺该订单
- 若可承诺:最早交付日 + 建议的交付方案(方法/成本/风险)
- 若不可全量承诺:候选方案(分批、延期、快船、空运、外协)
- 若需人工决策:路由到合适角色,附 AI 建议和理由

**人参与的比例目标**:高风险 / 高金额 / 跨区订单必须人审;其余在灰度期内人工复核,逐步过渡到自动承诺。

### 5.2 业务流程(状态机)

```
OrderReceived
      │
      ▼
┌─────────────────┐
│ OrderUnderReview│ ←─ 工作流启动,加载上下文
└────────┬────────┘
         │
         ▼
   [inventory check]
         │
         ├─ sufficient ──▶ [direct commitment] ──▶ Committed
         │
         └─ insufficient
                │
                ▼
        [material readiness]
                │
                ▼
        [capacity check]
                │
                ▼
        [earliest delivery calc]
                │
                ▼
      [risk classify]
                │
                ├─ green ──▶ [auto commit recommended option] ──▶ Committed
                │
                └─ yellow/red
                       │
                       ▼
             [generate options (AI)]
                       │
                       ▼
               [approval routing]
                       │
                       ├─ auto approve ──▶ Committed
                       │
                       └─ human approval required
                              │
                              ▼
                        PendingApproval
                              │
                              ├─ approved ──▶ Committed
                              ├─ rejected ──▶ Rejected
                              └─ info needed ──▶ PendingInfo
```

### 5.3 核心工作流定义

```
Workflow: OrderPromiseReview
  Trigger: OrderReceived | OrderChanged
  Timeout: 60 seconds for auto path / unlimited for human path

  Steps:
    S1  load_order_context
        action: VFS.read multi-path (order, sku, customer, bom)
        output: context pack

    S2  check_inventory_sufficiency
        action: Policy.evaluate("inventory_sufficiency")
        output: sufficient (bool), gap

    S3  [if sufficient]
        action: generate direct commitment, go to S10

    S4  calculate_material_readiness
        action: Policy.evaluate("material_readiness_date")
        output: ready_date, critical_path

    S5  calculate_capacity_availability
        action: Policy.evaluate("capacity_check")
        output: earliest_start_date

    S6  calculate_earliest_delivery
        action: Policy.evaluate("earliest_delivery_date")
        output: earliest_delivery_date per logistics option

    S7  classify_risk
        action: Policy.evaluate("risk_classify")
        output: level (green/yellow/red), factors

    S8  generate_delivery_options
        action: Agent.invoke("DeliveryOptionAgent")
        input: context + S4-S7 outputs
        output: 3-5 options (ranked)

    S9  route_for_approval
        action: Policy.evaluate("approval_routing")
        output: auto / human, target_role

        [if human]
          action: Signal.raise("order_approval") and wait
          on_response: go to S10
        [else]
          action: pick top-ranked option, go to S10

    S10 create_commitment
        action: emit CommitmentCreated event
        action: emit downstream execution commands
        status: Committed
```

### 5.4 本模块使用的策略

| 策略名 | 功能 | 输入 | 输出 |
|---|---|---|---|
| `inventory_sufficiency` | 库存是否充足 | order, inventory | sufficient, gap |
| `material_readiness_date` | 物料齐套日 | order, bom, po, supplier_eta | ready_date, critical_path |
| `capacity_check` | 产能可用性 | order, capacity, existing_schedule | earliest_start_date |
| `earliest_delivery_date` | 最早可交付日 | ready_date, start_date, logistics_options | per-option eta |
| `risk_classify` | 风险分级 | order, supply_state, customer | level (green/yellow/red), factors |
| `abc_classify` | 产品分级 | sku, sales_history | A/B/C |
| `approval_routing` | 审批路径 | order value, risk, customer tier | auto / role |
| `capacity_utilization_policy` | 产能利用率策略 | current_utilization | auto / recommend / require_approval |

**实现规范**:每个策略一个 Python 文件(`policies/inventory_sufficiency.py`),自带单元测试,输入输出结构化(Pydantic model)。

### 5.5 本模块使用的 Agent

#### Agent 1: DeliveryOptionAgent(核心)

```yaml
name: DeliveryOptionAgent
purpose: 基于已计算的约束,生成候选交付方案并说明理由
inputs:
  - order context (customer, priority, required_date)
  - material_readiness (from S4)
  - capacity_availability (from S5)
  - earliest_delivery per option (from S6)
  - risk_factors (from S7)
  - customer_constraints (cost, urgency)
tools:
  - simulate_delivery(option) → simulated_timeline
  - get_logistics_options(origin, dest) → available_methods
  - get_outsourcing_capacity(sku) → feasibility
  - estimate_cost(option) → cost_breakdown
outputs:
  ranked_options:
    - method: "air | express_sea | standard_sea | outsourcing | split_shipment"
      committed_date: date
      cost: number
      cost_delta_vs_baseline: number
      risk: green/yellow/red
      pros: [...]
      cons: [...]
      reason: "..."
constraints:
  - 不做数值计算(策略已经算好给它)
  - 只做方案组合、排序、解释
```

#### Agent 2: ExceptionExplainerAgent

```yaml
name: ExceptionExplainerAgent
purpose: 当订单出现异常(延期/风险升级/成本超标)时,生成给人看的解释
inputs:
  - trace_id of the order
tools:
  - get_trace(trace_id)
  - get_related_events(entity_id)
outputs:
  summary: natural language
  root_cause: key bottleneck node
  recommended_actions: [...]
```

#### Agent 3: ApprovalBriefAgent

```yaml
name: ApprovalBriefAgent
purpose: 给人工审批生成决策简报
inputs:
  - order context
  - delivery_options
  - risk_factors
outputs:
  brief: structured card
    - what we're asking
    - why it needs your attention
    - AI recommendation + confidence
    - alternatives with trade-offs
    - suggested reasoning path
```

**Agent 设计原则再次强调**:
- 粒度小,每个做一件清楚的事
- 无状态(每次 invoke 独立)
- 不做数值计算(交给策略)
- 输出必须结构化(便于下游使用)

### 5.6 数据模型补充

除 Domain 级实体外,本模块产生的关键实体:

```sql
-- Order Promise 相关(概念层,实现时落内存投影 + SQLite 持久化)

Commitment:
  id: uuid
  order_line_id: uuid
  version: int                    -- 承诺可能被修改,有版本
  committed_date: date
  method: string                  -- air/express_sea/...
  cost_estimate: decimal
  risk_level: enum
  generated_by: enum              -- auto / ai_recommended / human_approved
  reason: text
  created_at: timestamp
  supersedes: uuid                -- 指向前一个版本
  ai_recommendation_snapshot: json  -- 关键! AI 建议被完整快照
  human_decision: json             -- 若有人工决策,记录全过程

ApprovalTask:
  task_id: uuid
  order_id: uuid
  created_at: timestamp
  routed_to_role: string
  assigned_to: uuid (nullable)
  status: enum (pending/in_review/decided/timeout)
  ai_recommendation: json
  alternatives: json
  decision: json (nullable)
  decision_made_at: timestamp (nullable)
  decision_made_by: uuid (nullable)
```

### 5.7 外部系统集成

Module 1 依赖以下外部系统:

| 系统 | 方向 | 用途 | 适配方式 |
|---|---|---|---|
| ERP | 双向 | 订单主数据、库存、BOM、采购状态 | 标准 API/消息队列 |
| WMS | 读 | 实时库存状态 | API 轮询 + 变更推送 |
| 物流系统 | 读 | 在途、时效基准 | API |
| 邮件系统 | 读 | (M3 使用,M1 暂不) | - |
| 客户协同平台 | 写 | 承诺回传 | API |

**适配器开发规范**:
- 每个系统一个 Driver(`drivers/erp/`、`drivers/wms/` 等)
- Driver 的职责是**把外部变化翻译成事件**,反过来把事件翻译成外部 API 调用
- 业务代码**不直接**调用外部系统 API

### 5.8 用户界面需求

本模块需要 3 个核心界面:

**1. 订单承诺概览**
- 今日承诺订单列表(状态、风险、AI 建议、最终结果)
- 按模块筛选、按状态筛选、按客户筛选
- 点开任一订单,看完整决策链(调用 Syslog.trace)

**2. 审批工作台**
- Pending approval 任务列表(来自 Signal 层)
- 每条任务展示 ApprovalBriefAgent 生成的简报
- 审批操作(通过 / 选其他方案 / 拒绝 / 要求补充信息)
- 审批后系统自动推进流程

**3. 决策详情页**
- 给定一个订单,看完整决策链(来自 Syslog)
- 可视化因果链(Timeline 视图)
- 展示 AI 建议 vs 实际结果(本期只记录,不做对比分析)

**前端实现**:Next.js / React + Tailwind(快速原型),通过 REST/SSE 和 Kernel 通信。

### 5.9 验收标准

**功能验收**(全部 Pass 视为 M1 完成):

- [ ] F1 新订单到达 → 10 秒内生成承诺或 Pending approval 任务
- [ ] F2 库存充足订单能自动承诺
- [ ] F3 库存不足订单能进入齐套→产能→最早交付日计算链路
- [ ] F4 DeliveryOptionAgent 能生成至少 3 个候选方案,带理由和成本
- [ ] F5 高风险订单能触发人工审批流,Signal 正确挂起/恢复
- [ ] F6 审批通过后,生成 Commitment 并下发执行任务
- [ ] F7 订单变更(OrderChanged)能触发重新评审
- [ ] F8 承诺记录版本化,可查历史
- [ ] F9 任意订单的 trace 可完整回溯(决策链可视化)
- [ ] F10 人工 override 的数据完整保留(AI 建议 + 人决策 + 理由)

**非功能验收**:
- [ ] P1 单进程日处理 10000+ 事件稳定
- [ ] P2 自动承诺 p95 < 5 秒
- [ ] P3 审批任务创建 p95 < 2 秒
- [ ] P4 崩溃重启后,工作流从上次挂起点准确恢复
- [ ] P5 任意事件可重放,结果一致

---

## 6. Module 2-6:其余模块概要设计

本期不实现,但先进 PRD,避免未来返工。

### 6.1 Module 2:需求预测与计划

**核心能力**:
- ABC 分类预测(A:模型+人审、B:滚动预测、C:安全库存)
- 人工修正(±10% 范围内、超出需审批)
- 滚动 4.5 个月需求计划
- 客户 Forecast 吸收

**关键事件**:
- `CustomerForecastReceived`
- `DemandForecastGenerated`
- `DemandForecastAdjusted`

**关键策略**:
- `abc_classify`(已在 M1)
- `forecast_baseline`(按 ABC 选不同算法)
- `forecast_adjustment_approval`

**关键 Agent**:
- `CustomerDemandSignalExtractor`(读邮件、招标、询单)
- `ForecastExplainer`(解释预测变化)

### 6.2 Module 3:供应与采购协同

**核心能力**:
- 长/中/短周期物料不同补货逻辑
- 供应商 ETA 实时跟踪
- 供应风险红黄绿
- 替代料、替代供应商切换

**关键事件**:
- `SupplierETAUpdated`(从邮件/系统抽取)
- `MaterialShortageDetected`
- `AlternativeMaterialActivated`

**关键策略**:
- `material_reorder_trigger`
- `supplier_risk_classify`
- `alternative_selection`

**关键 Agent**:
- `SupplierEmailExtractor`(核心:邮件 → 结构化事件)
- `PurchaseRecommendAgent`

### 6.3 Module 4:生产排程与执行

**核心能力**:
- 产能约束下排程
- 齐套检查(进厂即排产)
- 异常处理(缺料、质量、设备)

**关键事件**:
- `ProductionOrderCreated`
- `ProductionScheduleUpdated`
- `ProductionAnomalyReported`

**关键策略**:
- `production_scheduling`(FCFS、优先级、产能约束)
- `material_pick_feasibility`

**关键 Agent**:
- `ProductionAnomalyExplainer`

### 6.4 Module 5:风险监控与应急

**核心能力**:
- 跨模块风险汇总
- 红黄绿分级 + 自动升级
- 应急 playbook

**关键事件**:
- `RiskEventRaised`
- `RiskLevelChanged`
- `EmergencyPlaybookTriggered`

**关键策略**:
- `risk_aggregation`(跨事件聚合)
- `escalation_routing`

**关键 Agent**:
- `RiskSummarizer`
- `PlaybookRecommender`

### 6.5 Module 6:会议协同

**核心能力**:
- 月会:场景模拟、4.5 个月缺口、财务影响
- 周会:滚动冲突、预测偏差、供应风险
- 日会:当天异常、缺料、运输变化

**关键事件**:
- `MeetingBriefGenerated`
- `MeetingDecisionRecorded`
- `ActionItemCreated`

**关键 Agent**:
- `MonthlyBriefAgent`
- `WeeklyBriefAgent`
- `DailyAnomalyAgent`

**关键设计**:会议简报是 Agent 生成的"候选",人确认后成为正式文档;会议决议是**事件**,不是文档——因为决议要驱动后续动作。

---

## 7. Traces 与 Observability 设计(为未来自进化做准备)

这一章**极其重要**。本期不做自进化,但如果 Traces 设计不到位,未来做自进化时要推倒重来。

### 7.1 设计原则

1. **每个决策必须可回溯**:给定任意 entity/订单,能还原所有历史决策
2. **每个决策有完整上下文**:输入状态、使用的策略版本、Agent 版本、工具调用
3. **人的介入被完整捕获**:AI 建议什么、人决定什么、为什么
4. **结果反馈必须回灌**:真实交付日、真实成本、真实风险事件都要以事件形式回到系统

### 7.2 数据模型(Trace Schema)

```
Trace:
  trace_id: uuid
  root_event: event_ref
  entity_refs: [order_ids, commitment_ids, ...]
  created_at, closed_at
  status: active / closed / aborted

TraceEvent(扩展自 Event):
  event_id, trace_id, parent_event_id
  actor: {kind, id, name, version}
  decision_type: enum (state_read, state_write, policy_eval, agent_invoke, tool_call, signal, human_decision, external_fetch)
  inputs_snapshot: json                -- 决策时用到的所有输入
  outputs: json                        -- 决策结果
  policy_version / agent_version / tool_version: string
  confidence: number (nullable)
  duration_ms: number
  cost_tokens: number (for LLM calls)
  metadata: json

DecisionChain(视图,从 trace + events 构建):
  -- 不存实体,运行时构建
  -- 用 parent_event_id 还原因果树
```

### 7.3 必须采集的关键数据

**"黄金四件套"**(未来自进化的核心燃料):

| 数据 | 说明 | 采集时机 |
|---|---|---|
| AI 建议快照 | Agent 每次输出的完整结果,含候选方案和理由 | Agent 调用结束 |
| 人工决策 | 人审批时选了什么、改了什么、为什么 | Signal 响应时 |
| 策略输出 | 策略函数的输入输出、版本号 | 策略调用时 |
| 真实结果 | 订单实际交付日、实际成本、实际风险发生 | 外部回灌事件 |

### 7.4 Observability 接口(本期必须有)

```
// 最基础的三个查询能力
GET /traces/{trace_id}                    → full decision chain
GET /entities/{entity_id}/history         → all events affecting this entity
GET /decisions/stats?filter=...           → basic metrics

// 面向自进化准备的数据出口(本期不做消费方,但先开放数据)
GET /ai-vs-human/diff?period=...          → 所有 AI 建议 vs 人工决策的差异
GET /commitments/vs-actual?period=...     → 承诺 vs 实际
GET /policies/{name}/usage                → 策略被调用统计
```

### 7.5 结果回灌(极重要)

**必须建立"真实世界结果回到系统"的机制**:

| 结果类型 | 来源 | 事件类型 |
|---|---|---|
| 订单实际交付 | WMS/物流 | `OrderActuallyDelivered` |
| 实际成本 | 财务 | `OrderCostSettled` |
| 质量问题 | 售后 | `CustomerComplaintReceived` |
| 合规问题 | 合规 | `ComplianceIssueRaised` |

每个结果事件必须**用 order_id 关联到原始承诺**,这样才能计算"这次承诺对不对"。

**没有这个回路,所有 trace 都是孤立的,永远学不到东西**。

### 7.6 技术实现

- **存储**:所有 trace 数据就是事件,复用 Event Log(SQLite)
- **查询**:SQLite 索引 + 内存视图
- **可视化**:本期用最简单的 JSON 展示 + timeline UI;未来可接 Grafana/Jaeger
- **导出**:提供 `/export/traces` 接口,后期自进化系统能订阅

---

## 8. 分阶段交付计划

### 8.1 阶段划分

**阶段定位**:以"第一条业务价值闭环跑通"为目标,不追求全功能。

| 阶段 | 时长 | 目标 | 交付物 |
|---|---|---|---|
| **Phase 0** | 2 周 | 架构骨架 | Kernel 七大组件最小实现 |
| **Phase 1** | 4 周 | Module 1 业务跑通 | 订单承诺自动化主路径 |
| **Phase 2** | 3 周 | 人在回路 + 审计 | 审批流、Trace 可视化 |
| **Phase 3** | 3 周 | 稳定性 + 真实接入 | 接入真实 ERP/WMS、灰度运行 |
| **Phase 4** | 2 周 | 加固与优化 | 性能、可靠性、文档 |

**总计**:14 周,约 3.5 个月。

### 8.2 Phase 0:架构骨架(Week 1-2)

**目标**:跑通一个**最小的端到端 demo**——从事件进来,经过策略计算、Agent 调用,到事件出去。业务逻辑可以是假的,架构必须是真的。

**交付物**:
- [ ] 项目工程初始化(Python 或 TypeScript,二选一,全项目统一)
- [ ] SQLite Event Log 层(append、query、subscribe)
- [ ] 内存状态投影框架(Entity + Projection)
- [ ] Event Bus 进程内 pub/sub
- [ ] Scheduler:能跑 async 工作流,能挂起恢复
- [ ] Agent Runtime:调通 Claude Agent SDK,一个 mock agent 能跑
- [ ] Policy Engine:注册、调用、版本
- [ ] Signal:能挂起工作流等待 HTTP 响应
- [ ] Syslog:traceId 贯穿,能查询
- [ ] 一个 "hello world" Domain:接事件 → 策略 → agent → 出事件

**验证**:demo 能跑 1000 个事件不崩,trace 能看到完整链路。

### 8.3 Phase 1:Module 1 业务主路径(Week 3-6)

**目标**:订单承诺的**自动化路径**跑通(不含人工审批)。

**交付物**:
- [ ] Domain 实体和事件定义
- [ ] Module 1 的 8 个核心策略(按 5.4 节)
- [ ] 3 个核心 Agent(按 5.5 节)
- [ ] OrderPromiseReview 工作流
- [ ] Mock 的 ERP/WMS 适配器(读测试数据)
- [ ] 单元测试 + 至少 20 个集成测试场景

**验证**:
- 喂一批模拟订单(含不同类型:库存充足、不足、高风险),系统能正确分流
- DeliveryOptionAgent 输出合理的候选方案(人肉 review 50 个样本)
- 所有决策 trace 完整

### 8.4 Phase 2:人在回路 + 审计(Week 7-9)

**目标**:把高风险订单走通人工审批流,并提供完整的决策可视化。

**交付物**:
- [ ] Signal 机制完整(超时、升级、多人协同)
- [ ] Approval Task API
- [ ] 审批工作台 UI(Next.js 最小版)
- [ ] 决策详情页(timeline 可视化)
- [ ] Trace 查询 API + 基础指标看板
- [ ] ApprovalBriefAgent、ExceptionExplainerAgent

**验证**:
- 完整跑通高风险订单审批流(5 个样本)
- 审批工作台可用,决策可追溯

### 8.5 Phase 3:真实接入 + 灰度(Week 10-12)

**目标**:接入至少一个真实外部系统,开始小规模生产灰度。

**交付物**:
- [ ] 真实 ERP 适配器(读订单、库存、BOM)
- [ ] 结果回灌通道(至少订单实际交付事件能进来)
- [ ] 灰度开关:10% 订单走系统、90% 走原流程
- [ ] 双写对照:系统建议 vs 人工实际决策的差异数据采集
- [ ] 值班与告警(关键事件超时、工作流卡死)

**验证**:
- 生产环境 1-2 周稳定运行
- 至少 100 个真实订单走过系统
- 差异数据完整

### 8.6 Phase 4:加固(Week 13-14)

**目标**:为扩展到 Module 2-6 做准备。

**交付物**:
- [ ] 性能压测(单机 10000 事件/日稳定)
- [ ] 故障注入测试(进程重启、SQLite 损坏恢复)
- [ ] 运维文档、API 文档、Domain 开发指南
- [ ] 为 Module 2 开发预留的接入点 review

### 8.7 里程碑

| 里程碑 | 时间 | 标志 |
|---|---|---|
| M0:骨架可运行 | 第 2 周末 | Hello world demo 跑通 |
| M1:自动承诺 | 第 6 周末 | 模拟订单能自动跑出承诺 |
| M2:人工审批 | 第 9 周末 | 审批流完整可用 |
| M3:生产灰度 | 第 12 周末 | 真实订单开始接入 |
| M4:稳定运行 | 第 14 周末 | 可移交给业务方使用 |

---

## 9. 技术选型决策清单

| 领域 | 选型 | 理由 | 替代方案(放弃原因) |
|---|---|---|---|
| 主语言 | Python(推荐)或 TypeScript | Python 生态对 AI 友好;TS 适合前后端统一 | Go/Rust(生态和开发速度不匹配) |
| Agent SDK | Claude Agent SDK 主 | 长上下文和工具调用稳定 | OpenAI SDK 备用 |
| 事件日志存储 | SQLite WAL 模式 | 嵌入、零运维、单文件备份 | Postgres(重)、Kafka(过度) |
| 当前状态 | 进程内内存投影 | 微秒读取,崩溃从事件重建 | Redis(多一层网络) |
| 大对象/附件 | 本地文件系统 | 简单、直接 | 对象存储(本期不需要) |
| 事件总线 | 进程内 pub/sub | 零依赖 | Kafka/NATS(未来再说) |
| 工作流引擎 | async 函数 + 持久化状态 | 代码即配置,简单 | Temporal(重)、DSL(复杂) |
| 策略引擎 | 代码级 registry + 纯函数 | 可测试、可 review | Drools(规则还太少)、DSL(学习成本) |
| 审计存储 | 复用 Event Log | 事件本身就是审计 | 独立日志系统(冗余) |
| 前端 | Next.js + Tailwind | 原型快速 | 纯 React(多一层搭建) |
| 部署形态 | 单进程 + 单数据目录 | 真正的轻量 | K8s(过度) |
| 监控 | OpenTelemetry | 标准化,未来可接任何后端 | 自定义(不开放) |

---

## 10. 非功能需求

### 10.1 性能

- 自动承诺路径:p95 < 5 秒(从事件到 Commitment 生成)
- 审批任务创建:p95 < 2 秒
- 单机日处理能力:10000+ 事件稳定
- 内存占用:< 4GB(10 万订单 + 1 年事件)

### 10.2 可靠性

- 进程崩溃后,工作流从上次挂起点**准确恢复**
- SQLite 损坏:能从最近快照 + 增量事件重建
- 外部系统故障:适配器重试 + 降级(不影响核心流程)
- **零数据丢失**:事件先持久化后发送

### 10.3 可观测性

- 每个事件有 traceId
- 每个工作流有 workflowId
- 关键指标暴露(承诺速度、审批时长、Agent 调用量、成本)
- 日志结构化(JSON),便于未来接 ELK/Loki

### 10.4 可扩展性

- 新 Domain 接入**不改 Kernel 代码**
- 新 Agent/策略接入**只加文件,不改 registry 核心**
- 未来从单机扩到多机:**只改 IPC 驱动和存储驱动**,上层不动

### 10.5 安全与权限

- 工具调用统一经过网关鉴权
- 人工审批的角色权限可配置
- 敏感字段(客户信息、成本)支持脱敏
- 审计不可篡改(事件只追加)

---

## 11. 风险与应对

| 风险 | 可能性 | 影响 | 应对 |
|---|---|---|---|
| Agent SDK 能力边界 | 中 | 中 | 通过 Driver 层隔离,随时可换 SDK |
| 业务规则过于复杂难以编码 | 高 | 高 | 先做 20% 高频规则,其余走人工;不追求一次性全覆盖 |
| 外部系统数据质量差 | 高 | 中 | 适配器层做数据校验和清洗,异常数据进异常队列 |
| 用户不信任 AI 建议 | 高 | 高 | 前期强制人审,逐步放开;每次建议都给理由 |
| Trace 数据增长过快 | 中 | 中 | 分 Domain SQLite 文件,定期归档 |
| 团队对事件驱动不熟悉 | 中 | 中 | 阶段 0 做充分的架构培训和 demo |
| 业务方频繁改需求 | 高 | 高 | 策略版本化,保留回滚能力;新需求走新策略版本 |
| LLM 成本超预期 | 中 | 中 | 按 Agent 设 token 配额;便宜任务用小模型;结果缓存 |

---

## 12. 附录

### 12.1 术语表

| 术语 | 定义 |
|---|---|
| Domain | 一个完整的业务领域,如"产供销协同" |
| Module | Domain 下的一个功能模块 |
| Event | 系统中流动的信号,所有事情都是事件 |
| Workflow | 由事件触发的、包含若干步骤的业务流程 |
| Policy | 确定性规则函数,输入状态输出决策 |
| Agent | 一个带 LLM 的执行单元,做 AI 擅长的事 |
| Signal | 工作流挂起等待外部(通常是人)响应的机制 |
| Trace | 一次业务处理的完整因果链 |
| Commitment | 订单承诺(本 Domain 的核心产出) |
| Projection | 从事件流投影出的当前状态视图 |

### 12.2 目录结构建议

```
sct/
├── kernel/                          # 基础设施
│   ├── scheduler/
│   ├── event_bus/
│   ├── vfs/
│   ├── signal/
│   ├── process_mgr/                 # agent runtime
│   ├── module_loader/               # policy engine
│   └── syslog/
├── drivers/                         # HAL
│   ├── llm/
│   │   ├── claude_agent.py
│   │   └── openai_agent.py
│   ├── storage/
│   │   ├── sqlite.py
│   │   └── memory.py
│   └── external/
│       ├── erp/
│       ├── wms/
│       └── email/
├── domains/
│   └── sdp_coord/                   # 产供销协同
│       ├── entities/
│       ├── events/
│       ├── modules/
│       │   ├── order_promise/       # Module 1
│       │   │   ├── policies/
│       │   │   ├── agents/
│       │   │   ├── workflows/
│       │   │   └── tests/
│       │   ├── demand_forecast/     # Module 2 (后期)
│       │   └── ...
│       └── shared/
├── ui/                              # 前端
│   ├── pages/
│   └── components/
├── data/                            # 运行时数据目录
│   ├── events/                      # SQLite 事件库
│   ├── snapshots/                   # 状态快照
│   └── attachments/                 # 附件
├── config/
│   └── domains.yaml
├── tests/
└── docs/
    ├── ARCHITECTURE.md
    └── DOMAIN_GUIDE.md
```

### 12.3 关键决策日志(供后续回顾)

1. **为什么用事件溯源而不是传统 CRUD**:可回放、可审计,为自进化打基础
2. **为什么用 SQLite 而不是 Postgres**:零运维,业务量 3 年内不会达到 Postgres 才能解决的规模
3. **为什么 Agent 无状态**:状态在 Agent 里,多 Agent 协作和调试都做不了
4. **为什么策略是纯函数**:可测试、可版本化、可回滚
5. **为什么不做 Evolution Engine**:基础不稳谈不上进化;先把 Traces 做好,进化是下一阶段的事

---

**文档结束**

下一步行动:工程团队 review 本文档,提出具体实现细节问题;确认后进入 Phase 0 开发。
