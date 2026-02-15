"""Decorator-based tool registry with automatic JSON Schema generation for Claude API."""

from __future__ import annotations

import inspect
import json
from typing import Any, Callable, Awaitable, get_type_hints

import structlog

logger = structlog.get_logger(__name__)

# Global registry
_tools: dict[str, "ToolDef"] = {}


class ToolDef:
    """Definition of a registered tool."""

    def __init__(
        self,
        name: str,
        description: str,
        func: Callable[..., Awaitable[Any]],
        parameters: dict[str, Any],
        read_only: bool = True,
    ) -> None:
        self.name = name
        self.description = description
        self.func = func
        self.parameters = parameters
        self.read_only = read_only

    def to_claude_schema(self) -> dict[str, Any]:
        """Convert to Claude API tool definition format."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }


def _python_type_to_json_schema(annotation: Any) -> dict[str, Any]:
    """Convert Python type annotations to JSON Schema types."""
    if annotation is inspect.Parameter.empty or annotation is Any:
        return {"type": "string"}

    origin = getattr(annotation, "__origin__", None)

    if annotation is str:
        return {"type": "string"}
    elif annotation is int:
        return {"type": "integer"}
    elif annotation is float:
        return {"type": "number"}
    elif annotation is bool:
        return {"type": "boolean"}
    elif origin is list:
        args = getattr(annotation, "__args__", (Any,))
        return {"type": "array", "items": _python_type_to_json_schema(args[0])}
    elif origin is dict:
        return {"type": "object"}
    elif hasattr(annotation, "__args__") and type(None) in annotation.__args__:
        # Optional[X] → nullable
        non_none = [a for a in annotation.__args__ if a is not type(None)]
        if non_none:
            schema = _python_type_to_json_schema(non_none[0])
            return schema
        return {"type": "string"}
    else:
        return {"type": "string"}


def tool(
    name: str | None = None,
    description: str = "",
    read_only: bool = True,
) -> Callable:
    """Decorator to register a function as an agent tool.

    Args:
        name: Tool name (defaults to function name).
        description: Human-readable description for Claude.
        read_only: If True, safety checks are lighter (no spending/approval).

    Usage:
        @tool(name="get_balance", description="Get ETH balance for an address")
        async def get_balance(chain_id: int, address: str) -> str:
            ...
    """
    def decorator(func: Callable[..., Awaitable[Any]]) -> Callable:
        tool_name = name or func.__name__
        tool_desc = description or func.__doc__ or ""

        # Build JSON Schema from function signature
        sig = inspect.signature(func)
        hints = get_type_hints(func)
        properties: dict[str, Any] = {}
        required: list[str] = []

        for param_name, param in sig.parameters.items():
            if param_name in ("self", "ctx", "context"):
                continue

            schema = _python_type_to_json_schema(hints.get(param_name, str))

            # Extract description from docstring if available
            if func.__doc__:
                # Simple: look for ":param name:" or "name:" patterns
                for line in func.__doc__.split("\n"):
                    line = line.strip()
                    if line.startswith(f"{param_name}:") or line.startswith(f":param {param_name}:"):
                        schema["description"] = line.split(":", 2)[-1].strip()
                        break

            properties[param_name] = schema

            if param.default is inspect.Parameter.empty:
                required.append(param_name)

        parameters = {
            "type": "object",
            "properties": properties,
        }
        if required:
            parameters["required"] = required

        tool_def = ToolDef(
            name=tool_name,
            description=tool_desc.strip(),
            func=func,
            parameters=parameters,
            read_only=read_only,
        )
        _tools[tool_name] = tool_def
        logger.debug("tool_registered", name=tool_name, read_only=read_only)
        return func

    return decorator


def get_tool(name: str) -> ToolDef | None:
    """Look up a registered tool by name."""
    return _tools.get(name)


def get_all_tools() -> dict[str, ToolDef]:
    """Get all registered tools."""
    return dict(_tools)


def get_claude_tools() -> list[dict[str, Any]]:
    """Get all tools in Claude API format."""
    return [t.to_claude_schema() for t in _tools.values()]


def clear_tools() -> None:
    """Clear all registered tools (useful for testing)."""
    _tools.clear()
