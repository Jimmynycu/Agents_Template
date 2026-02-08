# Type Definitions Reference

> **Purpose:** Complete type definitions for the agent template system.  
> **Referenced by:** [MASTER_PLAN.md](../plan/MASTER_PLAN.md) Section 5

---

## Overview

| Type | Purpose |
|------|---------|
| `Message` | Single conversation message |
| `ToolCall` | Tool invocation request |
| `ToolResult` | Tool execution result |
| `ToolSchema` | MCP-compatible tool definition for LLM |
| `Response` | LLM provider response |
| `Result` | Extension execution result |
| `Context` | Execution context for extensions |

---

## 1. Message Types

```python
from dataclasses import dataclass, field
from typing import Literal, Optional, List, Any
from enum import Enum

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

## 2. ToolSchema Type (MCP-Compatible Tool Definition)

```python
@dataclass
class ToolSchema:
    """
    MCP-compatible tool definition passed to LLM providers.
    This is what the LLM sees when deciding which tools to call.
    """
    name: str                    # Unique tool identifier (snake_case)
    description: str             # What the tool does (for LLM to understand)
    input_schema: dict           # JSON Schema for parameters
    
    # Optional metadata
    returns_schema: Optional[dict] = None  # JSON Schema for return type
    examples: List[dict] = field(default_factory=list)  # Example calls
    
    def to_dict(self) -> dict:
        """Convert to provider-specific format"""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }
    
    @classmethod
    def from_tool(cls, tool: 'ITool') -> 'ToolSchema':
        """Create schema from an ITool implementation"""
        return cls(
            name=tool.name,
            description=tool.description,
            input_schema=tool.parameters,
            returns_schema=tool.returns,
        )
```

---

## 3. Response Type (from IProvider.chat())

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
```

---

## 4. Result Type (from IExtension.execute())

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

## 5. Context Type (for IExtension.execute())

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
    
    # Event bus access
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

## File Location

When implementing, create: `core/types.py`
