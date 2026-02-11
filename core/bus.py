"""
Event Bus — In-process async pub/sub for inter-extension communication.

Implements: docs/specs/operations.md §5, §5.1
"""

import asyncio
import uuid as _uuid
import logging
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Any, Callable, List, Dict, Awaitable

logger = logging.getLogger(__name__)


# =============================================================================
# Event Types
# =============================================================================

class EventType(Enum):
    """All valid event types in the system."""
    # Lifecycle
    AGENT_STARTED = "agent.started"
    AGENT_STOPPED = "agent.stopped"

    # Execution
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"

    # Tools
    TOOL_CALLED = "tool.called"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"

    # Multi-agent
    WORKER_SPAWNED = "worker.spawned"
    WORKER_COMPLETED = "worker.completed"
    SUBTASK_ASSIGNED = "subtask.assigned"

    # Human-in-the-loop
    CHECKPOINT_REACHED = "checkpoint.reached"
    HUMAN_APPROVED = "human.approved"
    HUMAN_REJECTED = "human.rejected"


# =============================================================================
# Event Data
# =============================================================================

@dataclass
class Event:
    """
    Event message format.

    `timestamp`, `agent_id`, `trace_id`, and `task_id` have
    sensible defaults so callers only need to provide `type` and `payload`.
    """
    type: EventType              # Event type enum
    payload: Dict[str, Any]      # Event-specific payload

    # Defaulted fields
    id: str = field(default_factory=lambda: str(_uuid.uuid4()))
    timestamp: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    agent_id: str = "unknown"
    task_id: Optional[str] = None
    trace_id: str = field(
        default_factory=lambda: f"trace-{_uuid.uuid4().hex[:12]}"
    )
    parent_span_id: Optional[str] = None


# =============================================================================
# EventBus
# =============================================================================

# Type alias for event handlers
EventHandler = Callable[[Event], Awaitable[None]]


class EventBus:
    """
    In-process async event bus for inter-extension communication.
    Implements publish-subscribe pattern.
    """

    def __init__(self):
        self._handlers: Dict[EventType, List[EventHandler]] = {}

    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """Register a handler for an event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """Remove a previously registered handler."""
        if event_type in self._handlers:
            self._handlers[event_type] = [
                h for h in self._handlers[event_type] if h != handler
            ]

    async def publish(self, event: Event) -> None:
        """
        Publish an event to all registered handlers.
        Handlers are called concurrently via asyncio.gather().
        Errors in individual handlers are logged but do not prevent
        other handlers from executing.
        """
        handlers = self._handlers.get(event.type, [])
        if handlers:
            results = await asyncio.gather(
                *[h(event) for h in handlers],
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, Exception):
                    logger.error(f"Event handler error: {result}")

    def clear(self) -> None:
        """Remove all handlers (used in testing and shutdown)."""
        self._handlers.clear()
