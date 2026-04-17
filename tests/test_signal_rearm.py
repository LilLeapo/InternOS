"""Signal re-arming: on boot we rebuild pending futures for unresolved signals."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path

from sct.app import boot
from sct.kernel.events import Actor, ActorKind, Event


async def test_unresolved_signal_is_rearmed_on_boot():
    tmp = Path(tempfile.mkdtemp(prefix="sct-rearm-"))
    try:
        # Boot 1: raise a signal but never respond to it.
        app = await boot(data_dir=tmp)
        parent = Event(
            domain="hello",
            module="order_promise",
            type="Seed",
            actor=Actor(kind=ActorKind.SYSTEM, id="sys", name="sys"),
        )
        await app.bus.publish(parent)
        sid, fut = await app.signals.raise_signal(
            signal_type="approval", data={"x": 1}, parent=parent
        )
        assert not fut.done()
        # Simulate the process dying with the signal still pending.
        await app.close()

        # Boot 2: replay should detect and re-arm the signal.
        app2 = await boot(data_dir=tmp)
        try:
            assert sid in app2.signals.list_pending()
            new_fut = app2.signals.rearm(signal_id=sid)  # idempotent

            async def wait():
                return await new_fut

            task = asyncio.create_task(wait())
            await asyncio.sleep(0)
            await app2.signals.respond_signal(
                signal_id=sid,
                response={"ok": True},
                responder=Actor(kind=ActorKind.HUMAN, id="u", name="u"),
                parent=parent,
            )
            result = await asyncio.wait_for(task, timeout=1.0)
            assert result == {"ok": True}
        finally:
            await app2.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


async def test_responded_signal_is_not_rearmed():
    tmp = Path(tempfile.mkdtemp(prefix="sct-norearm-"))
    try:
        app = await boot(data_dir=tmp)
        parent = Event(
            domain="hello",
            module="order_promise",
            type="Seed",
            actor=Actor(kind=ActorKind.SYSTEM, id="sys", name="sys"),
        )
        await app.bus.publish(parent)
        sid, fut = await app.signals.raise_signal(
            signal_type="approval", data={"x": 1}, parent=parent
        )
        await app.signals.respond_signal(
            signal_id=sid,
            response={"ok": True},
            responder=Actor(kind=ActorKind.HUMAN, id="u", name="u"),
            parent=parent,
        )
        await app.close()

        app2 = await boot(data_dir=tmp)
        try:
            assert sid not in app2.signals.list_pending()
        finally:
            await app2.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
