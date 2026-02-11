# Type Definitions Reference

> **Purpose:** Complete type definitions for the agent template system.  
> **Referenced by:** [MASTER_PLAN.md](../plan/MASTER_PLAN.md) Section 4.3

---

## Overview

| Type | Purpose |
|------|---------|
| `Message` | Single conversation message |
| `ToolCall` | Tool invocation request |
| `ToolResult` | Tool execution result |
| `Response` | LLM provider response |
| `Result` | Extension execution result |
| `Context` | Execution context for extensions |
| `SubTask` | Decomposed task for Level 3 workers |
| `AgentInstance` | Runtime agent created from blueprint |

---

## 1. Message Types

```python
import json
from dataclasses import dataclass, field
from typing import Literal, Optional, List, Any, Dict
from enum import Enum
from pathlib import Path
from datetime import datetime, timezone

class MessageRole(Enum):
    """Valid message roles in a conversation"""
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"

@dataclass
class ToolCall:
    """Represents a tool call made by the assistant"""
    id: str                      # Unique ID for this call (e.g., "call_abc123")
    name: str                    # Tool name (e.g., "web_search")
    arguments: dict[str, Any]    # Arguments passed to the tool

@dataclass
class ToolResult:
    """Result from executing a tool"""
    tool_call_id: str            # Matches ToolCall.id
    content: str                 # String result from tool (JSON-serialized if complex)
    is_error: bool = False       # True if tool execution failed

@dataclass
class Message:
    """A single message in the conversation"""
    role: MessageRole            # Who sent this message
    content: Optional[str] = None  # Text content (None if only tool_calls)
    tool_calls: List[ToolCall] = field(default_factory=list)  # Tools the assistant wants to call
    tool_results: List[ToolResult] = field(default_factory=list)  # Results from tool execution
    name: Optional[str] = None   # Optional name for user messages
    
    def to_dict(self) -> dict:
        """Convert to provider-agnostic dict format"""
        return {
            "role": self.role.value,
            "content": self.content,
            "tool_calls": [{"id": tc.id, "name": tc.name, "arguments": tc.arguments} 
                          for tc in self.tool_calls],
            "tool_results": [{"tool_call_id": tr.tool_call_id, "content": tr.content, 
                             "is_error": tr.is_error} for tr in self.tool_results],
        }
```

---

## 2. Response Type (from IProvider.chat())

```python
@dataclass
class Usage:
    """Token usage statistics"""
    prompt_tokens: int           # Tokens in the input
    completion_tokens: int       # Tokens in the output
    total_tokens: int            # Sum of above

class StopReason(Enum):
    """Why the model stopped generating"""
    END_TURN = "end_turn"        # Natural completion
    MAX_TOKENS = "max_tokens"    # Hit token limit
    TOOL_USE = "tool_use"        # Model wants to use a tool
    STOP_SEQUENCE = "stop_sequence"  # Hit a stop sequence

@dataclass
class Response:
    """Response from IProvider.chat()"""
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
        """Check if response contains tool calls"""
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
```

---

## 3. Result Type (from IExtension.execute())

```python
class ResultStatus(Enum):
    """Execution result status"""
    SUCCESS = "success"          # Completed successfully
    ERROR = "error"              # Failed with error
    PARTIAL = "partial"          # Partially completed
    TIMEOUT = "timeout"          # Exceeded time limit
    CANCELLED = "cancelled"      # Cancelled by user/system

@dataclass
class Result:
    """Result from IExtension.execute() or ITool.execute()"""
    # Core result
    status: ResultStatus         # Execution status
    data: Any                    # The actual result data (type depends on extension)
                                 # CONSTRAINT (fixes #19): `data` MUST be JSON-serializable
                                 # (str, int, float, bool, None, list, dict) because
                                 # `to_tool_result()` calls `json.dumps(data)`.
                                 # Extensions returning non-serializable objects must
                                 # convert them to dicts/strings before wrapping in Result.
    
    # Error information (if status == ERROR)
    error_message: Optional[str] = None
    error_type: Optional[str] = None  # e.g., "ValidationError", "APIError"
    error_traceback: Optional[str] = None  # For debugging
    
    # Execution metadata
    duration_ms: int = 0         # How long execution took
    retries: int = 0             # How many retries were needed
    
    # For tools: formatted string for LLM consumption
    def to_tool_result(self, tool_call_id: str) -> ToolResult:
        """Convert to ToolResult for conversation"""
        if self.status == ResultStatus.SUCCESS:
            content = json.dumps(self.data) if not isinstance(self.data, str) else self.data
            return ToolResult(tool_call_id=tool_call_id, content=content, is_error=False)
        else:
            return ToolResult(tool_call_id=tool_call_id, 
                            content=f"Error: {self.error_message}", is_error=True)
```

---

## 4. Context Type (for IExtension.execute())

```python
@dataclass
class AgentConfig:
    """Current agent configuration"""
    scaling_level: int           # 1-4
    provider: str                # Current provider name
    model: str                   # Current model name
    debug: bool                  # Debug mode on/off

@dataclass
class Context:
    """Execution context passed to extensions"""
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
    memory: 'IMemory'            # Reference to memory interface
    
    # Event bus access (fixes #7)
    # 'EventBus' is defined in core/bus.py — see operations.md §5 for Event/EventType
    # and operations.md §5.1 for the EventBus class interface.
    bus: 'EventBus'              # Reference to event bus for publishing
    
    # Shared state (for multi-agent coordination)
    shared_state: dict[str, Any] = field(default_factory=dict)
    
    # Cancellation
    is_cancelled: bool = False   # True if user cancelled
    
    def get_last_user_message(self) -> Optional[str]:
        """Get the most recent user message"""
        for msg in reversed(self.messages):
            if msg.role == MessageRole.USER and msg.content:
                return msg.content
        return None
```

---

## 5. SubTask Type (for Level 3 Orchestrator-Workers)

```python
class SubTaskStatus(Enum):
    """Status of a decomposed subtask (fixes #16)."""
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
    index: int = 0               # Original position in decomposition (fixes #15)
                                 # Used for: ordering results, fallback description,
                                 # and logging which subtask this is out of N.
    status: SubTaskStatus = SubTaskStatus.PENDING  # Enum, not raw string (fixes #16)
    result: Optional[Result] = None  # Worker's result (filled after completion)
    worker_id: Optional[str] = None  # ID of assigned worker agent
    
    @staticmethod
    def from_dict(d: dict, index: int) -> 'SubTask':
        """
        Create SubTask from LLM-parsed dict.
        
        Args:
            d: Dict with keys "subtask", "focus", "tools_needed" (all optional).
            index: Position in the decomposition list (0-based). Stored on the
                   SubTask for ordering results and fallback description.
        """
        import uuid
        return SubTask(
            id=f"subtask-{uuid.uuid4().hex[:8]}",
            description=d.get("subtask", f"Subtask {index}"),
            focus=d.get("focus", "general"),
            tools_needed=d.get("tools_needed", []),
            index=index,
        )
```

---

## 6. AgentInstance Type (for Runtime)

```python
class AgentInstanceStatus(Enum):
    """
    Status of a runtime agent instance (fixes #9).
    Uses Enum instead of raw strings for type safety,
    consistent with SubTaskStatus.
    """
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
    
    # Runtime state (fixes #9: Enum, not raw string)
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
        
        NOTE (fixes #5): Messages are intentionally NOT persisted here.
        Conversation history is stored via IMemory.store_message() in the
        memory.db file. save_state() only persists lightweight metadata.
        To restore full conversation, use IMemory.get_conversation(session_id).
        """
        import json as _json
        state = {
            "status": self.status.value,  # Serialize enum to string
            "total_tokens_used": self.total_tokens_used,
            "total_cost_usd": self.total_cost_usd,
            "message_count": len(self.messages),
        }
        self.state_file.write_text(_json.dumps(state, indent=2))
    
    async def load_state(self) -> None:
        """
        Load state from disk if exists.
        
        NOTE: Messages must be restored separately via
        IMemory.get_conversation(self.id) after loading state.
        """
        import json as _json
        if self.state_file.exists():
            state = _json.loads(self.state_file.read_text())
            self.status = AgentInstanceStatus(state.get("status", "idle"))  # Deserialize to enum
            self.total_tokens_used = state.get("total_tokens_used", 0)
            self.total_cost_usd = state.get("total_cost_usd", 0.0)
```

---

## 7. AgentInput Type (fixes MASTER_PLAN §4.1 gap)

> **Why this exists:** MASTER_PLAN §4.1 defines an `AgentInput` dict schema, but no
> corresponding dataclass existed in types.md. This type is the validated, structured
> form of user input that `main.py` constructs before passing to the Engine.

```python
@dataclass
class AgentInputConfig:
    """Optional overrides for a single request."""
    output_format: str = "markdown"   # "markdown" | "json" | "html"
    max_sources: int = 10             # Maximum sources to search
    depth: str = "standard"           # "quick" | "standard" | "detailed"
    provider: Optional[str] = None    # Override default LLM provider

@dataclass
class AgentInputContext:
    """Optional additional context attached to a request."""
    files: List[str] = field(default_factory=list)     # Paths to files to include
    urls: List[str] = field(default_factory=list)       # URLs to fetch and include
    history: List[dict] = field(default_factory=list)   # Previous conversation turns

@dataclass
class AgentInput:
    """Validated user input to the agent engine."""
    message: str                                        # Required: natural language request
    config: AgentInputConfig = field(default_factory=AgentInputConfig)
    context: AgentInputContext = field(default_factory=AgentInputContext)
```

---

## File Location

When implementing, create: `core/types.py`
