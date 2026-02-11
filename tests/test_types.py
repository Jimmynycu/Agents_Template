"""
Unit Tests — Core Types

Tests all dataclasses, enums, and type utilities in core/types.py.
"""

import json
import pytest
from core.types import (
    MessageRole, StopReason, ResultStatus, SubTaskStatus,
    AgentInstanceStatus, ToolCall, ToolResult, Message, Usage,
    Response, Result, AgentConfig, Context, SubTask, AgentInstance,
    AgentInput, AgentInputConfig,
)


# =============================================================================
# Enum Tests
# =============================================================================

class TestEnums:

    def test_message_role_values(self):
        assert MessageRole.SYSTEM.value == "system"
        assert MessageRole.USER.value == "user"
        assert MessageRole.ASSISTANT.value == "assistant"
        assert MessageRole.TOOL.value == "tool"

    def test_stop_reason_values(self):
        assert StopReason.END_TURN.value == "end_turn"
        assert StopReason.MAX_TOKENS.value == "max_tokens"
        assert StopReason.TOOL_USE.value == "tool_use"
        assert StopReason.STOP_SEQUENCE.value == "stop_sequence"

    def test_result_status_values(self):
        assert ResultStatus.SUCCESS.value == "success"
        assert ResultStatus.ERROR.value == "error"
        assert ResultStatus.PARTIAL.value == "partial"
        assert ResultStatus.CANCELLED.value == "cancelled"

    def test_subtask_status_values(self):
        assert SubTaskStatus.PENDING.value == "pending"
        assert SubTaskStatus.RUNNING.value == "running"
        assert SubTaskStatus.COMPLETED.value == "completed"
        assert SubTaskStatus.FAILED.value == "failed"

    def test_agent_instance_status_values(self):
        assert AgentInstanceStatus.IDLE.value == "idle"
        assert AgentInstanceStatus.RUNNING.value == "running"
        assert AgentInstanceStatus.COMPLETED.value == "completed"
        assert AgentInstanceStatus.ERROR.value == "error"


# =============================================================================
# ToolCall Tests
# =============================================================================

class TestToolCall:

    def test_creation_with_defaults(self):
        tc = ToolCall(name="web_search", arguments={"query": "test"})
        assert tc.name == "web_search"
        assert tc.arguments == {"query": "test"}
        assert tc.id is not None  # Auto-generated UUID
        assert len(tc.id) > 0

    def test_creation_with_custom_id(self):
        tc = ToolCall(id="custom-id", name="search", arguments={})
        assert tc.id == "custom-id"

    def test_unique_ids(self):
        tc1 = ToolCall(name="a", arguments={})
        tc2 = ToolCall(name="b", arguments={})
        assert tc1.id != tc2.id


# =============================================================================
# ToolResult Tests
# =============================================================================

class TestToolResult:

    def test_creation(self):
        tr = ToolResult(tool_call_id="tc-123", content="result data")
        assert tr.tool_call_id == "tc-123"
        assert tr.content == "result data"
        assert tr.is_error is False

    def test_error_result(self):
        tr = ToolResult(tool_call_id="tc-123", content="failed", is_error=True)
        assert tr.is_error is True


# =============================================================================
# Message Tests
# =============================================================================

class TestMessage:

    def test_user_message(self):
        msg = Message(role=MessageRole.USER, content="hello")
        assert msg.role == MessageRole.USER
        assert msg.content == "hello"
        assert msg.tool_calls == []
        assert msg.tool_results == []

    def test_assistant_message_with_tool_calls(self):
        tc = ToolCall(name="search", arguments={"q": "test"})
        msg = Message(
            role=MessageRole.ASSISTANT,
            content="Let me search",
            tool_calls=[tc],
        )
        assert len(msg.tool_calls) == 1
        assert msg.tool_calls[0].name == "search"

    def test_tool_message_with_results(self):
        tr = ToolResult(tool_call_id="tc-1", content="found it")
        msg = Message(role=MessageRole.TOOL, tool_results=[tr])
        assert msg.content is None
        assert len(msg.tool_results) == 1


# =============================================================================
# Usage Tests
# =============================================================================

class TestUsage:

    def test_creation(self):
        u = Usage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        assert u.prompt_tokens == 100
        assert u.completion_tokens == 50
        assert u.total_tokens == 150


# =============================================================================
# Response Tests
# =============================================================================

class TestResponse:

    def test_basic_response(self):
        r = Response(
            content="Hello!",
            tool_calls=[],
            stop_reason=StopReason.END_TURN,
            usage=Usage(10, 5, 15),
            model="test-model",
        )
        assert r.content == "Hello!"
        assert r.has_tool_calls is False
        assert r.model == "test-model"

    def test_response_with_tool_calls(self):
        tc = ToolCall(name="search", arguments={})
        r = Response(
            content=None,
            tool_calls=[tc],
            stop_reason=StopReason.TOOL_USE,
            usage=Usage(10, 5, 15),
            model="test-model",
        )
        assert r.has_tool_calls is True
        assert len(r.tool_calls) == 1


# =============================================================================
# Result Tests
# =============================================================================

class TestResult:

    def test_success_result(self):
        r = Result(status=ResultStatus.SUCCESS, data={"key": "value"})
        assert r.status == ResultStatus.SUCCESS
        assert r.data == {"key": "value"}
        assert r.error_message is None

    def test_error_result(self):
        r = Result(
            status=ResultStatus.ERROR,
            data=None,
            error_message="Something broke",
            error_type="RuntimeError",
        )
        assert r.status == ResultStatus.ERROR
        assert r.error_message == "Something broke"

    def test_to_tool_result_success(self):
        r = Result(status=ResultStatus.SUCCESS, data={"answer": 42})
        tr = r.to_tool_result("tc-1")
        assert tr.tool_call_id == "tc-1"
        assert tr.is_error is False
        assert "42" in tr.content

    def test_to_tool_result_error(self):
        r = Result(
            status=ResultStatus.ERROR,
            data=None,
            error_message="Not found",
        )
        tr = r.to_tool_result("tc-2")
        assert tr.is_error is True
        assert "Not found" in tr.content


# =============================================================================
# Context Tests
# =============================================================================

class TestContext:

    def test_creation(self):
        cfg = AgentConfig(scaling_level=1, provider="claude",
                          model="test", debug=False)
        ctx = Context(
            agent_id="agent-1",
            config=cfg,
            messages=[],
            current_turn=0,
            task_id="task-1",
        )
        assert ctx.agent_id == "agent-1"
        assert ctx.config.provider == "claude"
        assert ctx.task_id == "task-1"
        assert ctx.memory is None
        assert ctx.bus is None


# =============================================================================
# SubTask Tests
# =============================================================================

class TestSubTask:

    def test_from_dict(self):
        data = {
            "subtask": "Search for AI papers",
            "focus": "machine learning",
            "tools_needed": ["web_search"],
        }
        st = SubTask.from_dict(data, 0)
        assert st.description == "Search for AI papers"
        assert st.focus == "machine learning"
        assert st.tools_needed == ["web_search"]
        assert st.status == SubTaskStatus.PENDING
        assert st.id.startswith("subtask-0-")

    def test_from_dict_missing_fields(self):
        st = SubTask.from_dict({}, 5)
        assert st.description == ""
        assert st.focus == ""
        assert st.tools_needed == []


# =============================================================================
# AgentInput Tests
# =============================================================================

class TestAgentInput:

    def test_basic_input(self):
        ai = AgentInput(message="hello")
        assert ai.message == "hello"
        assert ai.files == []
        assert ai.config is None

    def test_input_with_config(self):
        cfg = AgentInputConfig(provider="openai", model="gpt-4o", level=2)
        ai = AgentInput(message="test", config=cfg)
        assert ai.config.provider == "openai"
        assert ai.config.level == 2
