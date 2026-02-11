"""
IMemory — Conversation + vector memory interface.

Standalone ABC (NOT an extension). Injected into Context by the Engine.
Implements: docs/specs/interfaces.md §4
"""

from abc import ABC, abstractmethod
from typing import List, Optional, Any
from datetime import datetime, timezone
from dataclasses import dataclass, field
from core.types import Message


@dataclass
class MemoryEntry:
    """A single memory entry."""
    id: str                      # Unique ID
    content: str                 # The stored content
    metadata: dict[str, Any]     # Arbitrary metadata
    embedding: Optional[List[float]] = None  # Vector embedding if computed
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


@dataclass
class SearchResult:
    """Result from memory search."""
    entry: MemoryEntry
    score: float                 # Similarity score (0-1, higher is better)


class IMemory(ABC):
    """
    Abstract base class for memory systems.
    Handles both conversation memory and long-term vector storage.

    Configuration: Memory is configured in config/agent.yaml under
    the `memory` key. The Engine instantiates the single IMemory
    implementation at startup and injects it into every Context.
    """

    # === Conversation Memory ===

    @abstractmethod
    async def store_message(self, message: Message, session_id: str) -> str:
        """Store a conversation message. Returns: entry ID."""
        pass

    @abstractmethod
    async def get_conversation(
        self,
        session_id: str,
        limit: Optional[int] = None,
    ) -> List[Message]:
        """Retrieve conversation history. Returns messages in chronological order."""
        pass

    @abstractmethod
    async def clear_conversation(self, session_id: str) -> None:
        """Clear all messages for a session."""
        pass

    # === Long-term Vector Memory ===

    @abstractmethod
    async def store(
        self,
        content: str,
        metadata: dict[str, Any],
        collection: str = "default",
    ) -> str:
        """Store content in vector memory. Returns: entry ID."""
        pass

    @abstractmethod
    async def search(
        self,
        query: str,
        collection: str = "default",
        limit: int = 5,
        metadata_filter: Optional[dict] = None,
    ) -> List[SearchResult]:
        """Semantic search in vector memory. Returns ranked results."""
        pass

    @abstractmethod
    async def delete(self, entry_id: str) -> bool:
        """Delete a memory entry by ID. Returns True if deleted."""
        pass

    @abstractmethod
    async def clear_collection(self, collection: str) -> None:
        """Clear all entries in a collection."""
        pass

    # === Configuration ===

    @property
    @abstractmethod
    def embedding_model(self) -> str:
        """Example: 'text-embedding-3-small'."""
        pass

    @property
    @abstractmethod
    def chunk_size(self) -> int:
        """Document chunk size. Default recommendation: 512 tokens."""
        pass

    @property
    @abstractmethod
    def chunk_overlap(self) -> int:
        """Overlap between chunks. Default recommendation: 50 tokens."""
        pass

    # === Lifecycle ===

    @abstractmethod
    async def initialize(self) -> None:
        """
        Called once at startup to set up connections.

        Unlike IExtension.initialize(config), IMemory receives its config
        via __init__. This method handles async setup that __init__ cannot.
        """
        pass

    @abstractmethod
    async def cleanup(self) -> None:
        """
        Called on shutdown to release resources.
        Close database connections, flush pending writes, etc.
        """
        pass
