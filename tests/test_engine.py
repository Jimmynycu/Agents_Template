"""
Unit Tests — Engine

Tests JSON parsing, strategy selection, and engine initialization.
Also includes integration test with mock provider.
"""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path

from core.types import (
    Message, MessageRole, Response, ToolCall, Usage,
    StopReason, Result, ResultStatus, AgentInput, Context, AgentConfig,
)
from core.engine import (
    _parse_json_safe, _parse_subtasks, resolve_model, Engine,
    SingleAgentStrategy, RouterStrategy, OrchestratorStrategy,
    ProductionStrategy,
)
from core.bus import EventBus, EventType
from core.state import StateManager
from core.registry import Registry
from core.memory import InMemoryMemory


# =============================================================================
# JSON Parsing Tests
# =============================================================================

class TestParseJsonSafe:

    def test_valid_json(self):
        assert _parse_json_safe('{"key": "value"}') == {"key": "value"}

    def test_json_with_code_fences(self):
        text = '```json\n{"key": "value"}\n```'
        assert _parse_json_safe(text) == {"key": "value"}

    def test_trailing_commas(self):
        text = '{"key": "value",}'
        result = _parse_json_safe(text)
        assert result == {"key": "value"}

    def test_empty_string(self):
        assert _parse_json_safe("") is None
        assert _parse_json_safe(None) is None

    def test_invalid_json(self):
        assert _parse_json_safe("not json at all") is None

    def test_array(self):
        result = _parse_json_safe('[1, 2, 3]')
        assert result == [1, 2, 3]

    def test_nested_json(self):
        text = '{"a": {"b": "c"}}'
        result = _parse_json_safe(text)
        assert result["a"]["b"] == "c"


class TestParseSubtasks:

    def test_valid_subtasks(self):
        text = '[{"subtask": "Search", "focus": "AI", "tools_needed": ["web_search"]}]'
        tasks = _parse_subtasks(text)
        assert len(tasks) == 1
        assert tasks[0].description == "Search"
        assert tasks[0].focus == "AI"

    def test_wrapped_subtasks(self):
        text = '{"subtasks": [{"subtask": "A", "focus": "B", "tools_needed": []}]}'
        tasks = _parse_subtasks(text)
        assert len(tasks) == 1
        assert tasks[0].description == "A"

    def test_empty_input(self):
        assert _parse_subtasks("") == []
        assert _parse_subtasks("not json") == []

    def test_non_array(self):
        assert _parse_subtasks('{"key": "value"}') == []


class TestResolveModel:

    def test_runtime_takes_precedence(self):
        model = resolve_model(
            {"model": "runtime-model"}, {"model": "bp"},
            {"model": "agent"}, {"model": "provider"},
        )
        assert model == "runtime-model"

    def test_blueprint_fallback(self):
        model = resolve_model({}, {"model": "bp-model"}, {}, {})
        assert model == "bp-model"

    def test_default_fallback(self):
        model = resolve_model({}, {}, {}, {})
        assert model == "claude-sonnet-4-20250514"


# =============================================================================
# Engine Initialization Tests
# =============================================================================

class TestEngineInit:

    def test_strategy_selection_level_1(self):
        registry = Registry()
        registry.providers["claude"] = MagicMock()
        engine = Engine(
            config={"scaling_level": 1, "default_provider": "claude"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        assert isinstance(engine.strategy, SingleAgentStrategy)

    def test_strategy_selection_level_2(self):
        registry = Registry()
        registry.providers["claude"] = MagicMock()
        engine = Engine(
            config={"scaling_level": 2, "default_provider": "claude"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        assert isinstance(engine.strategy, RouterStrategy)

    def test_strategy_selection_level_3(self):
        registry = Registry()
        registry.providers["claude"] = MagicMock()
        engine = Engine(
            config={"scaling_level": 3, "default_provider": "claude"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        assert isinstance(engine.strategy, OrchestratorStrategy)

    def test_strategy_selection_level_4(self):
        registry = Registry()
        registry.providers["claude"] = MagicMock()
        engine = Engine(
            config={"scaling_level": 4, "default_provider": "claude"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        assert isinstance(engine.strategy, ProductionStrategy)

    def test_no_provider_raises(self):
        registry = Registry()
        with pytest.raises(ValueError, match="No provider available"):
            Engine(
                config={"default_provider": "missing"},
                memory=InMemoryMemory(),
                bus=EventBus(),
                registry=registry,
                state_manager=StateManager(Path(".")),
            )


# =============================================================================
# Integration Test — SingleAgentStrategy with Mock Provider
# =============================================================================

class TestSingleAgentIntegration:

    @pytest.mark.asyncio
    async def test_single_turn_no_tools(self):
        """Mock provider returns a simple response — no tool calls."""
        mock_provider = AsyncMock()
        mock_provider.name = "mock"
        mock_provider.model = "mock-model"
        mock_provider.chat = AsyncMock(return_value=Response(
            content="Hello from mock!",
            tool_calls=[],
            stop_reason=StopReason.END_TURN,
            usage=Usage(10, 5, 15),
            model="mock-model",
        ))

        registry = Registry()
        registry.providers["mock"] = mock_provider

        engine = Engine(
            config={"scaling_level": 1, "default_provider": "mock"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        await engine.start()

        result = await engine.run_full(AgentInput(message="hello"))

        assert result["content"] == "Hello from mock!"
        assert result["metadata"]["model"] == "mock-model"
        assert result["metadata"]["usage"]["total_tokens"] == 15
        assert result["metadata"]["stop_reason"] == "end_turn"

        await engine.shutdown()

    @pytest.mark.asyncio
    async def test_single_agent_with_tool_call(self):
        """Mock provider emits a tool call, then a final response."""
        # First call: provider returns a tool call
        tool_response = Response(
            content="Let me search.",
            tool_calls=[ToolCall(id="tc-1", name="web_search",
                                arguments={"query": "test"})],
            stop_reason=StopReason.TOOL_USE,
            usage=Usage(10, 5, 15),
            model="mock-model",
        )
        # Second call: provider returns final answer
        final_response = Response(
            content="Here are the results.",
            tool_calls=[],
            stop_reason=StopReason.END_TURN,
            usage=Usage(20, 10, 30),
            model="mock-model",
        )

        mock_provider = AsyncMock()
        mock_provider.name = "mock"
        mock_provider.model = "mock-model"
        mock_provider.chat = AsyncMock(side_effect=[tool_response, final_response])

        # Create a mock tool
        mock_tool = AsyncMock()
        mock_tool.name = "web_search"
        mock_tool.execute = AsyncMock(return_value=Result(
            status=ResultStatus.SUCCESS,
            data=[{"title": "Test Result", "url": "http://test.com"}],
        ))
        mock_tool.to_schema = MagicMock(return_value={
            "name": "web_search",
            "description": "Search the web",
            "input_schema": {"type": "object", "properties": {}},
        })

        registry = Registry()
        registry.providers["mock"] = mock_provider
        registry.tools["web_search"] = mock_tool

        engine = Engine(
            config={"scaling_level": 1, "default_provider": "mock"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        await engine.start()

        result = await engine.run_full(AgentInput(message="search for test"))

        assert result["content"] == "Here are the results."
        assert "web_search" in result["metadata"]["tools_called"]
        mock_tool.execute.assert_called_once()

        await engine.shutdown()

    @pytest.mark.asyncio
    async def test_skill_matching(self):
        """If user message matches a skill trigger, skill handles it."""
        mock_provider = AsyncMock()
        mock_provider.name = "mock"
        mock_provider.model = "mock-model"

        # Use a concrete class to avoid MagicMock async issues
        class MockSkill:
            name = "research"
            triggers = ["research", "look up"]
            
            async def execute(self, context, params):
                return Result(
                    status=ResultStatus.SUCCESS,
                    data="Research report content here",
                )
            
            async def initialize(self, config): pass
            async def cleanup(self): pass

        mock_skill = MockSkill()

        registry = Registry()
        registry.providers["mock"] = mock_provider
        registry.skills["research"] = mock_skill

        engine = Engine(
            config={"scaling_level": 1, "default_provider": "mock"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        await engine.start()

        result = await engine.run_full(
            AgentInput(message="research quantum computing")
        )

        assert result["content"] == "Research report content here"
        # Provider should NOT have been called
        mock_provider.chat.assert_not_called()

        await engine.shutdown()

    @pytest.mark.asyncio
    async def test_cost_tracking(self):
        """Engine tracks cumulative cost across calls."""
        mock_provider = AsyncMock()
        mock_provider.name = "mock"
        mock_provider.model = "mock-model"
        mock_provider.chat = AsyncMock(return_value=Response(
            content="response",
            tool_calls=[],
            stop_reason=StopReason.END_TURN,
            usage=Usage(1000, 500, 1500),
            model="mock-model",
        ))

        registry = Registry()
        registry.providers["mock"] = mock_provider

        engine = Engine(
            config={"scaling_level": 1, "default_provider": "mock"},
            memory=InMemoryMemory(),
            bus=EventBus(),
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        await engine.start()
        
        # Override pricing AFTER start() loads it from file
        engine._pricing = {
            "mock-model": {"input_per_million": 3.0, "output_per_million": 15.0}
        }

        await engine.run_full(AgentInput(message="hello"))

        # 1000 input * 3.0/1M + 500 output * 15.0/1M = 0.003 + 0.0075 = 0.0105
        assert engine.session_cost_usd == pytest.approx(0.0105, abs=0.001)

        await engine.shutdown()

    @pytest.mark.asyncio
    async def test_event_bus_publishes_events(self):
        """Engine publishes TASK_STARTED and TASK_COMPLETED events."""
        events_received = []

        async def capture(event):
            events_received.append(event.type)

        mock_provider = AsyncMock()
        mock_provider.name = "mock"
        mock_provider.model = "mock-model"
        mock_provider.chat = AsyncMock(return_value=Response(
            content="ok", tool_calls=[], stop_reason=StopReason.END_TURN,
            usage=Usage(0, 0, 0), model="mock-model",
        ))

        registry = Registry()
        registry.providers["mock"] = mock_provider
        bus = EventBus()
        bus.subscribe(EventType.TASK_STARTED, capture)
        bus.subscribe(EventType.TASK_COMPLETED, capture)

        engine = Engine(
            config={"scaling_level": 1, "default_provider": "mock"},
            memory=InMemoryMemory(),
            bus=bus,
            registry=registry,
            state_manager=StateManager(Path(".")),
        )
        await engine.start()
        await engine.run_full(AgentInput(message="test"))

        assert EventType.TASK_STARTED in events_received
        assert EventType.TASK_COMPLETED in events_received

        await engine.shutdown()
