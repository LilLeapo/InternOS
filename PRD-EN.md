# AI-Native Supply Chain Control Tower · Product Requirements Document (PRD)

> **Codename**: Supply Control Tower (SCT)
> **Version**: v1.0 (Development Kickoff)
> **Status**: Architecture confirmed. Entering development phase.
> **Purpose**: Provide the engineering team with a complete guide from architecture to a shippable v1.

---

## Table of Contents

1. [Product Positioning and Core Thesis](#1-product-positioning-and-core-thesis)
2. [System Architecture](#2-system-architecture)
3. [Infrastructure Layer (Agent OS)](#3-infrastructure-layer-agent-os)
4. [First Domain: Supply-Demand-Production Coordination](#4-first-domain-supply-demand-production-coordination)
5. [Module 1: Order Review and Delivery Commitment (First Implementation)](#5-module-1-order-review-and-delivery-commitment-first-implementation)
6. [Modules 2-6: Outline Design](#6-modules-2-6-outline-design)
7. [Traces and Observability (Foundation for Future Self-Evolution)](#7-traces-and-observability-foundation-for-future-self-evolution)
8. [Phased Delivery Plan](#8-phased-delivery-plan)
9. [Technical Decisions](#9-technical-decisions)
10. [Non-Functional Requirements](#10-non-functional-requirements)
11. [Risks and Mitigations](#11-risks-and-mitigations)
12. [Appendix](#12-appendix)

---

## 1. Product Positioning and Core Thesis

### 1.1 What It Is

SCT is an **event-driven, stateful, rule-and-AI-hybrid, human-in-the-loop, fully auditable** business runtime, built to carry order-commitment-centric supply chain workflows.

### 1.2 What It Is Not

- **Not a general-purpose agent platform** — it does not compete with Dify, n8n, or LangGraph
- **Not an analytics dashboard** — it is a decision system, not an observation system
- **Not an RPA tool** — RPA does not solve the problems in this space
- **Not a chatbot**

### 1.3 Core Thesis

> Decompose the **order commitment mechanism** — currently scattered across meetings, documents, and tribal knowledge — into **computable, explainable, accountable** system capabilities. Let machines handle deterministic computation, let AI handle information translation and recommendation generation, let humans handle uncertain and high-stakes decisions.

### 1.4 Design Principles

| Principle | Meaning |
|---|---|
| **Event-driven** | Every external signal, internal change, and human action is an event. No polling, no batch jobs. |
| **State and execution separated** | Business state lives in the Runtime. Agents, policies, and workflows are stateless executors. |
| **Rules and AI split cleanly** | Thresholds, classification, constraint math → rule engine. Information extraction, explanation, recommendation → AI. |
| **Humans are first-class** | Human decisions enter the system as events, structurally equivalent to AI outputs. |
| **Everything is traceable** | Every decision has a full causal chain. Any historical state is reconstructible. |
| **Lightweight, zero external deps** | Single process + single data directory to run. No middleware that requires ops. |

### 1.5 Reference Points

**Architectural inspiration**: Unix/Linux operating systems
**Business paradigm**: Order Promise Engine (SAP ATP/CTP-like, but lightweight and AI-native)
**Technical inspiration**: Event Sourcing + Actor Model + Embedded Database

---

## 2. System Architecture

### 2.1 Layered View

```
┌─────────────────────────────────────────────────────────────┐
│                    User Space · Domains                     │
│   Supply Chain Coordination Domain (6 modules)              │
│   ├─ Module 1: Order Review & Commitment [This release]     │
│   ├─ Module 2: Demand Forecast & Planning [Future]          │
│   ├─ Module 3: Supply & Procurement Coord [Future]          │
│   ├─ Module 4: Production Scheduling [Future]               │
│   ├─ Module 5: Risk Monitoring & Response [Future]          │
│   └─ Module 6: Meeting Coordination [Future]                │
└────────────────────────────┬────────────────────────────────┘
                             │ Syscalls
┌────────────────────────────▼────────────────────────────────┐
│                         Kernel · Agent OS                   │
│                                                             │
│  Scheduler (orchestration)   IPC (event bus)                │
│  VFS (state abstraction)     Signal (human interrupt)       │
│  Process Mgr (agent runtime) Module Loader (policy engine)  │
│  Syslog (audit & tracing)                                   │
└────────────────────────────┬────────────────────────────────┘
                             │ Drivers
┌────────────────────────────▼────────────────────────────────┐
│              Hardware Abstraction · Drivers                 │
│  LLM Driver (Claude/OpenAI Agent SDK)                       │
│  Storage Driver (SQLite + Memory + File)                    │
│  External System Driver (ERP/WMS/MES/Email adapters)        │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 Data Flow View

```
External Event Sources           Kernel                     Domain
──────────────────────           ──────                     ──────

ERP order changes  ──┐
Supplier emails    ──┤
WMS inventory      ──┼─▶ External Driver ─▶ IPC ─▶ Scheduler ─▶ Workflow
MES capacity       ──┤                        │                  │
Timer triggers     ──┘                        │                  ▼
                                              │              Policy Engine
Human decisions ──────────────────────────────┤                  │
                                              │                  ▼
                                              │              Agent Runtime
                                              │                  │
                                              ▼                  ▼
                                          Event Log         State Store
                                         (SQLite)        (Memory + Snapshot)
                                              │
                                              ▼
                                         Observability
                                       (Traces + Metrics)
```

### 2.3 Component Responsibility Overview

| Component | Layer | Responsibility | Implementation |
|---|---|---|---|
| Scheduler | Kernel | Event-to-workflow dispatch, agent resource allocation | Async event loop + persisted state machine |
| IPC (Event Bus) | Kernel | All communication via events; pub/sub, persistence, replay | In-process pub/sub + SQLite persistence |
| VFS (State) | Kernel | Unified state read/write; backend abstraction | Driver interface + multiple implementations |
| Signal (HITL) | Kernel | Suspend/resume workflows for human input | Event + state persistence |
| Process Mgr (Agent) | Kernel | Agent lifecycle, tool gateway | Wraps Claude Agent SDK |
| Module Loader (Policy) | Kernel | Policy registration and dispatch | Code-level registry |
| Syslog (Audit) | Kernel | Decision chain tracing, observability | Reuses Event Log with views |
| LLM Driver | HAL | Unified LLM invocation interface | Claude SDK primary, OpenAI SDK backup |
| Storage Driver | HAL | Storage abstraction | SQLite + Memory + File |
| External Driver | HAL | External system adapters | One driver per system |

---

## 3. Infrastructure Layer (Agent OS)

### 3.1 Scheduler

#### Responsibilities
- Listen to the event bus and identify workflows to trigger
- Manage workflow execution, suspension, and resumption
- Schedule agent execution (concurrency control, resource quota)
- Persist workflow state

#### Core Interface

```
register_workflow(name, trigger, steps)
start_workflow(workflow_name, input) → workflow_id
pause_workflow(workflow_id, reason)      # suspend, awaiting external event
resume_workflow(workflow_id, signal_data)
query_workflow(workflow_id) → status, current_step, history
```

#### Implementation Notes
- Workflows are defined as **Python or TypeScript async functions** — no DSL
- After every step, workflow state is immediately persisted to the Event Log
- Hitting `await signal(...)` suspends the workflow and releases process resources
- When woken by a signal, the workflow state is reconstructed from the Event Log

#### Out of Scope
- Visual workflow editor (not needed early)
- Distributed scheduling (single-process is sufficient)
- Temporal/Airflow (too heavy for our scale)

---

### 3.2 IPC / Event Bus

#### Responsibilities
- Provide pub/sub capability
- Persist events to the Event Log (synchronously)
- Support event replay for recovery and debugging

#### Core Interface

```
publish(event)
subscribe(pattern, handler) → subscription
replay(from_event_id, to_event_id, handlers)
```

#### Event Schema (enforced)

```json
{
  "event_id": "uuid",
  "trace_id": "uuid",             // full causal chain of a business transaction
  "parent_event_id": "uuid",      // explicit parent
  "domain": "supply_chain",
  "module": "order_promise",      // owning submodule
  "type": "OrderReceived",
  "actor": {
    "kind": "system | agent | human | external",
    "id": "...",
    "name": "..."
  },
  "payload": { ... },
  "context_ref": "state_version_xxx",  // snapshot pointer
  "timestamp": "ISO-8601",
  "schema_version": "1.0"
}
```

**Key field notes**:
- `trace_id` — spans the entire causal chain, used to trace an order or decision end-to-end
- `parent_event_id` — explicit parent-child lineage, makes decision tree construction trivial
- `actor` — distinguishes the source of every event; critical for audit and future self-evolution
- `context_ref` — points to the state snapshot at decision time; enables time-travel

#### Implementation Notes
- In-process: Python `asyncio.Queue` / Node `EventEmitter`
- Persistence: SQLite (one file per Domain, append-only table)
- Persistence is **synchronous** — write the log *before* dispatching, so we never lose events

---

### 3.3 VFS (State Abstraction Layer)

#### Responsibilities
- Provide a **unified state read/write interface** to domains
- Hide whether data lives in memory, SQLite, or an external system
- Support multiple mounted namespaces

#### Core Interface

```
read(path) → entity
write(path, event)              # every write is an event; VFS projects it
query(path_pattern, filters) → list
watch(path_pattern, callback)   # subscribe to state changes
mount(path, driver)             # attach a storage driver
```

#### Mount Example

```
/orders/        → MemoryProjection(from event log)
/inventory/     → MemoryProjection(from event log)
/external/erp/  → ErpAdapter(read-only)
/external/wms/  → WmsAdapter(read-only)
/snapshots/     → FileSystemDriver
```

#### Implementation Notes
- **Writes are always events** — no `UPDATE` semantics; produce an event, the projection applies it
- **Reads come from in-memory projections** — microsecond latency
- Projections live as application-level objects (Python dicts / JS objects) — no Redis (extra network hop)
- **Snapshots** — generated every N events or M minutes, used to speed up cold starts

---

### 3.4 Signal (Human Interrupt)

#### Responsibilities
- When a workflow reaches a point requiring human input, suspend and produce a Decision Task
- Persist the suspension state
- Resume the workflow via an event when the human responds

#### Core Interface

```
raise_signal(signal_type, data) → signal_id        # from inside a workflow
wait_for_signal(signal_id) → response              # workflow suspends here
respond_signal(signal_id, response)                # external (usually human) responds
list_pending_signals(filter) → list                # used by the UI
```

#### Decision Task Schema

```json
{
  "task_id": "uuid",
  "signal_id": "uuid",
  "workflow_id": "uuid",
  "domain": "supply_chain",
  "module": "order_promise",
  "trace_id": "uuid",
  "title": "High-risk order commitment approval",
  "context": {
    "order_id": "...",
    "customer": "...",
    "ai_recommendation": "Air freight + on-time",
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

#### Implementation Notes
- Signals are themselves events: `SignalRaised`, `SignalResponded` both go into the Event Log
- The UI is **not** part of the Kernel — only the API is
- Timeout and escalation are implemented with scheduled tasks that raise additional signals

---

### 3.5 Process Manager (Agent Runtime)

#### Responsibilities
- Load Agent specs
- Manage Agent instance lifecycle
- Tool invocation gateway (unified auth, logging, rate limiting)
- Abstract over different LLM SDKs

#### Agent Spec

```yaml
name: DeliveryOptionAgent
version: 1.0
sdk: claude_agent_sdk            # or openai_agent_sdk
model: claude-sonnet-4-6
purpose: |
  Given order constraints and available options, generate 3-5 ranked delivery
  plans with justifications.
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

#### Core Interface

```
register_agent(spec)
invoke_agent(agent_name, input, trace_id) → output
list_tools() → list
register_tool(tool_spec)
```

#### Tool Gateway

Every tool call passes through a gateway that does three things:
1. **Authorize** — is this agent permitted to call this tool?
2. **Record** — tool calls are events, logged to the Event Log
3. **Rate-limit** — prevent runaway agents from hammering tools

Tools are pure functions without side effects unless explicitly declared. Side-effectful tools (e.g. "send an email") must go through Signal — the agent cannot invoke them directly.

---

### 3.6 Module Loader (Policy Engine)

#### Responsibilities
- Register policy functions
- Dispatch by name, return decision results
- Version management and rollback

#### Policy Spec

```python
@policy("inventory_sufficiency", version="1.0")
def inventory_sufficiency(context: Context) -> Decision:
    """
    Determine whether an order has sufficient inventory.
    Input: order, inventory_state
    Output: sufficient (bool), gap (dict[sku -> qty])
    """
    order = context.read("order")
    inventory = context.read("inventory")
    # Pure computation, no side effects
    return Decision(
        sufficient=...,
        gap=...,
        policy_version="1.0",
        confidence=1.0
    )
```

#### Core Interface

```
register_policy(name, version, fn)
evaluate(name, context, version="latest") → decision
list_policies(domain) → list
rollback_policy(name, to_version)
```

#### Hard Constraints
- **Policies must be pure functions** — same input, same output
- **Policies cannot invoke agents** — policies sit closer to the kernel than agents
- **Policies cannot have side effects** — no publishing events, no writing state
- Every policy output must include `policy_version`

---

### 3.7 Syslog (Audit and Observability)

#### Responsibilities
- Event search and filtering
- Full decision chain replay by trace_id
- Key metrics aggregation

#### Core Interface

```
trace(trace_id) → DecisionChain       # full decision chain
explain(entity_id) → Explanation       # explain how an entity got its current state
query_events(filters) → list
metrics() → metrics_summary
```

#### Decision Chain Example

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
     └─ reason: "Customer relationship priority, cost acceptable"
  7. CommitmentCreated
```

This data is **the fuel for future self-evolution**. Self-evolution is out of scope for v1, but the data model must be built this way now.

---

## 4. First Domain: Supply-Demand-Production Coordination

### 4.1 Domain Overview

**Name**: Supply-Demand-Production Coordination
**Code**: `sdp_coord`
**Scope**: End-to-end — from demand forecasting through order commitment, supply coordination, production scheduling, risk monitoring, and meeting coordination.

### 4.2 Modules and Priorities

| # | Module | Core Capability | Priority |
|---|---|---|---|
| M1 | Order Review & Commitment | Commitment calculation, option generation, approval routing | **This release** |
| M2 | Demand Forecast & Planning | ABC-tiered forecasting, manual override, rolling plan | P1 (next) |
| M3 | Supply & Procurement | Long/mid/short cycle strategy, supplier ETA, risk alerts | P1 (next) |
| M4 | Production Scheduling | Capacity-constrained scheduling, readiness check, exceptions | P2 |
| M5 | Risk Monitoring & Response | Red/yellow/green risk classification, emergency playbooks | P2 |
| M6 | Meeting Coordination | Brief generation, exception lists, decision tracking | P2 |

### 4.3 Domain-Level Entities

Shared master data across modules:

| Entity | Description | Key Fields |
|---|---|---|
| `Customer` | Customer | id, name, priority_tier, credit_terms |
| `SKU` | Product | id, code, name, abc_class, bom_id |
| `BOM` | Bill of Materials | id, sku_id, version, items |
| `Material` | Raw material | id, code, name, lead_time_days, supply_type(long/mid/short) |
| `Supplier` | Supplier | id, name, risk_level, rating |
| `Inventory` | Stock | sku_id, warehouse_id, available, allocated, in_transit |
| `Order` | Order | id, customer_id, lines, required_date, priority, status |
| `OrderLine` | Order line | id, order_id, sku_id, qty, committed_date, status |
| `PurchaseOrder` | Purchase order | id, supplier_id, material_id, qty, eta, status |
| `ProductionOrder` | Production order | id, sku_id, qty, planned_start, planned_end, line_id |
| `Capacity` | Production capacity | production_line_id, week, planned_hours, available_hours |
| `LogisticsOption` | Shipping method | code, transit_days, cost_per_unit, available_routes |
| `Commitment` | Order commitment (core output) | order_line_id, committed_date, method, cost, risk, version |
| `RiskEvent` | Risk event | id, level, category, entity_ref, description, status |

### 4.4 Domain-Level Events

These events flow across modules; modules collaborate through events, not direct calls.

**External (from outside)**:
- `OrderReceived` / `OrderChanged` / `OrderCancelled`
- `SupplierETAUpdated`
- `InventoryChanged`
- `QualityIssueReported`
- `CapacityUpdated`
- `ProductionOrderStatusChanged`
- `ShipmentDeparted` / `ShipmentArrived`
- `CustomerForecastReceived`

**Internal (computed)**:
- `DemandForecastGenerated` (M2)
- `MaterialReadinessCalculated` (M3/M4)
- `EarliestDeliveryCalculated` (M1)
- `DeliveryOptionsGenerated` (M1)
- `RiskLevelChanged` (M5)
- `ProductionScheduleUpdated` (M4)
- `CommitmentCreated` / `CommitmentChanged` (M1)
- `MeetingBriefGenerated` (M6)

**Command (requesting an action)**:
- `CommitOrder`
- `TriggerOutsourcing`
- `EscalateRisk`
- `RequestForecastAdjustment`

---

## 5. Module 1: Order Review and Delivery Commitment (First Implementation)

This is the **first module to ship**. Detailed to the point where engineering can start.

### 5.1 Business Goal

Upon receiving an order, the system produces within seconds:
- Whether it can be committed
- If committable: the earliest delivery date + recommended fulfillment plan (method / cost / risk)
- If not fully committable: alternatives (split shipment, delay, express sea, air freight, outsourcing)
- If human input required: route to the right role with AI recommendation and reasoning

**Human involvement**: High-risk, high-value, or cross-region orders always require human approval. Other orders start with human review during rollout, then transition to automatic commitment.

### 5.2 State Machine

```
OrderReceived
      │
      ▼
┌─────────────────┐
│ OrderUnderReview│ ◀─ Workflow starts, loads context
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
                ├─ green ──▶ [auto-commit recommended option] ──▶ Committed
                │
                └─ yellow/red
                       │
                       ▼
             [generate options (AI)]
                       │
                       ▼
               [approval routing]
                       │
                       ├─ auto-approve ──▶ Committed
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

### 5.3 Core Workflow Definition

```
Workflow: OrderPromiseReview
  Trigger: OrderReceived | OrderChanged
  Timeout: 60 seconds for auto path, unlimited for human path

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

### 5.4 Policies Used by This Module

| Policy | Function | Input | Output |
|---|---|---|---|
| `inventory_sufficiency` | Is inventory sufficient | order, inventory | sufficient, gap |
| `material_readiness_date` | Material readiness date | order, bom, po, supplier_eta | ready_date, critical_path |
| `capacity_check` | Capacity availability | order, capacity, existing_schedule | earliest_start_date |
| `earliest_delivery_date` | Earliest deliverable date | ready_date, start_date, logistics_options | per-option eta |
| `risk_classify` | Risk level | order, supply_state, customer | level (green/yellow/red), factors |
| `abc_classify` | Product classification | sku, sales_history | A/B/C |
| `approval_routing` | Approval path | order value, risk, customer tier | auto / role |
| `capacity_utilization_policy` | Capacity utilization policy | current_utilization | auto / recommend / require_approval |

**Implementation standard**: One Python file per policy (e.g. `policies/inventory_sufficiency.py`), with unit tests, structured inputs/outputs (Pydantic models).

### 5.5 Agents Used by This Module

#### Agent 1: DeliveryOptionAgent (core)

```yaml
name: DeliveryOptionAgent
purpose: Generate ranked delivery plans with justifications, given pre-computed constraints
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
  - No numerical computation (policies provide the numbers)
  - Combine, rank, explain only
```

#### Agent 2: ExceptionExplainerAgent

```yaml
name: ExceptionExplainerAgent
purpose: Produce a human-readable explanation when an order hits an exception (delay, risk escalation, cost overrun)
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
purpose: Generate the decision brief shown to human approvers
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

**Agent design principles (repeated because they matter)**:
- Small-grained — one agent, one clear responsibility
- Stateless — each invocation is independent
- No numerical computation (that's the policy engine's job)
- Structured outputs (for downstream consumption)

### 5.6 Data Model Additions

On top of Domain-level entities, this module produces:

```sql
-- Commitment-related (conceptual; implemented as in-memory projection + SQLite persistence)

Commitment:
  id: uuid
  order_line_id: uuid
  version: int                       -- commitments can be revised
  committed_date: date
  method: string                     -- air / express_sea / ...
  cost_estimate: decimal
  risk_level: enum
  generated_by: enum                 -- auto / ai_recommended / human_approved
  reason: text
  created_at: timestamp
  supersedes: uuid                   -- pointer to previous version
  ai_recommendation_snapshot: json   -- CRITICAL: full AI recommendation captured
  human_decision: json                -- full human decision record if applicable

ApprovalTask:
  task_id: uuid
  order_id: uuid
  created_at: timestamp
  routed_to_role: string
  assigned_to: uuid (nullable)
  status: enum (pending / in_review / decided / timeout)
  ai_recommendation: json
  alternatives: json
  decision: json (nullable)
  decision_made_at: timestamp (nullable)
  decision_made_by: uuid (nullable)
```

### 5.7 External System Integration

Module 1 depends on:

| System | Direction | Purpose | Adapter |
|---|---|---|---|
| ERP | Read/Write | Order master, inventory, BOM, PO status | Standard API / message queue |
| WMS | Read | Real-time inventory | API polling + change push |
| Logistics | Read | In-transit status, baseline transit times | API |
| Email | Read | (M3 only, not M1) | - |
| Customer collaboration platform | Write | Commitment push-back | API |

**Adapter development rules**:
- One driver per system (e.g. `drivers/erp/`, `drivers/wms/`)
- Driver responsibility: **translate external changes into events**, and translate events into external API calls
- Business code **does not** call external systems directly

### 5.8 UI Requirements

Three core screens:

**1. Commitment Overview**
- Today's committed orders (status, risk, AI recommendation, final outcome)
- Filters by module / status / customer
- Click any order to see the full decision chain (Syslog.trace)

**2. Approval Workbench**
- Pending approval tasks (from the Signal layer)
- Each task displays the brief from ApprovalBriefAgent
- Actions: approve / pick alternative / reject / request more info
- On submit, the workflow resumes automatically

**3. Decision Detail Page**
- For a given order, show the full decision chain (from Syslog)
- Timeline visualization of the causal chain
- Display "AI recommendation vs actual outcome" (recorded in v1, analysis in future release)

**Frontend**: Next.js / React + Tailwind (fast prototyping); REST/SSE to the Kernel.

### 5.9 Acceptance Criteria

**Functional** (all must pass for M1 complete):

- [ ] F1 New order arrives → commitment or pending approval task within 10 seconds
- [ ] F2 Orders with sufficient inventory are auto-committed
- [ ] F3 Orders with insufficient inventory enter the readiness → capacity → earliest-delivery chain
- [ ] F4 DeliveryOptionAgent produces at least 3 options with reasoning and cost
- [ ] F5 High-risk orders trigger human approval with correct Signal suspend/resume
- [ ] F6 On approval, Commitment is created and execution commands are emitted
- [ ] F7 Order changes (OrderChanged) trigger re-evaluation
- [ ] F8 Commitments are versioned with queryable history
- [ ] F9 Any order's trace is fully recoverable (decision chain visualized)
- [ ] F10 Every human override preserves the full record (AI recommendation + human decision + reason)

**Non-Functional**:
- [ ] P1 Single process handles 10,000+ events/day stably
- [ ] P2 Auto-commitment p95 < 5 seconds
- [ ] P3 Approval task creation p95 < 2 seconds
- [ ] P4 On process restart, workflows resume from the exact suspension point
- [ ] P5 Any event is replayable with consistent results

---

## 6. Modules 2-6: Outline Design

Not implemented in v1, but documented now to avoid future rework.

### 6.1 Module 2: Demand Forecast and Planning

**Core capabilities**:
- ABC-tiered forecasting (A: model + human review; B: rolling forecast; C: safety stock)
- Human override (±10% auto-approved; beyond that requires approval)
- Rolling 4.5-month demand plan
- Absorb customer forecasts

**Key events**:
- `CustomerForecastReceived`
- `DemandForecastGenerated`
- `DemandForecastAdjusted`

**Key policies**:
- `abc_classify` (shared with M1)
- `forecast_baseline` (different algorithms per ABC class)
- `forecast_adjustment_approval`

**Key agents**:
- `CustomerDemandSignalExtractor` (reads emails, RFPs, inquiries)
- `ForecastExplainer` (explains forecast changes)

### 6.2 Module 3: Supply and Procurement Coordination

**Core capabilities**:
- Different replenishment logic for long/mid/short cycle materials
- Real-time supplier ETA tracking
- Red/yellow/green supply risk
- Alternative material / alternative supplier switching

**Key events**:
- `SupplierETAUpdated` (extracted from email/system)
- `MaterialShortageDetected`
- `AlternativeMaterialActivated`

**Key policies**:
- `material_reorder_trigger`
- `supplier_risk_classify`
- `alternative_selection`

**Key agents**:
- `SupplierEmailExtractor` (critical: email → structured events)
- `PurchaseRecommendAgent`

### 6.3 Module 4: Production Scheduling

**Core capabilities**:
- Scheduling under capacity constraints
- Readiness check (schedule once materials arrive)
- Exception handling (shortages, quality, equipment)

**Key events**:
- `ProductionOrderCreated`
- `ProductionScheduleUpdated`
- `ProductionAnomalyReported`

**Key policies**:
- `production_scheduling` (FCFS, priority, capacity constraints)
- `material_pick_feasibility`

**Key agents**:
- `ProductionAnomalyExplainer`

### 6.4 Module 5: Risk Monitoring and Response

**Core capabilities**:
- Cross-module risk aggregation
- Red/yellow/green classification with auto-escalation
- Emergency playbooks

**Key events**:
- `RiskEventRaised`
- `RiskLevelChanged`
- `EmergencyPlaybookTriggered`

**Key policies**:
- `risk_aggregation` (cross-event aggregation)
- `escalation_routing`

**Key agents**:
- `RiskSummarizer`
- `PlaybookRecommender`

### 6.5 Module 6: Meeting Coordination

**Core capabilities**:
- Monthly: scenario simulation, 4.5-month gap analysis, financial impact
- Weekly: rolling conflicts, forecast variance, supply risks
- Daily: today's exceptions, shortages, logistics changes

**Key events**:
- `MeetingBriefGenerated`
- `MeetingDecisionRecorded`
- `ActionItemCreated`

**Key agents**:
- `MonthlyBriefAgent`
- `WeeklyBriefAgent`
- `DailyAnomalyAgent`

**Key design point**: Meeting briefs are **AI-generated candidates**; humans confirm them to become formal documents. Meeting decisions are **events**, not documents — because decisions drive downstream actions.

---

## 7. Traces and Observability (Foundation for Future Self-Evolution)

This section matters a lot. Self-evolution is out of scope for v1, but **if the trace design is wrong now, self-evolution will require a rewrite later**.

### 7.1 Design Principles

1. **Every decision is traceable** — given any entity or order, all historical decisions can be recovered
2. **Every decision carries full context** — input state, policy version, agent version, tool calls
3. **Human interventions are captured completely** — what AI recommended, what human decided, why
4. **Real-world outcomes must flow back** — actual delivery dates, actual costs, actual risk events return to the system as events

### 7.2 Trace Schema

```
Trace:
  trace_id: uuid
  root_event: event_ref
  entity_refs: [order_ids, commitment_ids, ...]
  created_at, closed_at
  status: active / closed / aborted

TraceEvent (extends Event):
  event_id, trace_id, parent_event_id
  actor: {kind, id, name, version}
  decision_type: enum (state_read, state_write, policy_eval, agent_invoke,
                      tool_call, signal, human_decision, external_fetch)
  inputs_snapshot: json      -- all inputs used at decision time
  outputs: json               -- decision result
  policy_version / agent_version / tool_version: string
  confidence: number (nullable)
  duration_ms: number
  cost_tokens: number (for LLM calls)
  metadata: json

DecisionChain (view, constructed from trace + events):
  -- Not stored; reconstructed at query time
  -- parent_event_id reconstructs the causal tree
```

### 7.3 Must-Capture Data

**The "golden four"** — the core fuel for future self-evolution:

| Data | Description | Capture Point |
|---|---|---|
| AI recommendation snapshot | Full agent output, including candidate options and reasoning | End of agent invocation |
| Human decision | What the human chose, modified, and why | Signal response |
| Policy output | Policy input/output and version | Policy invocation |
| Actual outcome | Real delivery date, actual cost, actual risk events | External feedback event |

### 7.4 Observability API (Required in v1)

```
// Three essential queries
GET /traces/{trace_id}                    → full decision chain
GET /entities/{entity_id}/history         → all events affecting this entity
GET /decisions/stats?filter=...           → basic metrics

// Data exports for future self-evolution (expose now, consumer later)
GET /ai-vs-human/diff?period=...          → all AI recommendations vs human decisions
GET /commitments/vs-actual?period=...     → committed vs actual outcomes
GET /policies/{name}/usage                → policy invocation stats
```

### 7.5 Outcome Feedback Loop (Critical)

**Real-world outcomes must flow back into the system**:

| Outcome | Source | Event |
|---|---|---|
| Actual delivery | WMS / logistics | `OrderActuallyDelivered` |
| Actual cost | Finance | `OrderCostSettled` |
| Quality issue | Support | `CustomerComplaintReceived` |
| Compliance issue | Compliance | `ComplianceIssueRaised` |

Every outcome event must be **linked to the original commitment via order_id**, so we can compute "was this commitment right?"

**Without this loop, every trace is an island and the system never learns.**

### 7.6 Implementation Notes

- **Storage**: trace data lives in the Event Log (SQLite) — no separate store
- **Queries**: SQLite indexes + in-memory views
- **Visualization**: v1 uses simple JSON + timeline UI; future can wire to Grafana/Jaeger
- **Export**: `/export/traces` endpoint, so a future self-evolution system can subscribe

---

## 8. Phased Delivery Plan

### 8.1 Phasing

**Positioning**: Target is "first business value loop closed end-to-end". Do not pursue full feature coverage.

| Phase | Duration | Goal | Deliverable |
|---|---|---|---|
| **Phase 0** | 2 weeks | Architectural skeleton | Minimal implementations of all 7 kernel components |
| **Phase 1** | 4 weeks | Module 1 business path | Automated commitment path runs end-to-end |
| **Phase 2** | 3 weeks | Human-in-the-loop + audit | Approval flow, trace visualization |
| **Phase 3** | 3 weeks | Stability + real integration | Real ERP/WMS integration, rollout under shadow mode |
| **Phase 4** | 2 weeks | Hardening | Performance, reliability, documentation |

**Total**: 14 weeks (~3.5 months).

### 8.2 Phase 0: Architectural Skeleton (Weeks 1-2)

**Goal**: A **minimal end-to-end demo** — events in, through policy and agent calls, events out. Business logic can be fake; the architecture must be real.

**Deliverables**:
- [ ] Project scaffolding (Python or TypeScript — pick one, apply everywhere)
- [ ] SQLite Event Log layer (append, query, subscribe)
- [ ] In-memory state projection framework (Entity + Projection)
- [ ] In-process Event Bus with pub/sub
- [ ] Scheduler: runs async workflows, supports suspend/resume
- [ ] Agent Runtime: Claude Agent SDK integration, a mock agent runs end-to-end
- [ ] Policy Engine: register, dispatch, version
- [ ] Signal: suspend a workflow waiting for an HTTP response
- [ ] Syslog: trace_id flows through, queryable
- [ ] A "hello world" domain: event → policy → agent → event

**Verification**: Demo processes 1000 events without crashing; traces show the full chain.

### 8.3 Phase 1: Module 1 Business Path (Weeks 3-6)

**Goal**: The **automated path** of order commitment works end-to-end (no human approval yet).

**Deliverables**:
- [ ] Domain entities and events defined
- [ ] The 8 core policies for Module 1 (per §5.4)
- [ ] The 3 core agents (per §5.5)
- [ ] OrderPromiseReview workflow
- [ ] Mock ERP/WMS adapters (with test data)
- [ ] Unit tests + at least 20 integration scenarios

**Verification**:
- Feed a batch of mock orders (sufficient inventory, insufficient, high-risk, etc.) — system routes correctly
- DeliveryOptionAgent produces reasonable options (review 50 samples manually)
- All decision traces are complete

### 8.4 Phase 2: Human-in-the-Loop + Audit (Weeks 7-9)

**Goal**: High-risk orders flow through human approval; full decision visualization.

**Deliverables**:
- [ ] Signal mechanism complete (timeouts, escalation, multi-party)
- [ ] Approval Task API
- [ ] Approval Workbench UI (minimal Next.js)
- [ ] Decision detail page (timeline visualization)
- [ ] Trace query API + basic metrics dashboard
- [ ] ApprovalBriefAgent, ExceptionExplainerAgent

**Verification**:
- Complete 5 high-risk order approvals end-to-end
- Approval workbench usable; decisions traceable

### 8.5 Phase 3: Real Integration + Shadow Rollout (Weeks 10-12)

**Goal**: At least one real external system integrated; small-scale production shadow running.

**Deliverables**:
- [ ] Real ERP adapter (read orders, inventory, BOM)
- [ ] Outcome feedback pipeline (at least OrderActuallyDelivered arrives)
- [ ] Rollout toggle: 10% of orders go through SCT, 90% stays with original flow
- [ ] Parallel-run comparison: capture diffs between system recommendation and human decision
- [ ] On-call and alerting (critical event timeouts, stuck workflows)

**Verification**:
- 1-2 weeks of stable production running
- 100+ real orders flow through the system
- Diff dataset is complete

### 8.6 Phase 4: Hardening (Weeks 13-14)

**Goal**: Ready to expand into Modules 2-6.

**Deliverables**:
- [ ] Load testing (single node, 10,000 events/day stable)
- [ ] Fault injection (process restart, SQLite corruption recovery)
- [ ] Runbook, API docs, Domain Developer Guide
- [ ] Review of extension points for Module 2 onboarding

### 8.7 Milestones

| Milestone | Timing | Criterion |
|---|---|---|
| M0: Skeleton runs | End of Week 2 | Hello world demo passes |
| M1: Auto-commitment | End of Week 6 | Mock orders auto-committed |
| M2: Human approval | End of Week 9 | Approval workflow usable |
| M3: Production shadow | End of Week 12 | Real orders flowing |
| M4: Stable running | End of Week 14 | Ready for handoff to business |

---

## 9. Technical Decisions

| Area | Choice | Rationale | Rejected (why) |
|---|---|---|---|
| Primary language | Python (preferred) or TypeScript | Python for AI ecosystem; TS for frontend-backend parity | Go/Rust (ecosystem and dev speed mismatch) |
| Agent SDK | Claude Agent SDK primary | Stable long context and tool use | OpenAI SDK as backup |
| Event log storage | SQLite WAL | Embedded, zero ops, single-file backup | Postgres (heavy), Kafka (overkill) |
| Current state | In-memory projection | Microsecond reads, rebuilt from events | Redis (extra network hop) |
| Large objects / attachments | Local filesystem | Simple, direct | Object storage (not needed in v1) |
| Event bus | In-process pub/sub | Zero dependencies | Kafka/NATS (later if needed) |
| Workflow engine | Async function + persisted state | Code as config, simple | Temporal (heavy), DSL (complex) |
| Policy engine | Code-level registry + pure functions | Testable, reviewable | Drools (too few rules), DSL (learning cost) |
| Audit storage | Reuse Event Log | Events are the audit | Separate logging system (redundant) |
| Frontend | Next.js + Tailwind | Fast prototyping | Plain React (more scaffolding) |
| Deployment | Single process + single data directory | Truly lightweight | K8s (overkill) |
| Monitoring | OpenTelemetry | Standard, backend-agnostic | Custom (closed) |

---

## 10. Non-Functional Requirements

### 10.1 Performance

- Auto-commitment path: p95 < 5 seconds (event in → commitment out)
- Approval task creation: p95 < 2 seconds
- Single node throughput: 10,000+ events/day stable
- Memory footprint: < 4GB (100K orders + 1 year of events)

### 10.2 Reliability

- After process crash, workflows resume **exactly at the suspension point**
- SQLite corruption: rebuild from latest snapshot + incremental events
- External system failure: adapter retries + degraded mode (does not block core flow)
- **Zero event loss**: events persisted before dispatch

### 10.3 Observability

- Every event has a trace_id
- Every workflow has a workflow_id
- Key metrics exposed (commitment latency, approval duration, agent calls, cost)
- Structured logging (JSON) for future ELK/Loki

### 10.4 Extensibility

- Adding a new Domain **does not require Kernel changes**
- Adding a new agent/policy **only adds files, does not touch registry core**
- Scaling from single-node to multi-node **only changes IPC and storage drivers**; upper layers untouched

### 10.5 Security and Access Control

- Tool calls pass through an auth gateway
- Human approval roles are configurable
- Sensitive fields (customer info, cost) support masking
- Audit log is immutable (append-only)

---

## 11. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Agent SDK capability limits | Medium | Medium | Driver layer isolates SDK; swap if needed |
| Business rules too complex to encode | High | High | Encode top 20% high-frequency rules; rest goes through humans; no push for full coverage |
| Low-quality external data | High | Medium | Adapter layer validates and cleans; bad data goes to exception queue |
| Users don't trust AI recommendations | High | High | Mandatory human review early; loosen gradually; every recommendation includes reasoning |
| Trace data growth | Medium | Medium | Per-domain SQLite files; periodic archival |
| Team unfamiliar with event-driven design | Medium | Medium | Architecture training + demo in Phase 0 |
| Frequent business requirement changes | High | High | Policy versioning + rollback; new requirements land as new policy versions |
| LLM costs exceed budget | Medium | Medium | Token quota per agent; cheap tasks use smaller models; result caching |

---

## 12. Appendix

### 12.1 Glossary

| Term | Definition |
|---|---|
| Domain | A complete business area, e.g. "Supply Chain Coordination" |
| Module | A functional sub-area within a Domain |
| Event | A signal flowing through the system — everything is an event |
| Workflow | An event-triggered, multi-step business process |
| Policy | A deterministic rule function — state in, decision out |
| Agent | An LLM-powered execution unit for AI-suited tasks |
| Signal | A mechanism to suspend a workflow awaiting external (usually human) response |
| Trace | The full causal chain of one business transaction |
| Commitment | An order commitment (the domain's core output) |
| Projection | A current-state view materialized from the event stream |

### 12.2 Recommended Directory Layout

```
sct/
├── kernel/                          # Infrastructure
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
│   └── sdp_coord/                   # Supply-Demand-Production
│       ├── entities/
│       ├── events/
│       ├── modules/
│       │   ├── order_promise/       # Module 1
│       │   │   ├── policies/
│       │   │   ├── agents/
│       │   │   ├── workflows/
│       │   │   └── tests/
│       │   ├── demand_forecast/     # Module 2 (future)
│       │   └── ...
│       └── shared/
├── ui/                              # Frontend
│   ├── pages/
│   └── components/
├── data/                            # Runtime data directory
│   ├── events/                      # SQLite event logs
│   ├── snapshots/                   # State snapshots
│   └── attachments/
├── config/
│   └── domains.yaml
├── tests/
└── docs/
    ├── ARCHITECTURE.md
    └── DOMAIN_GUIDE.md
```

### 12.3 Key Decisions Log

1. **Why event sourcing over CRUD**: replayable, auditable, and the foundation for future self-evolution
2. **Why SQLite over Postgres**: zero ops; business volume won't hit Postgres-scale problems within 3 years
3. **Why stateless agents**: with state in agents, multi-agent collaboration and debugging become impossible
4. **Why policies as pure functions**: testable, versioned, rollback-able
5. **Why no Evolution Engine in v1**: without a solid base, evolution is meaningless; traces come first, evolution comes next

---

**End of document.**

Next step: engineering review of this PRD, raise implementation questions. Upon confirmation, enter Phase 0.
