"""
Local Provider — Ollama/local model adapter.

Implements: IProvider for locally-hosted models via Ollama.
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


class LocalProvider(IProvider):
    """Ollama local model provider."""

    def __init__(self):
        self._client = None
        self._model: str = "llama3"
        self._base_url: str = "http://localhost:11434"

    @property
    def name(self) -> str:
        return "local"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def model(self) -> str:
        return self._model

    async def initialize(self, config: dict) -> None:
        """Initialize with base URL and model."""
        self._base_url = config.get("base_url", "http://localhost:11434")
        self._model = config.get("model", "llama3")

        try:
            import ollama
            self._client = ollama.AsyncClient(host=self._base_url)
            logger.info(f"Local provider initialized with model {self._model} at {self._base_url}")
        except ImportError:
            logger.warning("ollama package not installed; Local provider unavailable")
            self._client = None

    def supports_tools(self) -> bool:
        # Ollama tool support varies by model
        return False

    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> Response:
        """Send messages to Ollama and get response."""
        if self._client is None:
            raise RuntimeError("Local provider not initialized (missing ollama package)")

        # Convert messages to Ollama format
        api_messages = []
        for msg in messages:
            api_messages.append({
                "role": msg.role.value,
                "content": msg.content or "",
            })

        response = await self._client.chat(
            model=self._model,
            messages=api_messages,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        )

        content = response.get("message", {}).get("content", "")

        # Estimate token usage (Ollama provides eval counts)
        prompt_tokens = response.get("prompt_eval_count", 0)
        completion_tokens = response.get("eval_count", 0)

        return Response(
            content=content,
            tool_calls=[],
            stop_reason=StopReason.END_TURN,
            usage=Usage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            model=self._model,
            raw_response=response,
        )

    async def stream(
        self,
        messages: List[Message],
        **kwargs,
    ) -> AsyncIterator[str]:
        """Stream response tokens."""
        if self._client is None:
            raise RuntimeError("Local provider not initialized")

        api_messages = [
            {"role": msg.role.value, "content": msg.content or ""}
            for msg in messages
        ]

        stream = await self._client.chat(
            model=self._model,
            messages=api_messages,
            stream=True,
        )

        async for chunk in stream:
            content = chunk.get("message", {}).get("content", "")
            if content:
                yield content

    async def cleanup(self) -> None:
        """Close client."""
        self._client = None

    async def health_check(self) -> bool:
        """Check if Ollama is running and responsive."""
        if self._client is None:
            return False
        try:
            await self._client.list()
            return True
        except Exception:
            return False
