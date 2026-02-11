"""
Enterprise Agent Template System - Type Definitions

All core data types used throughout the system.
Implements: docs/specs/types.md
"""

import json
import uuid as _uuid
from dataclasses import dataclass, field
from typing import Literal, Optional, List, Any, Dict, TYPE_CHECKING
from enum import Enum
from pathlib import Path
from datetime import datetime, timezone

if TYPE_CHECKING:
    from core.interfaces.memory import IMemory
    from core.bus import EventBus


# =============================================================================
# §1. Message Types
# =============================================================================

class MessageRole(Enum):
    """Valid message roles in a conversation."""
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class ToolCall:
    """Represents a tool call made by the assistant."""
    id: str                      # Unique ID for this call (e.g., "call_abc123")
    name: str                    # Tool name (e.g., "web_search")
    arguments: Dict[str, Any]    # Arguments passed to the tool


@dataclass
class ToolResult:
    """Result from executing a tool."""
    tool_call_id: str            # Matches ToolCall.id
    content: str                 # String result from tool (JSON-serialized if complex)
    is_error: bool = False       # True if tool execution failed


@dataclass
class Message:
    """A single message in the conversation."""
    role: MessageRole            # Who sent this message
    content: Optional[str] = None  # Text content (None if only tool_calls)
    tool_calls: List[ToolCall] = field(default_factory=list)
    tool_results: List[ToolResult] = field(default_factory=list)
    name: Optional[str] = None   # Optional name for user messages

    def to_dict(self) -> dict:
        """Convert to provider-agnostic dict format."""
        return {
            "role": self.role.value,
            "content": self.content,
            "tool_calls": [
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                for tc in self.tool_calls
            ],
            "tool_results": [
                {"tool_call_id": tr.tool_call_id, "content": tr.content,
                 "is_error": tr.is_error}
                for tr in self.tool_results
            ],
        }


# =============================================================================
# §2. Response Type (from IProvider.chat())
# =============================================================================

@dataclass
class Usage:
    """Token usage statistics."""
    prompt_tokens: int           # Tokens in the input
    completion_tokens: int       # Tokens in the output
    total_tokens: int            # Sum of above


class StopReason(Enum):
    """Why the model stopped generating."""
    END_TURN = "end_turn"
    MAX_TOKENS = "max_tokens"
    TOOL_USE = "tool_use"
    STOP_SEQUENCE = "stop_sequence"


@dataclass
class Response:
    """Response from IProvider.chat()."""
    # Core content
    content: Optional[str]       # Text response (None if only tool calls)
    tool_calls: List[ToolCall]   # Tools the model wants to call (empty if none)

    # Metadata
    stop_reason: StopReason      # Why generation stopped
    usage: Usage                 # Token usage
    model: str                   # Model that generated this

    # Provider-specific
    raw_response: Optional[Any] = None  # Original provider response for debugging

    @property
    def has_tool_calls(self) -> bool:
        """Check if response contains tool calls."""
        return len(self.tool_calls) > 0

    def to_dict(self) -> dict:
        """
        Serialize Response to a JSON-serializable dict.

        NOTE (fixes #24): Referenced by IProvider docs (interfaces.md §2).
        Used when you need to serialize a provider result (e.g., for logging
        or passing through a serialization boundary).
        """
        return {
            "content": self.content,
            "tool_calls": [
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                for tc in self.tool_calls
            ],
            "stop_reason": self.stop_reason.value,
            "usage": {
                "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens,
                "total_tokens": self.usage.total_tokens,
            },
            "model": self.model,
        }


# =============================================================================
# §3. Result Type (from IExtension.execute())
# =============================================================================

class ResultStatus(Enum):
    """Execution result status."""
    SUCCESS = "success"
    ERROR = "error"
    PARTIAL = "partial"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


@dataclass
class Result:
    """Result from IExtension.execute() or ITool.execute()."""
    # Core result
    status: ResultStatus         # Execution status
    data: Any                    # The actual result data
    # CONSTRAINT: `data` MUST be JSON-serializable (str, int, float, bool,
    # None, list, dict) because `to_tool_result()` calls `json.dumps(data)`.
    # Exception: IProvider.execute() returns Result(data=Response) — see interfaces.md §2.

    # Error information (if status == ERROR)
    error_message: Optional[str] = None
    error_type: Optional[str] = None
    error_traceback: Optional[str] = None

    # Execution metadata
    duration_ms: int = 0
    retries: int = 0

    def to_tool_result(self, tool_call_id: str) -> ToolResult:
        """Convert to ToolResult for conversation."""
        if self.status == ResultStatus.SUCCESS:
            content = json.dumps(self.data) if not isinstance(self.data, str) else self.data
            return ToolResult(tool_call_id=tool_call_id, content=content, is_error=False)
        else:
            return ToolResult(
                tool_call_id=tool_call_id,
                content=f"Error: {self.error_message}",
                is_error=True,
            )


# =============================================================================
# §4. Context Type (for IExtension.execute())
# =============================================================================

@dataclass
class AgentConfig:
    """Current agent configuration."""
    scaling_level: int           # 1-4
    provider: str                # Current provider name
    model: str                   # Current model name
    debug: bool                  # Debug mode on/off


@dataclass
class Context:
    """Execution context passed to extensions."""
    # Agent state
    agent_id: str                # Unique agent instance ID
    config: AgentConfig          # Current configuration

    # Conversation state
    messages: List[Message]      # Full conversation history
    current_turn: int            # Current turn number

    # Execution state
    task_id: str                 # Current task/request ID
    parent_task_id: Optional[str] = None  # For sub-tasks in multi-agent

    # Memory access
    memory: Optional['IMemory'] = None  # Reference to memory interface

    # Event bus access
    bus: Optional['EventBus'] = None  # Reference to event bus for publishing

    # Shared state (for multi-agent coordination)
    shared_state: Dict[str, Any] = field(default_factory=dict)

    # Cancellation
    is_cancelled: bool = False   # True if user cancelled

    def get_last_user_message(self) -> Optional[str]:
        """Get the most recent user message."""
        for msg in reversed(self.messages):
            if msg.role == MessageRole.USER and msg.content:
                return msg.content
        return None


# =============================================================================
# §5. SubTask Type (for Level 3 Orchestrator-Workers)
# =============================================================================

class SubTaskStatus(Enum):
    """Status of a decomposed subtask."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class SubTask:
    """A decomposed sub-task assigned to a worker agent."""
    id: str                      # Unique subtask ID (auto-generated UUID)
    description: str             # What this worker should do
    focus: str                   # Specific area to focus on
    tools_needed: List[str]      # Which tools this subtask requires
    index: int = 0               # Original position in decomposition
    status: SubTaskStatus = SubTaskStatus.PENDING
    result: Optional[Result] = None  # Worker's result (filled after completion)
    worker_id: Optional[str] = None  # ID of assigned worker agent

    @staticmethod
    def from_dict(d: dict, index: int) -> 'SubTask':
        """
        Create SubTask from LLM-parsed dict.

        Args:
            d: Dict with keys "subtask", "focus", "tools_needed" (all optional).
            index: Position in the decomposition list (0-based).
        """
        return SubTask(
            id=f"subtask-{_uuid.uuid4().hex[:8]}",
            description=d.get("subtask", f"Subtask {index}"),
            focus=d.get("focus", "general"),
            tools_needed=d.get("tools_needed", []),
            index=index,
        )


# =============================================================================
# §6. AgentInstance Type (for Runtime)
# =============================================================================

class AgentInstanceStatus(Enum):
    """Status of a runtime agent instance."""
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"


@dataclass
class AgentInstance:
    """A runtime agent instance created from a blueprint."""
    id: str                      # Session/instance ID
    blueprint: dict              # Loaded blueprint YAML as dict
    state_file: Path             # Path to state.json
    memory_file: Path            # Path to memory.db

    # Runtime state
    status: AgentInstanceStatus = AgentInstanceStatus.IDLE
    messages: List[Message] = field(default_factory=list)
    total_tokens_used: int = 0
    total_cost_usd: float = 0.0

    @property
    def name(self) -> str:
        """Agent name from blueprint."""
        return self.blueprint.get("name", "unnamed-agent")

    @property
    def provider(self) -> str:
        """Default provider from blueprint."""
        return self.blueprint.get("provider", "claude")

    @property
    def tools(self) -> List[str]:
        """Enabled tools from blueprint."""
        return self.blueprint.get("tools", [])

    async def save_state(self) -> None:
        """
        Persist current state to disk.

        NOTE: Messages are NOT persisted here. Conversation history is stored
        via IMemory.store_message(). save_state() only persists lightweight metadata.
        """
        state = {
            "status": self.status.value,
            "total_tokens_used": self.total_tokens_used,
            "total_cost_usd": self.total_cost_usd,
            "message_count": len(self.messages),
        }
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, indent=2))

    async def load_state(self) -> None:
        """
        Load state from disk if exists.

        NOTE: Messages must be restored separately via
        IMemory.get_conversation(self.id) after loading state.
        """
        if self.state_file.exists():
            state = json.loads(self.state_file.read_text())
            self.status = AgentInstanceStatus(state.get("status", "idle"))
            self.total_tokens_used = state.get("total_tokens_used", 0)
            self.total_cost_usd = state.get("total_cost_usd", 0.0)


# =============================================================================
# §7. AgentInput Type
# =============================================================================

@dataclass
class AgentInputConfig:
    """Optional overrides for a single request."""
    output_format: str = "markdown"   # "markdown" | "json" | "html"
    max_sources: int = 10
    depth: str = "standard"           # "quick" | "standard" | "detailed"
    provider: Optional[str] = None    # Override default LLM provider


@dataclass
class AgentInputContext:
    """Optional additional context attached to a request."""
    files: List[str] = field(default_factory=list)
    urls: List[str] = field(default_factory=list)
    history: List[dict] = field(default_factory=list)


@dataclass
class AgentInput:
    """Validated user input to the agent engine."""
    message: str                                        # Required: natural language request
    config: AgentInputConfig = field(default_factory=AgentInputConfig)
    context: AgentInputContext = field(default_factory=AgentInputContext)
