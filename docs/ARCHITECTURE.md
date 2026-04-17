# SCT Architecture (Phase 0)

This document maps the current code to the PRD and explains how the pieces
fit together. Scope is Phase 0 only — see PRD §8.2.

## 1. Layering

```
Domains  (user-space business code)      sct/domains/hello/
     │ uses kernel APIs
     ▼
Kernel   (event log, bus, VFS, signal,   sct/kernel/
          scheduler, process mgr,
          policy engine, syslog,
          metrics, snapshots)
     │ uses driver interfaces
     ▼
Drivers  (HAL — LLM, storage)            sct/drivers/
```

The boundary is enforced by import direction only: nothing in `kernel/` imports
from `domains/`; nothing in `drivers/` imports from `kernel/`. `app.py` wires
them together.

## 2. Kernel components

| Component | File | Role | PRD ref |
|---|---|---|---|
| Event model | `kernel/events.py` | Canonical `Event` pydantic schema; `new_event()` helper threads `trace_id` | §3.2 |
| Event log | `kernel/event_log.py` | Append-only SQLite (WAL). `append`, `by_trace`, `query`, `replay`, `count` | §3.2 |
| Event bus | `kernel/event_bus.py` | Pub/sub. `publish` persists to the log **before** dispatching (zero event loss) | §3.2 |
| VFS | `kernel/vfs.py` | Mountable state abstraction. `MemoryProjection` driver included | §3.3 |
| Signal | `kernel/signal.py` | `raise_signal` / `respond_signal` / `rearm`; signals are themselves events | §3.4 |
| Process Mgr | `kernel/process_mgr.py` | Agent runtime + tool gateway (auth, audit, rate-limit per agent) | §3.5 |
| Policy engine | `kernel/module_loader.py` | `@policy` decorator, version + rollback, pure fns only | §3.6 |
| Scheduler | `kernel/scheduler.py` | Workflow registration + lifecycle events | §3.1 |
| Syslog | `kernel/syslog.py` | `trace`, `trace_tree`, `explain`, `metrics` over the log | §3.7 |
| Metrics | `kernel/metrics.py` | In-memory counters + latency histogram. Subscribes `*:*:*` | §10.3 |
| Snapshots | `kernel/snapshots.py` | Projection dump/restore (JSON) for fast cold starts | §3.3 |

## 3. Drivers

| Driver | File | Notes |
|---|---|---|
| LLM base | `drivers/llm/base.py` | Abstract `invoke(spec, inputs, tools, call_tool)` |
| LLM stub | `drivers/llm/stub.py` | Deterministic canned outputs. Default when no API key |
| LLM Anthropic | `drivers/llm/anthropic.py` | Real Claude Agent SDK. Only imported lazily when needed |
| LLM factory | `drivers/llm/__init__.py` | `make_llm_driver()` picks based on `ANTHROPIC_API_KEY` |

## 4. Event flow (hello domain)

```
External                Kernel                              Domain (hello)
────────                ──────                              ──────────────
OrderReceived ──pub──▶ EventLog.append
                        │
                        ├─▶ Metrics.record
                        │
                        ├─▶ Scheduler trigger (pattern match)
                        │      │
                        │      └─▶ WorkflowContext.fn  ── OrderPromiseReview
                        │                 │
                        │                 ├─▶ VFS.read("/inventory/…")
                        │                 ├─▶ Policy.evaluate(inventory_sufficiency)
                        │                 │        └─▶ PolicyEvaluated event
                        │                 ├─▶ (if insufficient) Policy.evaluate(earliest_delivery_date)
                        │                 ├─▶ Policy.evaluate(risk_classify)
                        │                 ├─▶ Agents.invoke_agent(DeliveryOptionAgent)
                        │                 │        ├─▶ AgentInvoked
                        │                 │        ├─▶ ToolCalled / ToolReturned (×N)
                        │                 │        └─▶ AgentCompleted
                        │                 └─▶ publish(CommitmentCreated)
                        │
                        └─▶ (future) downstream execution commands
```

Every dotted arrow above is an event persisted to the log; Syslog
reconstructs the chain via `parent_event_id` and `trace_id`.

## 5. Cold start / durability

On `boot(data_dir=…, replay=True)`:

1. Open the SQLite event log (WAL mode).
2. `SnapshotStore.load("inventory", projection)` — if a JSON snapshot exists,
   apply it as a warm start.
3. `event_log.replay(applier)` — walk every persisted event and reapply to
   projections. This rebuilds VFS state deterministically. The bus is **not**
   used here, so workflows do **not** re-trigger.
4. Scan the log for `SignalRaised` events with no matching `SignalResponded`
   and call `signals.rearm(signal_id=…)` so a later response will resolve the
   pending future.

**Limitations** (and the Phase 1 escape hatch): mid-flight *workflow* Python
state is not persisted. A process that dies during an agent call loses its
workflow — the events leading up to it remain in the log, so you can
re-trigger or compensate, but the function call stack is gone. PRD §3.1
describes the real fix (workflow checkpoints after every step).

## 6. Event schema enforcement

Every event must carry:

| Field | Why |
|---|---|
| `event_id` | Primary key |
| `trace_id` | Groups all events of one business transaction |
| `parent_event_id` | Reconstructs causal tree without separate storage |
| `actor {kind, id, name}` | Audit & future self-evolution (AI vs human vs policy vs external) |
| `domain`, `module`, `type` | Routing pattern used by bus subscriptions (`d:m:t`) |
| `payload` | Free-form but must be JSON-serialisable |
| `timestamp`, `schema_version` | Forward-compat and ordering |

`kernel/events.py:new_event()` is the only blessed way to create child
events — it inherits the parent's `trace_id` automatically.

## 7. Extension points

Adding a new **policy**: write a pure function, decorate with
`@engine.policy(name, version)`. No registry changes.

Adding a new **agent**: build an `AgentSpec`, register tools with
`pm.register_tool`, register the agent with `pm.register_agent`. Authorisation
comes from the `tools: [...]` list.

Adding a new **workflow**: write an `async def fn(ctx: WorkflowContext)`,
call `scheduler.register_workflow(name, trigger_pattern, module, fn)`.

Adding a new **projection**: subclass `MemoryProjection` (or implement the
`Driver` Protocol), mount it in `app.boot()`, wire an `applier(event)` that
the event bus and the replay path can both use.

Adding a new **domain**: create `sct/domains/<name>/` with `events.py`,
`policies.py`, `agents.py`, `workflow.py`, `projections.py`; register them
in `app.boot()`. The kernel does not need to change.

## 8. Testing strategy

| Layer | Approach |
|---|---|
| Event log / bus | Unit tests against temp SQLite files |
| VFS | Projection semantics and query wildcards |
| Signal | Suspend/resume + re-arm round-trip |
| Scheduler | Trigger pattern → workflow start → lifecycle events |
| Policy engine | Register/evaluate/version/rollback |
| Process Mgr | Tool gateway authorisation + end-to-end stub agent |
| Syslog | Trace tree reconstruction |
| Metrics | Counter increments + p50/p95 exposure |
| Snapshots | JSON round-trip |
| App (E2E) | Hello domain order → full decision chain in the log |
| Stress | 1000-order batch, zero event loss |

Run `pytest` (fast, ~0.5s) and `python scripts/stress.py` (~2s).

## 9. What Phase 1 adds (per PRD §8.3)

- 13 real sdp_coord entities and events (§4.3, §4.4)
- 8 Module-1 policies (§5.4) — this doc's policy list is a subset
- 2 more agents: `ExceptionExplainerAgent`, `ApprovalBriefAgent` (§5.5)
- Mock ERP/WMS adapters (`drivers/external/`)
- Persistent workflow state (so mid-flight resume works)
- ≥ 20 integration scenarios

None of this requires kernel changes — the extension points above are already
in place.
