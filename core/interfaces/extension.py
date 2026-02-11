"""
IExtension — Base interface for all discoverable extensions.

The Registry uses this to find and load tools, providers, and skills.
Implements: docs/specs/interfaces.md §1
"""

from abc import ABC, abstractmethod
from core.types import Context, Result


class IExtension(ABC):
    """
    Base interface for all discoverable extensions.
    The Registry uses this to find and load tools, providers, and skills.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique extension identifier."""
        pass

    @property
    @abstractmethod
    def version(self) -> str:
        """Semantic version (e.g., '1.0.0')."""
        pass

    @property
    @abstractmethod
    def type(self) -> str:
        """Extension type: 'tool' | 'skill' | 'provider' | custom."""
        pass

    @abstractmethod
    async def initialize(self, config: dict) -> None:
        """
        Called once on startup with extension config.

        NOTE: This is async to allow providers/tools that need
        async setup (e.g., testing API connectivity, opening DB connections).
        """
        pass

    @abstractmethod
    async def execute(self, context: Context, params: dict) -> Result:
        """Execute the extension's main functionality."""
        pass

    @abstractmethod
    async def cleanup(self) -> None:
        """
        Called on shutdown for cleanup.

        NOTE: This is async to allow cleanup of async resources
        (e.g., closing DB connections, flushing HTTP sessions).
        """
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """
        Return True if extension is healthy.

        NOTE: Made async because health checks may need to
        ping external APIs, databases, or other async resources.
        """
        pass
