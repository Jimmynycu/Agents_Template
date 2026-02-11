"""
InMemoryMemory — Simple in-memory IMemory implementation.

Default memory backend for Levels 1-3. No persistence across restarts.
"""

import uuid
from typing import List, Optional, Any, Dict
from core.types import Message
from core.interfaces.memory import IMemory, MemoryEntry, SearchResult


class InMemoryMemory(IMemory):
    """
    In-memory implementation of IMemory.
    Stores everything in Python dicts. No persistence, no vector search.
    Suitable for development and testing.
    """

    def __init__(self, **kwargs):
        """Accept and ignore any config kwargs for compatibility."""
        self._conversations: Dict[str, List[Message]] = {}
        self._collections: Dict[str, Dict[str, MemoryEntry]] = {}
        self._embedding_model = kwargs.get("embedding_model", "none")
        self._chunk_size = kwargs.get("chunk_size", 512)
        self._chunk_overlap = kwargs.get("chunk_overlap", 50)

    # === Conversation Memory ===

    async def store_message(self, message: Message, session_id: str) -> str:
        """Store a conversation message."""
        if session_id not in self._conversations:
            self._conversations[session_id] = []
        self._conversations[session_id].append(message)
        return f"msg-{uuid.uuid4().hex[:8]}"

    async def get_conversation(
        self,
        session_id: str,
        limit: Optional[int] = None,
    ) -> List[Message]:
        """Retrieve conversation history."""
        messages = self._conversations.get(session_id, [])
        if limit is not None:
            return messages[-limit:]
        return list(messages)

    async def clear_conversation(self, session_id: str) -> None:
        """Clear all messages for a session."""
        self._conversations.pop(session_id, None)

    # === Long-term Vector Memory ===

    async def store(
        self,
        content: str,
        metadata: Dict[str, Any],
        collection: str = "default",
    ) -> str:
        """Store content in memory. Returns: entry ID."""
        if collection not in self._collections:
            self._collections[collection] = {}
        entry_id = f"mem-{uuid.uuid4().hex[:8]}"
        entry = MemoryEntry(
            id=entry_id,
            content=content,
            metadata=metadata,
        )
        self._collections[collection][entry_id] = entry
        return entry_id

    async def search(
        self,
        query: str,
        collection: str = "default",
        limit: int = 5,
        metadata_filter: Optional[dict] = None,
    ) -> List[SearchResult]:
        """
        Simple substring search (no vector similarity in in-memory mode).
        Returns entries containing the query string, scored by match position.
        """
        entries = self._collections.get(collection, {})
        results: List[SearchResult] = []

        query_lower = query.lower()
        for entry in entries.values():
            # Apply metadata filter if provided
            if metadata_filter:
                if not all(
                    entry.metadata.get(k) == v
                    for k, v in metadata_filter.items()
                ):
                    continue

            # Simple relevance: substring match
            content_lower = entry.content.lower()
            if query_lower in content_lower:
                # Score based on how early the match appears (0-1)
                pos = content_lower.find(query_lower)
                score = max(0.0, 1.0 - (pos / max(len(content_lower), 1)))
                results.append(SearchResult(entry=entry, score=score))

        # Sort by score descending, limit results
        results.sort(key=lambda r: r.score, reverse=True)
        return results[:limit]

    async def delete(self, entry_id: str) -> bool:
        """Delete a memory entry by ID."""
        for collection in self._collections.values():
            if entry_id in collection:
                del collection[entry_id]
                return True
        return False

    async def clear_collection(self, collection: str) -> None:
        """Clear all entries in a collection."""
        self._collections.pop(collection, None)

    # === Configuration ===

    @property
    def embedding_model(self) -> str:
        return self._embedding_model

    @property
    def chunk_size(self) -> int:
        return self._chunk_size

    @property
    def chunk_overlap(self) -> int:
        return self._chunk_overlap

    # === Lifecycle ===

    async def initialize(self) -> None:
        """No-op for in-memory backend."""
        pass

    async def cleanup(self) -> None:
        """Clear all data."""
        self._conversations.clear()
        self._collections.clear()
