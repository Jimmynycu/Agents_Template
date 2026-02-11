"""
IProvider — LLM provider abstraction.

Extends IExtension so the Registry can discover providers automatically.
Implements: docs/specs/interfaces.md §2
"""

from abc import abstractmethod
from typing import List, Optional, AsyncIterator
from core.types import Message, Response, Context, Result, ResultStatus
from core.interfaces.extension import IExtension


class IProvider(IExtension):
    """
    Abstract base for LLM providers.
    Extends IExtension so the Registry can discover providers automatically.

    NOTE: Concrete providers should implement chat(), stream(),
    supports_tools(), model, name, version, initialize(), cleanup(), and
    health_check(). Do NOT override execute() — it delegates to chat()
    automatically for registry compatibility.

    NOTE: IProvider.execute() returns Result(data=Response).
    This is an INTENTIONAL exception to the Result.data JSON-serializable
    constraint. Provider results are consumed internally by the Engine
    and are NEVER passed through to_tool_result().
    """

    @property
    def type(self) -> str:
        return "provider"

    @property
    @abstractmethod
    def model(self) -> str:
        """Current model being used."""
        pass

    @abstractmethod
    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> Response:
        """Send messages and get response, optionally with tool definitions."""
        pass

    @abstractmethod
    def supports_tools(self) -> bool:
        """Does this provider support tool/function calling?"""
        pass

    @abstractmethod
    async def stream(
        self,
        messages: List[Message],
        **kwargs,
    ) -> AsyncIterator[str]:
        """
        Stream response tokens as plain text.

        NOTE: stream() yields text-only string chunks. It does NOT
        handle tool calls. If the model wants to call a tool, use chat() instead.
        """
        pass

    # IExtension.execute() delegates to chat() for providers
    async def execute(self, context: Context, params: dict) -> Result:
        """
        Providers use chat() instead. This wraps it for registry compatibility.
        DO NOT override this in concrete providers.
        """
        response = await self.chat(
            messages=context.messages,
            tools=params.get("tools"),
            temperature=params.get("temperature", 0.7),
            max_tokens=params.get("max_tokens", 4096),
        )
        return Result(status=ResultStatus.SUCCESS, data=response)
