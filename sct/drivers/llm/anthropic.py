"""Real Claude driver. Only imported when the `anthropic` extra is installed."""

from __future__ import annotations

import json
import os
from typing import Any

from ...kernel.process_mgr import AgentSpec, ToolSpec
from .base import LLMDriver, ToolCaller


class AnthropicDriver(LLMDriver):
    """Thin wrapper around the Anthropic async SDK with a tool-call loop."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        try:
            import anthropic  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "anthropic package not installed. `pip install -e '.[llm]'`"
            ) from e
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        self._client = anthropic.AsyncAnthropic(api_key=key)
        self._model_override = model

    async def invoke(
        self,
        *,
        spec: AgentSpec,
        inputs: dict[str, Any],
        tools: list[ToolSpec],
        call_tool: ToolCaller,
    ) -> dict[str, Any]:
        model = self._model_override or spec.model
        # Describe tools using Anthropic's tool-use schema. For Phase 0 every
        # tool takes free-form kwargs; real domains should tighten this.
        tool_defs = [
            {
                "name": t.name,
                "description": t.description or t.name,
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": True,
                },
            }
            for t in tools
        ]

        user_msg = (
            "Inputs (JSON):\n"
            + json.dumps(inputs, default=str)
            + '\n\nRespond with JSON matching the agent output schema '
              '(the final message should be a pure JSON object).'
        )
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": user_msg}
        ]

        for _ in range(spec.max_iterations):
            resp = await self._client.messages.create(
                model=model,
                max_tokens=spec.max_tokens,
                system=spec.system_prompt or "You are a helpful agent.",
                tools=tool_defs or None,
                messages=messages,
            )
            if resp.stop_reason == "tool_use":
                # Execute each tool_use block, append results, loop.
                tool_results = []
                for block in resp.content:
                    if getattr(block, "type", None) == "tool_use":
                        result = await call_tool(block.name, **(block.input or {}))
                        tool_results.append(
                            {
                                "type": "tool_result",
                                "tool_use_id": block.id,
                                "content": json.dumps(result, default=str),
                            }
                        )
                messages.append({"role": "assistant", "content": resp.content})
                messages.append({"role": "user", "content": tool_results})
                continue
            # Final text → try to parse as JSON.
            text = "".join(
                getattr(b, "text", "") for b in resp.content
                if getattr(b, "type", None) == "text"
            )
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"raw_text": text}

        return {"error": "max_iterations_exceeded"}
