"""
Unit Tests — EventBus, StateManager, InMemoryMemory

Tests the pub/sub bus, session state management, and in-memory storage.
"""

import asyncio
import pytest
from core.bus import EventBus, Event, EventType
from core.state import StateManager
from core.memory import InMemoryMemory
from core.types import Message, MessageRole


# =============================================================================
# EventBus Tests
# =============================================================================

class TestEventBus:

    @pytest.mark.asyncio
    async def test_publish_with_no_subscribers(self):
        """Publishing to an empty bus should not raise."""
        bus = EventBus()
        event = Event(type=EventType.AGENT_STARTED, payload={"test": True})
        await bus.publish(event)  # Should not raise

    @pytest.mark.asyncio
    async def test_subscribe_and_receive(self):
        """Subscriber receives published events."""
        bus = EventBus()
        received = []

        async def handler(event: Event):
            received.append(event)

        bus.subscribe(EventType.TOOL_CALLED, handler)
        event = Event(type=EventType.TOOL_CALLED, payload={"tool": "search"})
        await bus.publish(event)

        assert len(received) == 1
        assert received[0].payload["tool"] == "search"

    @pytest.mark.asyncio
    async def test_multiple_subscribers(self):
        """Multiple subscribers all receive the same event."""
        bus = EventBus()
        results = {"a": [], "b": []}

        async def handler_a(event):
            results["a"].append(event)

        async def handler_b(event):
            results["b"].append(event)

        bus.subscribe(EventType.TASK_STARTED, handler_a)
        bus.subscribe(EventType.TASK_STARTED, handler_b)
        await bus.publish(Event(type=EventType.TASK_STARTED, payload={}))

        assert len(results["a"]) == 1
        assert len(results["b"]) == 1

    @pytest.mark.asyncio
    async def test_subscribe_different_events(self):
        """Subscribers only receive events they subscribed to."""
        bus = EventBus()
        received = []

        async def handler(event):
            received.append(event)

        bus.subscribe(EventType.TOOL_CALLED, handler)
        await bus.publish(Event(type=EventType.TASK_STARTED, payload={}))
        await bus.publish(Event(type=EventType.TOOL_CALLED, payload={}))

        assert len(received) == 1  # Only TOOL_CALLED

    @pytest.mark.asyncio
    async def test_unsubscribe(self):
        """Unsubscribed handlers stop receiving events."""
        bus = EventBus()
        received = []

        async def handler(event):
            received.append(event)

        bus.subscribe(EventType.TOOL_CALLED, handler)
        await bus.publish(Event(type=EventType.TOOL_CALLED, payload={}))
        assert len(received) == 1

        bus.unsubscribe(EventType.TOOL_CALLED, handler)
        await bus.publish(Event(type=EventType.TOOL_CALLED, payload={}))
        assert len(received) == 1  # No new event

    @pytest.mark.asyncio
    async def test_clear(self):
        """clear() removes all subscribers."""
        bus = EventBus()
        received = []

        async def handler(event):
            received.append(event)

        bus.subscribe(EventType.TOOL_CALLED, handler)
        bus.clear()
        await bus.publish(Event(type=EventType.TOOL_CALLED, payload={}))
        assert len(received) == 0

    def test_event_has_id_and_timestamp(self):
        """Events have auto-generated ID and timestamp."""
        e = Event(type=EventType.AGENT_STARTED, payload={})
        assert e.id is not None
        assert e.timestamp is not None

    @pytest.mark.asyncio
    async def test_handler_error_does_not_crash_bus(self):
        """A failing handler should not prevent other handlers from running."""
        bus = EventBus()
        received = []

        async def bad_handler(event):
            raise ValueError("I broke")

        async def good_handler(event):
            received.append(event)

        bus.subscribe(EventType.TASK_STARTED, bad_handler)
        bus.subscribe(EventType.TASK_STARTED, good_handler)
        await bus.publish(Event(type=EventType.TASK_STARTED, payload={}))

        assert len(received) == 1  # good_handler still ran


# =============================================================================
# StateManager Tests
# =============================================================================

class TestStateManager:

    @pytest.mark.asyncio
    async def test_create_and_get_session(self, tmp_path):
        sm = StateManager(tmp_path / "sessions")
        from core.types import AgentInstance
        instance = AgentInstance(
            id="session-1",
            blueprint={"name": "test"},
            state_file=tmp_path / "state.json",
            memory_file=tmp_path / "memory.db",
        )
        await sm.create_session(instance)
        result = await sm.get_session("session-1")
        assert result is not None
        assert result.id == "session-1"

    @pytest.mark.asyncio
    async def test_get_nonexistent_session(self, tmp_path):
        sm = StateManager(tmp_path / "sessions")
        result = await sm.get_session("does-not-exist")
        assert result is None

    @pytest.mark.asyncio
    async def test_cleanup(self, tmp_path):
        sm = StateManager(tmp_path / "sessions")
        from core.types import AgentInstance
        instance = AgentInstance(
            id="session-1",
            blueprint={},
            state_file=tmp_path / "state.json",
            memory_file=tmp_path / "memory.db",
        )
        await sm.create_session(instance)
        await sm.cleanup()
        result = await sm.get_session("session-1")
        assert result is None


# =============================================================================
# InMemoryMemory Tests
# =============================================================================

class TestInMemoryMemory:

    @pytest.mark.asyncio
    async def test_initialize_cleanup(self):
        mem = InMemoryMemory()
        await mem.initialize()
        await mem.cleanup()

    @pytest.mark.asyncio
    async def test_add_and_get_messages(self):
        mem = InMemoryMemory()
        await mem.initialize()

        msg = Message(role=MessageRole.USER, content="hello")
        await mem.store_message(msg, session_id="s1")
        messages = await mem.get_conversation(session_id="s1")
        assert len(messages) == 1
        assert messages[0].content == "hello"

    @pytest.mark.asyncio
    async def test_get_messages_with_limit(self):
        mem = InMemoryMemory()
        await mem.initialize()

        for i in range(10):
            await mem.store_message(
                Message(role=MessageRole.USER, content=f"msg-{i}"),
                session_id="s1",
            )
        messages = await mem.get_conversation(session_id="s1", limit=3)
        assert len(messages) == 3
        # Should return the LAST 3 messages
        assert messages[0].content == "msg-7"

    @pytest.mark.asyncio
    async def test_session_isolation(self):
        mem = InMemoryMemory()
        await mem.initialize()

        await mem.store_message(
            Message(role=MessageRole.USER, content="session-A"),
            session_id="a",
        )
        await mem.store_message(
            Message(role=MessageRole.USER, content="session-B"),
            session_id="b",
        )

        a_msgs = await mem.get_conversation(session_id="a")
        b_msgs = await mem.get_conversation(session_id="b")
        assert len(a_msgs) == 1
        assert a_msgs[0].content == "session-A"
        assert len(b_msgs) == 1
        assert b_msgs[0].content == "session-B"

    @pytest.mark.asyncio
    async def test_store_and_search(self):
        mem = InMemoryMemory()
        await mem.initialize()

        await mem.store(
            content="Python is a programming language",
            metadata={"source": "wiki"},
            collection="knowledge",
        )
        await mem.store(
            content="JavaScript runs in browsers",
            metadata={"source": "docs"},
            collection="knowledge",
        )

        results = await mem.search("Python", collection="knowledge", limit=5)
        assert len(results) >= 1
        assert "Python" in results[0].entry.content

    @pytest.mark.asyncio
    async def test_search_no_results(self):
        mem = InMemoryMemory()
        await mem.initialize()

        results = await mem.search("nonexistent", collection="empty")
        assert len(results) == 0

    @pytest.mark.asyncio
    async def test_clear_messages(self):
        mem = InMemoryMemory()
        await mem.initialize()

        await mem.store_message(
            Message(role=MessageRole.USER, content="hi"),
            session_id="s1",
        )
        await mem.clear_conversation(session_id="s1")
        messages = await mem.get_conversation(session_id="s1")
        assert len(messages) == 0
