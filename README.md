# SCT — Supply Chain Control Tower (Phase 0 skeleton)

Phase 0 architectural skeleton per PRD §8.2. Seven kernel components plus a
hello-world domain that exercises event → policy → agent → event end-to-end.

## Install

```bash
pip install -e ".[dev,llm]"   # include llm extra if you want real Claude calls
```

## Run

```bash
python scripts/demo.py        # feeds sample orders, prints decision chains
python scripts/stress.py      # 1000-event acceptance test
pytest                        # unit + e2e tests
```

By default the LLM driver is a deterministic stub. Set `ANTHROPIC_API_KEY`
(and install the `llm` extra) to route agent invocations through the real
Claude Agent SDK.

## Layout

```
sct/
  kernel/    # 7 kernel components (event_log, event_bus, vfs, signal,
             #                      scheduler, process_mgr, module_loader, syslog)
  drivers/   # HAL: LLM driver (stub + anthropic), storage
  domains/   # Business code; hello domain demos the full loop
  app.py     # Wiring
scripts/     # Runnable demos
tests/       # pytest
data/        # Runtime data (SQLite event logs)
```
