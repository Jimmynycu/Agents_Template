"""
Claude Provider — Anthropic API adapter.

Implements: IProvider for Claude models.
"""

import logging
from typing import List, Optional, AsyncIterator

from core.types import (
    Message, MessageRole, Response, ToolCall, Usage, StopReason,
    Context, Result, ResultStatus,
)
from core.interfaces.provider import IProvider

logger = logging.getLogger(__name__)


class ClaudeProvider(IProvider):
    """Anthropic Claude API provider."""

    def __init__(self):
        self._client = None
        self._model: str = "claude-sonnet-4-20250514"
        self._api_key: str = ""

    @property
    def name(self) -> str:
        return "claude"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def model(self) -> str:
        return self._model

    async def initialize(self, config: dict) -> None:
        """Initialize with API key and model from config."""
        import os
        self._api_key = config.get("api_key", "")
        # Resolve environment variable references
        if self._api_key.startswith("${") and self._api_key.endswith("}"):
            env_var = self._api_key[2:-1]
            self._api_key = os.environ.get(env_var, "")

        self._model = config.get("model", "claude-sonnet-4-20250514")

        try:
            import anthropic
            self._client = anthropic.AsyncAnthropic(api_key=self._api_key)
            logger.info(f"Claude provider initialized with model {self._model}")
        except ImportError:
            logger.warning("anthropic package not installed; Claude provider unavailable")
            self._client = None

    def supports_tools(self) -> bool:
        return True

    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> Response:
        """Send messages to Claude and get response."""
        if self._client is None:
            raise RuntimeError("Claude provider not initialized (missing anthropic package or API key)")

        # Convert messages to Anthropic format
        system_prompt = None
        api_messages = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                system_prompt = msg.content
                continue
            elif msg.role == MessageRole.USER:
                api_messages.append({"role": "user", "content": msg.content or ""})
            elif msg.role == MessageRole.ASSISTANT:
                content_blocks = []
                if msg.content:
                    content_blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    content_blocks.append({
                        "type": "tool_use",
                        "id": tc.id,
                        "name": tc.name,
                        "input": tc.arguments,
                    })
                api_messages.append({"role": "assistant", "content": content_blocks or msg.content or ""})
            elif msg.role == MessageRole.TOOL:
                for tr in msg.tool_results:
                    api_messages.append({
                        "role": "user",
                        "content": [{
                            "type": "tool_result",
                            "tool_use_id": tr.tool_call_id,
                            "content": tr.content,
                            "is_error": tr.is_error,
                        }],
                    })

        # Convert tools to Anthropic format
        anthropic_tools = None
        if tools:
            anthropic_tools = [
                {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "input_schema": t.get("input_schema", {"type": "object", "properties": {}}),
                }
                for t in tools
            ]

        # Make API call
        kwargs = {
            "model": self._model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": api_messages,
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools

        response = await self._client.messages.create(**kwargs)

        # Parse response
        content_text = None
        tool_calls = []
        for block in response.content:
            if block.type == "text":
                content_text = (content_text or "") + block.text
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(
                    id=block.id,
                    name=block.name,
                    arguments=block.input,
                ))

        # Map stop reason
        stop_reason_map = {
            "end_turn": StopReason.END_TURN,
            "max_tokens": StopReason.MAX_TOKENS,
            "tool_use": StopReason.TOOL_USE,
            "stop_sequence": StopReason.STOP_SEQUENCE,
        }
        stop_reason = stop_reason_map.get(response.stop_reason, StopReason.END_TURN)

        return Response(
            content=content_text,
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            usage=Usage(
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
                total_tokens=response.usage.input_tokens + response.usage.output_tokens,
            ),
            model=response.model,
            raw_response=response,
        )

    async def stream(
        self,
        messages: List[Message],
        **kwargs,
    ) -> AsyncIterator[str]:
        """Stream response tokens as plain text."""
        if self._client is None:
            raise RuntimeError("Claude provider not initialized")

        # Convert messages
        system_prompt = None
        api_messages = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                system_prompt = msg.content
            else:
                api_messages.append({"role": msg.role.value, "content": msg.content or ""})

        stream_kwargs = {
            "model": self._model,
            "max_tokens": kwargs.get("max_tokens", 4096),
            "messages": api_messages,
        }
        if system_prompt:
            stream_kwargs["system"] = system_prompt

        async with self._client.messages.stream(**stream_kwargs) as stream:
            async for text in stream.text_stream:
                yield text

    async def cleanup(self) -> None:
        """Close client."""
        self._client = None

    async def health_check(self) -> bool:
        """Check if Claude API is accessible."""
        return self._client is not None and bool(self._api_key)
