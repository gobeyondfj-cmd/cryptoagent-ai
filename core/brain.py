"""Claude API tool-use orchestration — the agent's reasoning engine."""

from __future__ import annotations

import json
from typing import Any

import anthropic
import structlog

from core.exceptions import BrainError, ToolExecutionError, ToolNotFoundError
from core.tool_registry import get_all_tools, get_claude_tools, get_tool
from core.types import AgentContext, ToolCall, ToolResult

logger = structlog.get_logger(__name__)

# Maximum tool-use turns in a single reasoning pass
_MAX_TOOL_ROUNDS = 15


class Brain:
    """Orchestrates Claude API interactions with tool-use loops.

    The brain:
    1. Sends conversation + tools to Claude
    2. Receives tool_use blocks
    3. Executes tools via the tool registry
    4. Feeds results back to Claude
    5. Repeats until Claude responds with text (or max rounds)
    """

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-5-20250929",
        max_tokens: int = 4096,
    ) -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens

    async def think(
        self,
        context: AgentContext,
        user_message: str,
        system_prompt: str = "",
        tool_executor: Any | None = None,
    ) -> tuple[str, list[ToolCall], list[ToolResult]]:
        """Run a complete think-act cycle.

        Args:
            context: Agent context with conversation history.
            user_message: The current input/observation for Claude.
            system_prompt: System prompt for Claude.
            tool_executor: Optional callable(ToolCall) -> ToolResult for custom execution.

        Returns:
            Tuple of (final_text_response, tool_calls_made, tool_results).
        """
        messages = list(context.conversation_history)
        messages.append({"role": "user", "content": user_message})

        all_tool_calls: list[ToolCall] = []
        all_tool_results: list[ToolResult] = []
        tools = get_claude_tools()

        for round_num in range(_MAX_TOOL_ROUNDS):
            try:
                response = await self._client.messages.create(
                    model=self._model,
                    max_tokens=self._max_tokens,
                    system=system_prompt,
                    tools=tools,
                    messages=messages,
                )
            except anthropic.APIError as e:
                raise BrainError(f"Claude API error: {e}") from e

            # Extract text and tool_use blocks
            text_parts = []
            tool_use_blocks = []

            for block in response.content:
                if block.type == "text":
                    text_parts.append(block.text)
                elif block.type == "tool_use":
                    tool_use_blocks.append(block)

            # If no tool calls, we're done
            if not tool_use_blocks:
                final_text = "\n".join(text_parts)
                # Update conversation history
                messages.append({"role": "assistant", "content": response.content})
                context.conversation_history = messages
                return final_text, all_tool_calls, all_tool_results

            # Process tool calls
            messages.append({"role": "assistant", "content": response.content})
            tool_results_content = []

            for block in tool_use_blocks:
                tc = ToolCall(
                    id=block.id,
                    name=block.name,
                    arguments=block.input if isinstance(block.input, dict) else {},
                )
                all_tool_calls.append(tc)

                # Execute tool
                result = await self._execute_tool(tc, tool_executor)
                all_tool_results.append(result)
                tool_results_content.append(result.to_api_format())

            messages.append({"role": "user", "content": tool_results_content})

            logger.info(
                "brain_tool_round",
                round=round_num + 1,
                tool_calls=len(tool_use_blocks),
                agent=context.agent_name,
            )

        # Exceeded max rounds
        final_text = "\n".join(text_parts) if text_parts else "Reached maximum reasoning rounds."
        context.conversation_history = messages
        return final_text, all_tool_calls, all_tool_results

    async def _execute_tool(
        self,
        tool_call: ToolCall,
        custom_executor: Any | None = None,
    ) -> ToolResult:
        """Execute a single tool call."""
        if custom_executor:
            return await custom_executor(tool_call)

        tool_def = get_tool(tool_call.name)
        if tool_def is None:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=None,
                error=f"Unknown tool: {tool_call.name}",
                is_error=True,
            )

        try:
            result = await tool_def.func(**tool_call.arguments)
            logger.info(
                "tool_executed",
                tool=tool_call.name,
                success=True,
            )
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=result,
            )
        except Exception as e:
            logger.error(
                "tool_execution_failed",
                tool=tool_call.name,
                error=str(e),
            )
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=None,
                error=str(e),
                is_error=True,
            )
