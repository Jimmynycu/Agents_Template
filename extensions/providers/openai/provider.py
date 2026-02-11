"""
OpenAI Provider — OpenAI API adapter.

Implements: IProvider for GPT models.
"""

import json
import logging
from typing import List, Optional, AsyncIterator

from core.types import (
    Message, MessageRole, Response, ToolCall, Usage, StopReason,
    Context, Result, ResultStatus,
)
from core.interfaces.provider import IProvider

logger = logging.getLogger(__name__)


class OpenAIProvider(IProvider):
    """OpenAI GPT API provider."""

    def __init__(self):
        self._client = None
        self._model: str = "gpt-4o"
        self._api_key: str = ""

    @property
    def name(self) -> str:
        return "openai"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def model(self) -> str:
        return self._model

    async def initialize(self, config: dict) -> None:
        """Initialize with API key and model."""
        import os
        self._api_key = config.get("api_key", "")
        if self._api_key.startswith("${") and self._api_key.endswith("}"):
            env_var = self._api_key[2:-1]
            self._api_key = os.environ.get(env_var, "")

        self._model = config.get("model", "gpt-4o")

        try:
            import openai
            self._client = openai.AsyncOpenAI(api_key=self._api_key)
            logger.info(f"OpenAI provider initialized with model {self._model}")
        except ImportError:
            logger.warning("openai package not installed; OpenAI provider unavailable")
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
        """Send messages to OpenAI and get response."""
        if self._client is None:
            raise RuntimeError("OpenAI provider not initialized")

        # Convert messages to OpenAI format
        api_messages = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                api_messages.append({"role": "system", "content": msg.content or ""})
            elif msg.role == MessageRole.USER:
                api_messages.append({"role": "user", "content": msg.content or ""})
            elif msg.role == MessageRole.ASSISTANT:
                entry: dict = {"role": "assistant"}
                if msg.content:
                    entry["content"] = msg.content
                if msg.tool_calls:
                    entry["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                api_messages.append(entry)
            elif msg.role == MessageRole.TOOL:
                for tr in msg.tool_results:
                    api_messages.append({
                        "role": "tool",
                        "tool_call_id": tr.tool_call_id,
                        "content": tr.content,
                    })

        # Convert tools to OpenAI function format
        openai_tools = None
        if tools:
            openai_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
                    },
                }
                for t in tools
            ]

        # Make API call
        kwargs = {
            "model": self._model,
            "messages": api_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if openai_tools:
            kwargs["tools"] = openai_tools

        response = await self._client.chat.completions.create(**kwargs)

        # Parse response
        choice = response.choices[0]
        content_text = choice.message.content
        tool_calls = []

        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=json.loads(tc.function.arguments) if tc.function.arguments else {},
                ))

        # Map stop reason
        stop_reason_map = {
            "stop": StopReason.END_TURN,
            "length": StopReason.MAX_TOKENS,
            "tool_calls": StopReason.TOOL_USE,
        }
        stop_reason = stop_reason_map.get(choice.finish_reason, StopReason.END_TURN)

        return Response(
            content=content_text,
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            usage=Usage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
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
            raise RuntimeError("OpenAI provider not initialized")

        api_messages = []
        for msg in messages:
            api_messages.append({"role": msg.role.value, "content": msg.content or ""})

        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=api_messages,
            max_tokens=kwargs.get("max_tokens", 4096),
            stream=True,
        )

        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def cleanup(self) -> None:
        """Close client."""
        self._client = None

    async def health_check(self) -> bool:
        """Check if OpenAI API is accessible."""
        return self._client is not None and bool(self._api_key)
