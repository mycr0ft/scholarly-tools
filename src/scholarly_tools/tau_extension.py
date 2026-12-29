"""tau-agent extension: the same scholarly tools, registered natively in-process.

Install with the packaged installer; it writes a small shim into tau's user
extension directory and bakes in this checkout's source path::

    poetry run scholarly-tools install-tau          # -> ~/.tau/extensions/scholarly_tools.py
    poetry run scholarly-tools install-tau DIR      # or a specific extensions dir

Do not copy this file directly: it imports its siblings with relative imports, so
tau (a different virtualenv) can only load it through the generated shim, or once
``scholarly-tools`` is pip-installed into tau's own environment.

tau imports the module and calls ``setup(tau)``; every tool is an ``AgentTool``
whose executor runs the blocking HTTP call in a worker thread.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from . import __version__
from .mcp_server import TOOLS, call_tool


def _make_executor(tool: dict[str, Any]):
    name = tool["name"]

    async def _execute(tool_call_id, arguments, signal=None, on_update=None):
        from tau_agent.messages import TextContent
        from tau_agent.tools import AgentToolResult

        del tool_call_id, on_update
        if signal is not None and getattr(signal, "is_cancelled", lambda: False)():
            return AgentToolResult(content=[TextContent(text="cancelled")])
        result = await asyncio.to_thread(call_tool, name, dict(arguments or {}))
        text = result["content"][0]["text"]
        if result.get("isError"):
            text = f"ERROR: {text}"
        return AgentToolResult(content=[TextContent(text=text)], details=result.get("structuredContent"))

    return _execute


def _tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "name": tool["name"],
            "label": tool.get("title", tool["name"]),
            "description": tool["description"],
            "parameters": tool["inputSchema"],
            "prompt_snippet": tool.get("title", tool["name"]),
            "prompt_guidelines": (_GUIDELINES,) if tool["name"] == "scholarly_search" else (),
        }
        for tool in TOOLS
    ]


_GUIDELINES = (
    "Cite what you retrieve. Every result carries a provenance block naming the endpoint used; "
    "prefer DOI or PMID identifiers when referring to a paper.",
)


def setup(tau) -> None:
    """Register every scholarly tool with the running tau agent."""
    from tau_agent.tools import AgentTool

    for spec in _tool_specs():
        tau.register_tool(
            AgentTool(
                name=spec["name"],
                label=spec["label"],
                description=spec["description"],
                parameters=spec["parameters"],
                execute_fn=_make_executor(spec),
                prompt_snippet=spec["prompt_snippet"],
                prompt_guidelines=spec["prompt_guidelines"],
            )
        )


def __getattr__(name: str) -> Any:  # pragma: no cover - convenience export
    if name == "version":
        return __version__
    raise AttributeError(name)
