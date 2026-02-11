# Adding Custom Tools

> Step-by-step guide to creating and registering a new tool.

---

## Overview

Tools are **atomic operations** — single-purpose, deterministic, no orchestration. They extend `ITool` (which extends `IExtension`) so the Registry discovers them automatically.

**Examples:** web search, file reader, calculator, API caller, image generator.

---

## Step 1: Create the Tool Directory

```
extensions/tools/your_tool/
├── __init__.py
├── tool.py
└── config.yaml      # Optional
```

---

## Step 2: Implement the Tool Class

```python
# extensions/tools/your_tool/tool.py

from core.types import Context, Result, ResultStatus
from core.interfaces.tool import ITool


class YourTool(ITool):
    """One-line description of what this tool does."""

    def __init__(self):
        self._config: dict = {}

    # --- Identity (used by Registry) ---

    @property
    def name(self) -> str:
        return "your_tool"      # Must be unique across all tools

    @property
    def version(self) -> str:
        return "1.0.0"

    # --- LLM-facing metadata ---

    @property
    def description(self) -> str:
        """The LLM reads this to decide when to call your tool.
        Be specific: what it does, when to use it, what it returns."""
        return (
            "Short description of what this tool does. "
            "Use when [specific condition]. "
            "Returns [what the output looks like]."
        )

    @property
    def parameters(self) -> dict:
        """JSON Schema for input parameters (MCP-compatible)."""
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to search for"
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results",
                    "default": 5
                }
            },
            "required": ["query"]
        }

    @property
    def returns(self) -> dict:
        """JSON Schema for output (optional but recommended)."""
        return {
            "type": "object",
            "properties": {
                "results": {"type": "array"}
            }
        }

    # --- Lifecycle ---

    async def initialize(self, config: dict) -> None:
        """Called once at startup. Store config, open connections, etc."""
        self._config = config

    async def cleanup(self) -> None:
        """Called on shutdown. Close connections, flush caches."""
        pass

    async def health_check(self) -> bool:
        """Return True if the tool is operational."""
        return True

    # --- Execution ---

    async def execute(self, context: Context, params: dict) -> Result:
        """
        Main logic. Called when the LLM invokes this tool.

        Args:
            context: Agent state, memory, event bus
            params: Validated parameters matching self.parameters

        Returns:
            Result with status and JSON-serializable data
        """
        query = params["query"]
        limit = params.get("limit", 5)

        try:
            # Your logic here
            data = {"results": [f"Result for: {query}"], "count": 1}
            return Result(status=ResultStatus.SUCCESS, data=data)

        except Exception as e:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=str(e),
                error_type=type(e).__name__,
            )
```

---

## Step 3: Create the Package Init

```python
# extensions/tools/your_tool/__init__.py
from extensions.tools.your_tool.tool import YourTool
```

---

## Step 4: Add Optional Config

```yaml
# extensions/tools/your_tool/config.yaml
api_key: "${YOUR_TOOL_API_KEY}"
timeout_seconds: 10
max_retries: 3
```

---

## Step 5: Register in extensions.yaml

```yaml
# config/extensions.yaml
tools:
  # ... existing tools ...
  - name: your_tool
    path: extensions/tools/your_tool
    enabled: true
    config: {}    # Overrides values in tool's config.yaml
```

---

## Step 6: Test It

```bash
python -c "
from extensions.tools.your_tool.tool import YourTool
import asyncio
from core.types import Context, AgentConfig, MessageRole, Message

async def test():
    tool = YourTool()
    await tool.initialize({})
    
    ctx = Context(
        agent_id='test', 
        config=AgentConfig(scaling_level=1, provider='claude', model='test', debug=True),
        messages=[], current_turn=0, task_id='test-task'
    )
    result = await tool.execute(ctx, {'query': 'hello'})
    print(f'Status: {result.status.value}')
    print(f'Data: {result.data}')

asyncio.run(test())
"
```

---

## Key Rules

| Rule | Why |
|------|-----|
| `Result.data` must be JSON-serializable | `to_tool_result()` calls `json.dumps(data)` |
| `name` must be unique | Registry uses it as the lookup key |
| `description` should be detailed | The LLM reads this to decide when to use the tool |
| `parameters` must be valid JSON Schema | Used for validation and provider schema generation |
| `execute()` should never raise | Catch exceptions and return `Result(status=ERROR)` |

---

## Using Context in Your Tool

The `context` parameter gives you access to:

```python
async def execute(self, context: Context, params: dict) -> Result:
    # Access memory (vector store)
    if context.memory:
        results = await context.memory.search("query", collection="default")

    # Publish events
    if context.bus:
        await context.bus.publish(Event(
            type=EventType.TOOL_CALLED,
            payload={"tool": self.name},
        ))

    # Check cancellation
    if context.is_cancelled:
        return Result(status=ResultStatus.CANCELLED, data=None)
```

---

## Adding to a Blueprint

Once registered, add your tool to any agent blueprint:

```yaml
# agents/blueprints/my_agent.yaml
tools:
  - web_search
  - your_tool    # Now available to this agent
```
