# Operational Specifications Reference

> **Purpose:** Complete operational specifications for scaling, error handling, observability, etc.  
> **Referenced by:** [MASTER_PLAN.md](../plan/MASTER_PLAN.md) Section 4.5

---

## Overview

| Topic | Section | Purpose |
|-------|---------|---------|
| Scaling Logic | §1 | How levels 1-4 work (including Level 2 Router) |
| Web Search Fallback | §2 | Provider fallback chain |
| Error Handling | §3 | Retry, backoff, fallback strategies |
| Vector Store | §4 | Embedding and chunking config |
| Event Bus | §5, §5.1 | Events, EventType, and EventBus class |
| Rate Limiting | §6 | Per-provider and global limits |
| Cost Tracking | §7 | Per request/session/daily/monthly |
| Checkpoints | §8 | Human-in-the-loop triggers |
| Observability | §9 | Logging, metrics, tracing |
| Runtime Folder | §10 | Blueprint vs runtime instances |
| JSON Parsing | §11 | Safe LLM output parsing |
| Engine Architecture | §12 | Strategy pattern for scaling levels |
| Checkpoint Transport | §13 | How humans receive/respond to checkpoints |
| Document Parser | §14 | doc_parser tool spec |
| Config Precedence | §15 | Resolution order for duplicate fields |
| Extensions Config | §16 | extensions.yaml schema |
| State Management | §17 | StateManager for agent instance lifecycle |
| Skill Triggers | §18 | ISkill trigger evaluation by Engine |

---

## 1. Scaling Level Transition Logic

**Scaling is CONFIG-DRIVEN, not automatic.** The engine does NOT auto-escalate.

```yaml
# agent.yaml
scaling_level: 1  # User explicitly sets this
```

| Level | When to Use | Config |
|-------|-------------|--------|
| 1 | Simple tasks, single focus | `scaling_level: 1` |
| 2 | Tasks with distinct categories | `scaling_level: 2` |
| 3 | Complex tasks needing parallel research | `scaling_level: 3` |
| 4 | Production with full observability | `scaling_level: 4` |

**Level 2 Router Pattern:**

> **Addresses ambiguity #10.** Level 2 uses an LLM classifier to route inputs.

```yaml
# agent.yaml — Level 2 config
scaling_level: 2

router:
  # The LLM classifies input into one of these categories
  categories:
    - name: "factual"
      description: "Questions about facts, data, or current events"
      tools: ["web_search", "vector_store"]
      system_prompt: "You are a factual research assistant. Be precise and cite sources."
      
    - name: "analysis"
      description: "Requests requiring document analysis, comparison, or synthesis"
      tools: ["doc_parser", "vector_store"]
      system_prompt: "You are an analytical assistant. Compare, contrast, and synthesize."
      
    - name: "general"
      description: "General conversation, greetings, or unclear intent"
      tools: []
      system_prompt: "You are a helpful assistant."
  
  # If classifier confidence is below this, use default_category
  min_confidence: 0.6
  default_category: "general"    # Explicit fallback (fixes #10). Must match a category name.
```

```python
# core/engine.py — Level 2 routing logic
from core.types import Message, MessageRole, Response, SubTask

async def classify_input(self, user_message: str) -> tuple[str, float]:
    """
    Use LLM to classify user input into a category.
    Returns: (category_name, confidence 0.0-1.0)
    """
    categories_desc = "\n".join(
        f"- {cat['name']}: {cat['description']}" 
        for cat in self.config["router"]["categories"]
    )
    
    classify_prompt = f"""Classify this user message into exactly ONE category.

Categories:
{categories_desc}

User message: "{user_message}"

Respond with ONLY JSON: {{"category": "name", "confidence": 0.0-1.0}}"""
    
    response = await self.provider.chat(
        [Message(role=MessageRole.USER, content=classify_prompt)],
        temperature=0.0  # Deterministic classification
    )
    
    parsed = _parse_json_safe(response.content)
    category = parsed.get("category", "general")
    confidence = parsed.get("confidence", 0.0)
    
    # Fall back to default_category if confidence too low (fixes #10)
    min_conf = self.config["router"].get("min_confidence", 0.6)
    default_cat = self.config["router"].get("default_category", "general")
    if confidence < min_conf:
        category = default_cat
    
    return category, confidence


async def route_and_execute(self, user_message: str, context: Context) -> Response:
    """
    Level 2: Classify input, select specialized agent config, execute.
    """
    category, confidence = await self.classify_input(user_message)
    
    # Find matching category config (fixes #10: use explicit default_category, not list[-1])
    default_cat_name = self.config["router"].get("default_category", "general")
    default_config = next(
        (c for c in self.config["router"]["categories"] if c["name"] == default_cat_name),
        self.config["router"]["categories"][-1]  # Ultimate fallback if misconfigured
    )
    cat_config = next(
        (c for c in self.config["router"]["categories"] if c["name"] == category),
        default_config
    )
    
    # Build specialized context with category-specific system prompt + tools
    system_msg = Message(role=MessageRole.SYSTEM, content=cat_config["system_prompt"])
    available_tools = [self.registry.tools[t] for t in cat_config["tools"] 
                       if t in self.registry.tools]
    tool_schemas = [t.to_schema() for t in available_tools]
    
    return await self.provider.chat(
        messages=[system_msg] + context.messages,
        tools=tool_schemas if tool_schemas else None
    )
```

---

**Level 3 Task Decomposition Algorithm:**

> `SubTask` type is defined in [types.md](types.md) §5.

```python
from core.types import SubTask, Message, MessageRole

async def decompose_task(self, task: str, context: Context) -> List[SubTask]:
    """
    Orchestrator uses LLM to decompose tasks dynamically.
    """
    decompose_prompt = f"""Analyze this task and break it into 2-5 independent subtasks.

Task: {task}

Rules:
- Each subtask must be completable by a single worker independently
- Subtasks must be parallelizable (no dependencies between them)
- Each subtask should take roughly equal effort

Respond with ONLY a JSON array, no other text:
[{{"subtask": "description", "focus": "specific area", "tools_needed": ["tool1"]}}]"""
    
    response = await self.provider.chat(
        [Message(role=MessageRole.USER, content=decompose_prompt)],
        temperature=0.2  # Low temperature for structured output
    )
    return _parse_subtasks(response.content)
```

**parse_subtasks implementation (fixes #2):**

```python
import json
import re
from typing import List
from core.types import SubTask

def _parse_subtasks(llm_output: str) -> List[SubTask]:
    """
    Parse LLM output into SubTask objects.
    Handles common LLM output issues: markdown fences, extra text, malformed JSON.
    """
    # Step 1: Extract JSON array from response (handles ```json fences)
    json_str = llm_output.strip()
    
    # Remove markdown code fences if present
    fence_match = re.search(r'```(?:json)?\s*\n?(\[.*?\])\s*```', json_str, re.DOTALL)
    if fence_match:
        json_str = fence_match.group(1)
    else:
        # Try to find raw JSON array (fixes #8: non-greedy to avoid spanning unrelated brackets)
        array_match = re.search(r'(\[.*?\])', json_str, re.DOTALL)
        if array_match:
            json_str = array_match.group(1)
    
    # Step 2: Parse JSON
    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError:
        # Fallback: treat entire input as single subtask
        return [SubTask.from_dict({"subtask": llm_output, "focus": "general"}, 0)]
    
    # Step 3: Validate it's a list
    if not isinstance(parsed, list):
        parsed = [parsed]
    
    # Step 4: Convert dicts to SubTask objects
    subtasks = []
    for i, item in enumerate(parsed):
        if isinstance(item, dict):
            subtasks.append(SubTask.from_dict(item, i))
    
    # Step 5: Ensure at least one subtask
    if not subtasks:
        subtasks = [SubTask.from_dict({"subtask": llm_output, "focus": "general"}, 0)]
    
    return subtasks
```

---

## 2. Web Search Fallback Strategy

```yaml
# extensions/tools/web_search/config.yaml
providers:
  primary: tavily
  fallback:
    - serper
    - duckduckgo  # No API key needed, last resort
    
tavily:
  api_key: "${TAVILY_API_KEY}"
  timeout_seconds: 10
  
serper:
  api_key: "${SERPER_API_KEY}"
  timeout_seconds: 10
  
# If all providers fail, return error with helpful message
on_all_fail: "error"  # or "empty" to return empty results
```

**Fallback Logic:**

```python
import logging
from typing import List, Optional
from core.types import Context, Result, ResultStatus
from core.interfaces.tool import ITool

logger = logging.getLogger(__name__)

class SearchProvider:
    """Internal adapter wrapping a single search API (Tavily, Serper, etc.)."""
    def __init__(self, name: str, config: dict):
        self.name = name
        self.config = config
    async def search(self, query: str, **kwargs) -> list:
        raise NotImplementedError

# Concrete search providers (audit #20):
# Each subclass overrides search() with the real API call.
# The mapping below is used by WebSearchTool.initialize() to instantiate
# providers by config name.

class TavilySearchProvider(SearchProvider):
    """Tavily API adapter. Requires TAVILY_API_KEY in config."""
    async def search(self, query: str, **kwargs) -> list:
        import aiohttp
        timeout = aiohttp.ClientTimeout(total=self.config.get("timeout_seconds", 10))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post("https://api.tavily.com/search", json={
                "api_key": self.config.get("api_key", ""),
                "query": query,
                "max_results": kwargs.get("num_results", 5),
            }) as resp:
                data = await resp.json()
                return [{"title": r["title"], "url": r["url"],
                         "snippet": r.get("content", "")}
                        for r in data.get("results", [])]

class SerperSearchProvider(SearchProvider):
    """Serper.dev API adapter. Requires SERPER_API_KEY in config."""
    async def search(self, query: str, **kwargs) -> list:
        import aiohttp
        timeout = aiohttp.ClientTimeout(total=self.config.get("timeout_seconds", 10))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get("https://google.serper.dev/search",
                headers={"X-API-KEY": self.config.get("api_key", "")},
                params={"q": query, "num": kwargs.get("num_results", 5)},
            ) as resp:
                data = await resp.json()
                return [{"title": r["title"], "url": r["link"],
                         "snippet": r.get("snippet", "")}
                        for r in data.get("organic", [])]

class DuckDuckGoSearchProvider(SearchProvider):
    """DuckDuckGo fallback — no API key required."""
    async def search(self, query: str, **kwargs) -> list:
        from duckduckgo_search import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=kwargs.get("num_results", 5)):
                results.append({"title": r["title"], "url": r["href"],
                                "snippet": r["body"]})
        return results

# Name-to-class mapping used by WebSearchTool.initialize()
SEARCH_PROVIDER_CLASSES: dict[str, type] = {
    "tavily": TavilySearchProvider,
    "serper": SerperSearchProvider,
    "duckduckgo": DuckDuckGoSearchProvider,
}

class WebSearchTool(ITool):
    """
    Web search tool with provider fallback.
    
    NOTE (fixes #18): `_providers` is a list of SearchProvider adapters
    built during initialize(). `get_providers()` returns them in fallback
    order. `_log_error()` logs failures per provider.
    """
    
    def __init__(self):
        self._providers: List[SearchProvider] = []
        self._fallback_config: dict = {}
    
    async def initialize(self, config: dict) -> None:
        """Build provider chain from config (loaded from web_search/config.yaml)."""
        self._fallback_config = config
        provider_names = [config.get("providers", {}).get("primary", "tavily")]
        provider_names += config.get("providers", {}).get("fallback", [])
        for name in provider_names:
            # Audit #20: Use concrete provider class if available, else base
            cls = SEARCH_PROVIDER_CLASSES.get(name, SearchProvider)
            self._providers.append(cls(name, config.get(name, {})))
    
    def get_providers(self) -> List[SearchProvider]:
        """Return providers in fallback order (primary first)."""
        return self._providers
    
    def _log_error(self, provider_name: str, error: Exception) -> None:
        """Log a provider-specific search failure."""
        logger.warning(f"Search provider '{provider_name}' failed: {error}")
    
    # NOTE (fixes #2): Signature matches ITool.execute(context, params) — context first.
    async def execute(self, context: Context, params: dict) -> Result:
        # Audit #11: Validate params before loop to avoid swallowing KeyError
        if "query" not in params:
            return Result(
                status=ResultStatus.ERROR, data=None,
                error_message="Missing required parameter: 'query'",
                error_type="ValidationError",
            )
        
        for provider in self.get_providers():  # Ordered by config
            try:
                results = await provider.search(params["query"])
                return Result(status=ResultStatus.SUCCESS, data=results)
            except (KeyboardInterrupt, SystemExit, MemoryError):
                raise  # Audit #11: never swallow fatal system errors
            except Exception as e:
                self._log_error(provider.name, e)
                continue  # Try next provider
        
        # All failed
        return Result(
            status=ResultStatus.ERROR,
            data=None,
            error_message="All search providers failed. Check API keys.",
            error_type="SearchProviderError"
        )
```

**Web Search Tool Parameter Schema (fixes #14):**

> This is the canonical `parameters` property for the `web_search` tool.
>
> **NOTE (audit #13):** This continues the `WebSearchTool` class defined above.
> Both code blocks form a **single class**. When implementing, combine all
> properties (`name`, `version`, `description`, `parameters`, `returns`) and
> methods (`initialize`, `execute`, `get_providers`, `_log_error`) into one
> `class WebSearchTool(ITool)` in `extensions/tools/web_search/tool.py`.

```python
class WebSearchTool(ITool):
    @property
    def name(self) -> str:
        return "web_search"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    @property
    def description(self) -> str:
        return (
            "Search the web for information. Use when you need current "
            "information not in your training data. Returns a list of search "
            "results with titles, URLs, and snippets."
        )
    
    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query"
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return",
                    "default": 5,
                    "minimum": 1,
                    "maximum": 20
                },
                "search_depth": {
                    "type": "string",
                    "enum": ["basic", "advanced"],
                    "description": "Search depth. 'advanced' includes more sources.",
                    "default": "basic"
                }
            },
            "required": ["query"]
        }
    
    @property
    def returns(self) -> dict:
        return {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "snippet": {"type": "string"},
                    "score": {"type": "number", "description": "Relevance 0-1"}
                }
            }
        }
```

---

## 3. Error Handling Strategy

```yaml
# config/agent.yaml
error_handling:
  # Retry configuration
  max_retries: 3
  retry_delay_ms: 1000           # Initial delay
  retry_backoff: "exponential"   # exponential | linear | constant
  retry_max_delay_ms: 30000      # Cap at 30 seconds
  
  # What errors to retry
  retryable_errors:
    - "RateLimitError"
    - "TimeoutError"
    - "ConnectionError"
    - "ServiceUnavailable"
  
  # What errors to NOT retry
  fatal_errors:
    - "AuthenticationError"
    - "ValidationError"
    - "NotFoundError"
  
  # Fallback behavior
  on_max_retries: "error"        # error | fallback_provider | skip
  fallback_provider: "local"     # Only if on_max_retries = fallback_provider
```

**Retry Implementation:**

```python
async def execute_with_retry(self, func, *args, **kwargs) -> Result:
    config = self.error_config
    delay = config.retry_delay_ms
    
    for attempt in range(config.max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            error_type = type(e).__name__
            
            if error_type in config.fatal_errors:
                return Result(status=ResultStatus.ERROR,
                            data=None,
                            error_message=str(e), 
                            error_type=error_type)
            
            if error_type in config.retryable_errors and attempt < config.max_retries:
                await asyncio.sleep(delay / 1000)
                if config.retry_backoff == "exponential":
                    delay = min(delay * 2, config.retry_max_delay_ms)
                continue
            
            # Max retries exceeded
            if config.on_max_retries == "fallback_provider":
                return await self.try_fallback(func, *args, **kwargs)
            
            return Result(status=ResultStatus.ERROR,
                        data=None,
                        error_message=f"Max retries exceeded: {e}",
                        retries=attempt)
```

---

## 4. Vector Store Configuration

```yaml
# extensions/tools/vector_store/config.yaml
backend: chromadb              # chromadb | pinecone | qdrant

chromadb:
  persist_directory: "./data/chromadb"
  
embedding:
  model: "text-embedding-3-small"  # OpenAI embedding model
  provider: "openai"               # Which provider for embeddings
  dimensions: 1536                 # Model output dimensions
  
chunking:
  strategy: "recursive"            # recursive | sentence | fixed
  chunk_size: 512                  # Target tokens per chunk
  chunk_overlap: 50                # Overlap tokens between chunks
  
collections:
  default:
    name: "agent_memory"
    metadata_schema:
      source: "string"             # Where content came from
      type: "string"               # document | message | etc
      timestamp: "datetime"
  
  documents:
    name: "parsed_documents"
    metadata_schema:
      filename: "string"
      page: "integer"
      format: "string"             # pdf | docx | md
```

> **Relationship to IMemory (fixes #11):**
>
> The `vector_store` tool and `IMemory.search()`/`IMemory.store()` operate on
> the **same underlying backend** (e.g., ChromaDB). They are NOT separate databases.
>
> - **IMemory** is the system-level singleton injected into Context. The Engine
>   calls it internally for conversation storage and vector retrieval.
> - **vector_store tool** is the LLM-facing wrapper. When the LLM calls
>   `vector_store.execute(params)`, the tool delegates to `context.memory.store()`
>   or `context.memory.search()` under the hood.
>
> ```python
> # extensions/tools/vector_store/tool.py
> class VectorStoreTool(ITool):
>     @property
>     def name(self) -> str: return "vector_store"
>     @property
>     def version(self) -> str: return "1.0.0"
>     @property
>     def description(self) -> str:
>         return ("Store or search content in vector memory. Use 'store' to save "
>                 "information for later retrieval. Use 'search' to find relevant "
>                 "previously stored content by semantic similarity.")
>     
>     @property
>     def parameters(self) -> dict:  # Audit #21: was missing
>         return {
>             "type": "object",
>             "properties": {
>                 "action": {
>                     "type": "string", "enum": ["store", "search"],
>                     "description": "Whether to store or search content"
>                 },
>                 "content": {
>                     "type": "string",
>                     "description": "Content to store (required for 'store' action)"
>                 },
>                 "query": {
>                     "type": "string",
>                     "description": "Search query (required for 'search' action)"
>                 },
>                 "collection": {
>                     "type": "string", "default": "default",
>                     "description": "Collection name for organizing entries"
>                 },
>                 "metadata": {
>                     "type": "object", "default": {},
>                     "description": "Metadata to attach (store action only)"
>                 },
>                 "limit": {
>                     "type": "integer", "default": 5, "minimum": 1, "maximum": 50,
>                     "description": "Max results to return (search action only)"
>                 }
>             },
>             "required": ["action"]
>         }
>
>     async def execute(self, context: Context, params: dict) -> Result:
>         action = params.get("action", "search")
>         if action == "store":
>             entry_id = await context.memory.store(
>                 content=params["content"],
>                 metadata=params.get("metadata", {}),
>                 collection=params.get("collection", "default"),
>             )
>             return Result(status=ResultStatus.SUCCESS, data={"entry_id": entry_id})
>         elif action == "search":
>             results = await context.memory.search(
>                 query=params["query"],
>                 collection=params.get("collection", "default"),
>                 limit=params.get("limit", 5),
>             )
>             return Result(status=ResultStatus.SUCCESS, data=[
>                 {"content": r.entry.content, "score": r.score,
>                  "metadata": r.entry.metadata, "id": r.entry.id}
>                 for r in results
>             ])
> ```

---

## 5. Event Bus Message Format

```python
import uuid as _uuid
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Any

class EventType(Enum):
    """All valid event types in the system"""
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

@dataclass
class Event:
    """
    Event message format.
    
    NOTE (fixes #6): `timestamp`, `agent_id`, `trace_id`, and `task_id` have
    sensible defaults so callers only need to provide `type` and `payload`.
    The Engine (or any publisher) can override them when richer context is available.
    """
    type: EventType              # Event type enum
    payload: dict[str, Any]      # Event-specific payload
    
    # Defaulted fields — callers CAN override but don't have to
    timestamp: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)  # Always UTC
    )
    agent_id: str = "unknown"    # Overridden by Engine with real agent ID
    task_id: Optional[str] = None  # Current task (if any)
    trace_id: str = field(
        default_factory=lambda: f"trace-{_uuid.uuid4().hex[:12]}"
    )
    parent_span_id: Optional[str] = None

# Example event (minimal — defaults fill in timestamp, trace_id, etc.)
Event(
    type=EventType.TOOL_CALLED,
    payload={
        "tool_name": "web_search",
        "params": {"query": "AI frameworks"},
        "context_tokens": 1200
    },
    agent_id="agent-123",
    task_id="task-456",
)
```

### 5.1 EventBus Class Interface (fixes #7)

> This is the `EventBus` class forward-referenced by `Context.bus` in [types.md](types.md) §4.

```python
from typing import Callable, List, Dict, Optional, Awaitable
from core.types import Context

# Type alias for event handlers
EventHandler = Callable[[Event], Awaitable[None]]

class EventBus:
    """
    In-process async event bus for inter-extension communication.
    Implements publish-subscribe pattern. Defined in core/bus.py.
    """
    
    def __init__(self):
        self._handlers: Dict[EventType, List[EventHandler]] = {}
    
    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """
        Register a handler for an event type.
        
        Args:
            event_type: The EventType enum value to listen for.
            handler: Async callable that receives an Event.
        """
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
                return_exceptions=True
            )
            for result in results:
                if isinstance(result, Exception):
                    logger.error(f"Event handler error: {result}")
    
    def clear(self) -> None:
        """Remove all handlers (used in testing and shutdown)."""
        self._handlers.clear()
```

---

## 6. Rate Limiting Configuration

```yaml
# config/providers.yaml
claude:
  api_key: "${ANTHROPIC_API_KEY}"
  rate_limits:
    type: "token"                 # token | request
    tokens_per_minute: 100000     # TPM limit
    requests_per_minute: 1000     # RPM limit
    concurrent_requests: 10       # Max parallel calls
    
openai:
  api_key: "${OPENAI_API_KEY}"
  rate_limits:
    type: "token"
    tokens_per_minute: 90000
    requests_per_minute: 500
    concurrent_requests: 5

# Global rate limiting (across all providers)
global_rate_limits:
  enabled: true
  tokens_per_minute: 200000      # Total budget across providers
  cost_per_1k_tokens:
    claude-sonnet: 0.003
    gpt-4o: 0.005
  monthly_budget_usd: 100        # Stop if exceeded
```

**Rate Limiter Implementation:**

```python
class RateLimiter:
    """Token bucket rate limiter"""
    
    async def acquire(self, tokens: int, provider: str) -> bool:
        """
        Request tokens. Returns True if allowed, False if rate limited.
        Blocks until tokens available if within timeout.
        """
        pass
    
    def get_usage(self, provider: str) -> dict:
        """Get current minute's usage stats"""
        return {
            "tokens_used": self.tokens_used[provider],
            "tokens_remaining": self.tokens_limit[provider] - self.tokens_used[provider],
            "requests_used": self.requests_used[provider],
            "reset_at": self.reset_time[provider]
        }
```

---

## 7. Cost Tracking

```python
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List
from core.types import Usage

logger = logging.getLogger(__name__)

@dataclass
class CostEntry:
    """Single cost record"""
    timestamp: datetime          # Fixes #5: always UTC
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    task_id: str
    session_id: str

class CostTracker:
    """
    Tracks costs per request, session, and globally.
    
    NOTE (fixes #3): Constructor takes the parsed pricing dict (from
    config/pricing.yaml). The Engine loads pricing.yaml and passes it here.
    NOTE (fixes #4): self.entries is initialized in __init__.
    """
    
    def __init__(self, pricing: dict):
        """
        Args:
            pricing: Parsed config/pricing.yaml dict. Schema:
                {
                    "claude": {"claude-sonnet-4-20250514": {"input": 0.003, "output": 0.015}},
                    "openai": {"gpt-4o": {"input": 0.005, "output": 0.015}},
                    "local": {"*": {"input": 0.0, "output": 0.0}},
                }
        """
        self.pricing: dict = pricing
        self.entries: List[CostEntry] = []
    
    def record(self, usage: Usage, provider: str, model: str, 
               task_id: str, session_id: str) -> CostEntry:
        """Record usage and calculate cost"""
        cost = self.calculate_cost(usage, provider, model)
        entry = CostEntry(
            timestamp=datetime.now(timezone.utc),  # Fixes #5: UTC, not local
            provider=provider,
            model=model,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            cost_usd=cost,
            task_id=task_id,
            session_id=session_id
        )
        self.entries.append(entry)
        return entry
    
    def get_session_cost(self, session_id: str) -> float:
        """Total cost for a session"""
        return sum(e.cost_usd for e in self.entries if e.session_id == session_id)
    
    def get_daily_cost(self) -> float:
        """Total cost today (UTC)"""
        today = datetime.now(timezone.utc).date()
        return sum(e.cost_usd for e in self.entries if e.timestamp.date() == today)
    
    def get_monthly_cost(self) -> float:
        """Total cost this month (UTC)"""
        this_month = datetime.now(timezone.utc).replace(day=1).date()
        return sum(e.cost_usd for e in self.entries if e.timestamp.date() >= this_month)
    
    def calculate_cost(self, usage: Usage, provider: str, model: str) -> float:
        """
        Calculate cost from token usage.
        
        NOTE: self.pricing is the dict passed to __init__, loaded from
        config/pricing.yaml by the Engine. Schema:
            pricing:
              claude:
                claude-sonnet-4-20250514:
                  input: 0.003     # USD per 1K input tokens
                  output: 0.015    # USD per 1K output tokens
              openai:
                gpt-4o:
                  input: 0.005
                  output: 0.015
              local:
                "*":               # Wildcard: all local models
                  input: 0.0
                  output: 0.0
        """
        if provider == "local":
            return 0.0
        
        # Fixes #13: Graceful fallback for models not in pricing.yaml
        provider_rates = self.pricing.get(provider)
        if not provider_rates:
            logger.warning(f"No pricing data for provider '{provider}', assuming $0")
            return 0.0
        
        rates = provider_rates.get(model)
        if not rates:
            # Try wildcard
            rates = provider_rates.get("*")
        if not rates:
            logger.warning(
                f"No pricing data for model '{model}' under provider '{provider}'. "
                f"Available models: {list(provider_rates.keys())}. Assuming $0."
            )
            return 0.0
        
        prompt_cost = (usage.prompt_tokens / 1000) * rates["input"]
        completion_cost = (usage.completion_tokens / 1000) * rates["output"]
        return prompt_cost + completion_cost
```

---

## 8. Human-in-the-Loop Checkpoints

```yaml
# config/agent.yaml
checkpoints:
  enabled: true
  
  # What triggers a checkpoint
  triggers:
    - type: "tool_call"
      tools: ["execute_code", "delete_file", "send_email"]  # Dangerous tools
      action: "require_approval"
      
    - type: "cost_threshold"
      threshold_usd: 1.0          # Pause after $1 spent on single task
      action: "require_approval"
      
    - type: "iteration_count"
      max_iterations: 10          # Pause after 10 tool calls
      action: "notify"            # notify | require_approval
      
    - type: "response_quality"
      # Replaces 'confidence_low' (fix #9). Confidence is measured by
      # asking the LLM to self-evaluate its last response.
      # Engine appends: "Rate your confidence in this answer 0.0-1.0 as JSON."
      threshold: 0.5              # If self-reported confidence < 50%
      action: "require_approval"
  
  # Timeout for human response
  timeout_seconds: 300            # 5 minutes
  on_timeout: "cancel"            # cancel | continue | retry_notify
```

**Confidence source (fixes #9):**

The engine does NOT produce a confidence score automatically. Instead, when the
`response_quality` trigger is enabled, the engine runs a **self-evaluation step** after
each response:

```python
async def evaluate_confidence(self, response: Response, context: Context) -> float:
    """
    Ask the LLM to self-evaluate its confidence in the response.
    Only called when response_quality checkpoint is enabled.
    """
    eval_prompt = f"""You just gave this response:
\"\"\"
{response.content[:500]}
\"\"\"

Rate your confidence that this response fully and correctly answers the user's question.
Consider: Did you have enough information? Are there assumptions? Could you be wrong?

Respond with ONLY JSON: {{"confidence": 0.0-1.0, "reason": "brief explanation"}}"""
    
    eval_response = await self.provider.chat(
        [Message(role=MessageRole.USER, content=eval_prompt)],
        temperature=0.0
    )
    
    parsed = _parse_json_safe(eval_response.content)
    return parsed.get("confidence", 1.0)  # Default high if parsing fails
```

**Checkpoint Implementation:**

```python
from dataclasses import dataclass
from core.types import Context
from core.bus import EventBus, Event, EventType

@dataclass
class CheckpointResult:
    approved: bool
    skipped: bool = False
    notified: bool = False
    timed_out: bool = False
    feedback: Optional[str] = None

class CheckpointManager:
    """
    Manages human-in-the-loop checkpoints.
    
    NOTE (fixes #17): Constructor requires config, bus, and transport.
    Created by ProductionStrategy (Level 4) during Engine initialization.
    """
    
    def __init__(self, config: dict, bus: 'EventBus', 
                 transport: 'CheckpointTransport'):
        """
        Args:
            config: Checkpoint config from agent.yaml (triggers, timeout, etc.)
            bus: EventBus for publishing CHECKPOINT_REACHED events.
            transport: How to present checkpoints to humans (stdin, webhook).
        """
        self.config = config
        self.bus = bus
        self.transport = transport
        self._triggers = config.get("triggers", [])
    
    def get_trigger_config(self, trigger_type: str) -> Optional[dict]:
        """Find trigger config by type."""
        return next((t for t in self._triggers if t["type"] == trigger_type), None)
    
    def should_trigger(self, trigger_config: Optional[dict], metadata: dict) -> bool:
        """Evaluate whether this checkpoint should fire."""
        if not trigger_config:
            return False
        # Implementation checks thresholds against metadata
        return True  # Simplified
    
    async def wait_for_human_response(self, task_id: str) -> 'HumanResponse':
        """Delegate to the configured transport."""
        return await self.transport.prompt_human(
            task_id=task_id,
            description="Checkpoint approval required",
            metadata={}
        )
    
    async def check(self, context: Context, trigger_type: str, 
                   metadata: dict) -> CheckpointResult:
        """
        Check if checkpoint is needed and wait for approval if so.
        """
        checkpoint_config = self.get_trigger_config(trigger_type)
        
        if not self.should_trigger(checkpoint_config, metadata):
            return CheckpointResult(approved=True, skipped=True)
        
        # Publish checkpoint event (fixes #16: pass agent_id + task_id from context)
        await self.bus.publish(Event(
            type=EventType.CHECKPOINT_REACHED,
            payload={
                "trigger": trigger_type,
                "metadata": metadata,
                "requires_approval": checkpoint_config["action"] == "require_approval"
            },
            agent_id=context.agent_id,
            task_id=context.task_id,
        ))
        
        if checkpoint_config["action"] == "notify":
            return CheckpointResult(approved=True, notified=True)
        
        # Wait for human approval
        try:
            response = await asyncio.wait_for(
                self.wait_for_human_response(context.task_id),
                timeout=self.config.get("timeout_seconds", 300)
            )
            return CheckpointResult(
                approved=response.approved,
                feedback=response.feedback
            )
        except asyncio.TimeoutError:
            if self.config.get("on_timeout", "cancel") == "continue":
                return CheckpointResult(approved=True, timed_out=True)
            else:
                return CheckpointResult(approved=False, timed_out=True)
```

---

## 9. Observability Output Format

```yaml
# config/agent.yaml
observability:
  enabled: true
  
  # Log output
  logging:
    format: "json"                # json | text
    level: "INFO"                 # DEBUG | INFO | WARNING | ERROR
    output:
      - type: "console"
      - type: "file"
        path: "./logs/agent.log"
        rotation: "daily"
        retention_days: 30
      - type: "external"          # For production
        url: "${LOG_ENDPOINT}"
        format: "otlp"            # OpenTelemetry format
  
  # Metrics
  metrics:
    enabled: true
    exporter: "prometheus"        # prometheus | otlp | none
    port: 9090
    
  # Tracing
  tracing:
    enabled: true
    exporter: "otlp"              # otlp | jaeger | zipkin | none
    endpoint: "${OTLP_ENDPOINT}"
    sample_rate: 1.0              # 1.0 = 100% sampling
```

**Log entry format (JSON Lines):**

```json
{
  "timestamp": "2026-02-08T23:00:00.000Z",
  "level": "INFO",
  "logger": "agent.engine",
  "message": "Tool executed successfully",
  "trace_id": "abc123",
  "span_id": "def456",
  "agent_id": "agent-1",
  "task_id": "task-789",
  "attributes": {
    "tool_name": "web_search",
    "duration_ms": 1234,
    "tokens_used": 500
  }
}
```

---

## 10. Runtime Folder Purpose

```
agents/
├── blueprints/              # YAML definitions (static, version controlled)
│   └── research_agent.yaml  # Agent configuration template
│
└── runtime/                 # Runtime instances (dynamic, not version controlled)
    ├── __init__.py
    ├── agent_factory.py     # Creates agent instances from blueprints
    └── instances/           # Active agent state (gitignored)
        └── agent-123/       # Per-instance folder
            ├── state.json   # Current agent state
            ├── memory.db    # Session memory
            └── logs/        # Instance-specific logs
```

**Blueprints vs Runtime:**

| Aspect | blueprints/ | runtime/ |
|--------|-------------|----------|
| Content | YAML configs | Python code + dynamic state |
| Git | ✅ Tracked | ❌ Gitignored |
| Purpose | Define agent behavior | Execute agent instances |
| When used | Loaded at startup | Created per request/session |

> `AgentInstance` type is defined in [types.md](types.md) §6.

```python
# agents/runtime/agent_factory.py
from typing import List  # Audit #23: was missing
from core.types import AgentInstance

class AgentFactory:
    def __init__(self, blueprints_dir: Path, runtime_dir: Path):
        self.blueprints_dir = blueprints_dir
        self.runtime_dir = runtime_dir
    
    def load_blueprint(self, name: str) -> dict:
        """Load a blueprint YAML by name."""
        import yaml
        path = self.blueprints_dir / f"{name}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Blueprint '{name}' not found at {path}")
        with open(path) as f:
            return yaml.safe_load(f)
    
    def create(self, blueprint_name: str, session_id: str) -> AgentInstance:
        """
        Create a runtime agent from a blueprint.
        """
        blueprint = self.load_blueprint(blueprint_name)
        
        instance_dir = self.runtime_dir / f"instances/{session_id}"
        instance_dir.mkdir(parents=True, exist_ok=True)
        
        return AgentInstance(
            id=session_id,
            blueprint=blueprint,
            state_file=instance_dir / "state.json",
            memory_file=instance_dir / "memory.db"
        )
    
    def list_blueprints(self) -> List[str]:
        """List available blueprint names."""
        return [p.stem for p in self.blueprints_dir.glob("*.yaml")]
```

---

## 11. _parse_json_safe Utility

> Used by Level 2 router and confidence evaluation.
>
> **NOTE (fixes #29):** This function extracts JSON **objects** (`{}`) only.
> It is intentionally object-only because all callers expect `dict` return types.
> For JSON arrays, use `_parse_subtasks()` (§1) which has its own array extraction.

```python
import json
import re

def _parse_json_safe(llm_output: str) -> dict:
    """
    Safely extract a JSON **object** from LLM output.
    Handles: markdown fences, extra text, nested objects.
    Returns empty dict on failure.
    
    NOTE: This returns dict only. For JSON arrays, use _parse_subtasks().
    """
    text = llm_output.strip()
    
    # Remove markdown code fences
    fence = re.search(r'```(?:json)?\s*\n?(\{.*?\})\s*```', text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        # Fixes #5: Use balanced-brace matching for nested JSON instead of
        # non-greedy `{.*?}` which breaks on `{"a": {"b": 1}}`.
        # Find the first `{` and match until braces balance.
        # Audit #18: Skip braces inside JSON string literals to avoid
        # premature termination on values like `{"text": "use {curly}"}`.
        start = text.find('{')
        if start != -1:
            depth = 0
            in_string = False
            escape = False
            for i, ch in enumerate(text[start:], start):
                if escape:
                    escape = False
                    continue
                if ch == '\\':
                    escape = True
                    continue
                if ch == '"' and not escape:
                    in_string = not in_string
                    continue
                if in_string:
                    continue
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        text = text[start:i+1]
                        break
            else:
                # Braces never balanced — try raw parse anyway
                text = text[start:]
    
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}
```

---

## 12. Engine Architecture (fixes #14)

> `core/engine.py` handles all 4 scaling levels using a **strategy pattern**, not a monolithic if/else.
>
> **NOTE (fixes #26/#27):** The Engine owns the full lifecycle: it creates
> the `AgentFactory`, `StateManager`, `EventBus`, and `IMemory`. It also
> constructs the `Context` object and exposes `run_full()` as the primary
> entry point called by `main.py`.

```python
# core/engine.py
import uuid
import time
import yaml
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, List
from core.types import (
    Context, Response, Message, MessageRole, AgentConfig,
    AgentInput, ToolCall,
)
from core.bus import EventBus
from core.state import StateManager
from agents.runtime.agent_factory import AgentFactory

logger = logging.getLogger(__name__)

class ExecutionStrategy(ABC):
    """
    Base strategy for each scaling level.
    
    NOTE (fixes #15): Strategies receive engine, provider, registry, and config
    via their constructor so they can access LLM calls, tools, and settings.
    
    Audit #1: Strategies MUST call `self.engine.record_tool_call(tc)` for every
    ToolCall the LLM emits during execution. This populates Engine._all_tool_calls
    which feeds into AgentOutput.metadata.tools_called and debug.tool_calls.
    """
    
    def __init__(self, engine: 'Engine', provider: 'IProvider', registry: 'Registry', config: dict):
        self.engine = engine   # Back-reference for record_tool_call()
        self.provider = provider
        self.registry = registry
        self.config = config
    
    @abstractmethod
    async def execute(self, user_message: str, context: Context) -> Response:
        pass

class SingleAgentStrategy(ExecutionStrategy):
    """Level 1: Basic loop — send message, get response, handle tool calls."""
    async def execute(self, user_message: str, context: Context) -> Response:
        # Basic agentic loop: chat → tool_call → tool_result → chat → ...
        pass

class RouterStrategy(ExecutionStrategy):
    """Level 2: Classify input, route to specialized config."""
    async def execute(self, user_message: str, context: Context) -> Response:
        # classify_input() → route_and_execute() (see §1 above)
        # Uses self.provider for classification, self.registry.tools for routing
        pass

class OrchestratorStrategy(ExecutionStrategy):
    """Level 3: Decompose into subtasks, spawn workers, synthesize."""
    async def execute(self, user_message: str, context: Context) -> Response:
        # decompose_task() → spawn workers → gather results → synthesize
        pass

class ProductionStrategy(ExecutionStrategy):
    """
    Level 4: Level 3 + checkpoints, observability, cost tracking.
    
    NOTE (fixes #15): `bus` is injected after construction via `set_bus()`
    because the Engine creates the EventBus and needs to pass it to the
    strategy after both are constructed.
    """
    
    def __init__(self, provider: 'IProvider', registry: 'Registry', config: dict):
        super().__init__(provider, registry, config)
        self._bus: Optional[EventBus] = None
        self.cost_tracker = CostTracker(config.get("pricing", {}))
        self._checkpoint_transport = self._create_transport(config)
        # CheckpointManager created lazily after bus is set
        self.checkpoint_mgr: Optional[CheckpointManager] = None
    
    def set_bus(self, bus: EventBus) -> None:
        """
        Called by Engine after EventBus is created.
        Completes initialization of CheckpointManager.
        """
        self._bus = bus
        self.checkpoint_mgr = CheckpointManager(
            config=self.config.get("checkpoints", {}),
            bus=bus,
            transport=self._checkpoint_transport,
        )
    
    def _create_transport(self, config: dict) -> 'CheckpointTransport':
        """Create transport based on config."""
        transport_type = config.get("checkpoints", {}).get("transport", "stdin")
        if transport_type == "webhook":
            return WebhookTransport()  # See §13
        return StdinTransport()
    
    async def execute(self, user_message: str, context: Context) -> Response:
        # Wraps OrchestratorStrategy with CheckpointManager, CostTracker, etc.
        pass

class Engine:
    """
    Main engine. Selects strategy based on config `scaling_level`.
    
    NOTE (fixes #26/#27): The Engine now owns StateManager, AgentFactory,
    EventBus, and IMemory. It creates Context objects and exposes run_full()
    as the entry point for main.py.
    """
    STRATEGIES = {
        1: SingleAgentStrategy,
        2: RouterStrategy,
        3: OrchestratorStrategy,
        4: ProductionStrategy,
    }
    
    # Memory backend registry (see interfaces.md §4)
    MEMORY_BACKENDS = {
        "chromadb": "extensions.tools.vector_store.ChromaMemory",
        "sqlite": "extensions.tools.vector_store.SQLiteMemory",
        "in_memory": "core.memory.InMemoryMemory",
    }
    
    def __init__(self, config: dict, registry: 'Registry',
                 project_root: Optional[Path] = None):
        self.registry = registry
        self.config = config
        self._project_root = project_root or Path(".")
        self._all_tool_calls: List[ToolCall] = []  # Fixes #2: accumulated per request
        
        # Resolve primary provider
        provider_name = config.get("default_provider", "claude")
        self.provider = registry.providers[provider_name]
        
        # Create EventBus
        self.bus = EventBus()
        
        # Create IMemory (see interfaces.md §4 for config schema)
        self.memory = self._create_memory(config)
        
        # Create StateManager and AgentFactory
        runtime_dir = self._project_root / "agents" / "runtime" / "instances"
        self.state_manager = StateManager(runtime_dir)
        self.agent_factory = AgentFactory(
            blueprints_dir=self._project_root / "agents" / "blueprints",
            runtime_dir=self._project_root / "agents" / "runtime",
        )
        
        # Create strategy with injected dependencies (fixes #15, audit #1)
        level = config.get("scaling_level", 1)
        strategy_cls = self.STRATEGIES.get(level, SingleAgentStrategy)
        self.strategy = strategy_cls(
            engine=self,              # Audit #1: engine ref for record_tool_call()
            provider=self.provider,
            registry=registry,
            config=config
        )
        
        # Wire EventBus into ProductionStrategy if Level 4 (fixes #15)
        if isinstance(self.strategy, ProductionStrategy):
            self.strategy.set_bus(self.bus)
    
    def _create_memory(self, config: dict) -> 'IMemory':
        """Instantiate the configured memory backend."""
        memory_cfg = config.get("memory", {"backend": "in_memory", "config": {}})
        backend_name = memory_cfg["backend"]
        # Dynamic import of memory backend class
        backend_path = self.MEMORY_BACKENDS.get(backend_name)
        if not backend_path:
            raise ValueError(f"Unknown memory backend: {backend_name}")
        module_path, class_name = backend_path.rsplit(".", 1)
        import importlib
        module = importlib.import_module(module_path)
        memory_cls = getattr(module, class_name)
        return memory_cls(**memory_cfg.get("config", {}))
    
    def record_tool_call(self, tool_call: ToolCall) -> None:
        """Called by strategies to accumulate tool calls (audit #1)."""
        self._all_tool_calls.append(tool_call)
    
    async def start(self) -> None:
        """
        Async initialization — MUST be called after __init__() and before run_full().
        Handles async setup that __init__() cannot (audit #3/#19).
        
        Usage in main.py:
            engine = Engine(config, registry, project_root)
            await engine.start()   # <-- required
            output = await engine.run_full(agent_input)
        """
        # Initialize memory backend (audit #3)
        await self.memory.initialize()
        
        # Load pricing.yaml for cost tracking (audit #16)
        pricing_path = self._project_root / "config" / "pricing.yaml"
        if pricing_path.exists():
            import yaml as _yaml
            self._pricing = _yaml.safe_load(pricing_path.read_text()) or {}
        else:
            self._pricing = {}
            logger.info("No config/pricing.yaml found; cost tracking disabled")
        
        # Update CostTracker if Level 4 (audit #16)
        if isinstance(self.strategy, ProductionStrategy):
            self.strategy.cost_tracker = CostTracker(self._pricing)
        
        # Validate blueprint references (audit #12)
        blueprint_name = self.config.get("blueprint", "research_agent")
        try:
            blueprint = self.agent_factory.load_blueprint(blueprint_name)
            self._validate_blueprint(blueprint)
        except FileNotFoundError:
            logger.warning(f"Blueprint '{blueprint_name}' not found, skipping validation")
        
        # Resolve model via precedence chain (audit #17)
        provider_name = self.config.get("default_provider", "claude")
        provider_cfg = {}
        providers_path = self._project_root / "config" / "providers.yaml"
        if providers_path.exists():
            import yaml as _yaml
            all_providers = _yaml.safe_load(providers_path.read_text()) or {}
            provider_cfg = all_providers.get(provider_name, {})
        blueprint_cfg = {}
        try:
            blueprint_cfg = self.agent_factory.load_blueprint(blueprint_name)
        except FileNotFoundError:
            pass
        self.resolved_model = resolve_model({}, blueprint_cfg, self.config, provider_cfg)
    
    def _build_context(self, agent_input: AgentInput, task_id: str,
                       session_id: str) -> Context:
        """
        Construct Context from AgentInput.
        
        NOTE (fixes #14): This is where Context objects are created.
        main.py calls run_full() which calls this method.
        """
        return Context(
            agent_id=session_id,
            config=AgentConfig(
                scaling_level=self.config.get("scaling_level", 1),
                provider=self.config.get("default_provider", "claude"),
                model=self.config.get("model", "claude-sonnet-4-20250514"),
                debug=self.config.get("debug", False),
            ),
            messages=[Message(role=MessageRole.USER, content=agent_input.message)],
            current_turn=0,
            task_id=task_id,
            memory=self.memory,
            bus=self.bus,
        )
    
    def _build_output(self, response: Response, context: Context,
                      start_time: float) -> dict:
        """
        Transform Response into AgentOutput dict.
        NOTE: self._all_tool_calls is populated by the strategy during execution.
        """
        return {
            "response": response.content,
            "metadata": {
                "sources_used": context.shared_state.get("sources", []),
                "tools_called": [tc.name for tc in self._all_tool_calls],
                "tokens_used": response.usage.total_tokens,
                "duration_ms": int((time.time() - start_time) * 1000),
                "provider": response.model,
                "scaling_level": self.config.get("scaling_level", 1),
            },
            "artifacts": context.shared_state.get("artifacts", []),
            "debug": {
                "thought_process": context.shared_state.get("thoughts", []),
                "tool_calls": [tc.__dict__ for tc in self._all_tool_calls],
            }
        }
    
    async def run(self, user_message: str, context: Context) -> Response:
        """Low-level: run strategy with pre-built Context."""
        return await self.strategy.execute(user_message, context)
    
    async def run_full(self, agent_input: AgentInput,
                       session_id: Optional[str] = None) -> dict:
        """
        High-level entry point called by main.py.
        
        Creates Context, runs strategy, builds AgentOutput dict.
        Flow: AgentInput → _build_context() → strategy.execute() → _build_output() → dict
        
        Args:
            agent_input: Validated user input.
            session_id: Optional. Reuse an existing session for multi-turn
                        chat (audit #7). If None, creates a new session.
        """
        self._all_tool_calls = []  # Reset per request
        task_id = f"task-{uuid.uuid4().hex[:8]}"
        if session_id is None:
            session_id = f"session-{uuid.uuid4().hex[:8]}"
        
        # Reuse existing session or create new one (audit #7)
        existing = await self.state_manager.get_session(session_id)
        if existing:
            instance = existing
        else:
            blueprint_name = self.config.get("blueprint", "research_agent")
            instance = self.agent_factory.create(blueprint_name, session_id)
            await self.state_manager.create_session(instance)
        
        context = self._build_context(agent_input, task_id, session_id)
        start_time = time.time()
        
        # Skill matching happens here — see §18 for _match_skill() + wrapping logic
        skill = self._match_skill(agent_input.message)
        if skill:
            result = await skill.execute(context, {"message": agent_input.message})
            # Audit #5: skill tool calls are NOT tracked in _all_tool_calls.
            # Skills orchestrate tools internally; per-call tracking would
            # require skills to accept an engine reference (future enhancement).
            response = Response(
                content=result.data if isinstance(result.data, str) else json.dumps(result.data),
                tool_calls=[],
                stop_reason=StopReason.END_TURN,
                usage=Usage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
                model=self.config.get("model", "unknown"),
            )
            logger.info("Skill '%s' handled request; tool_calls/usage not tracked", skill.name)
        else:
            response = await self.strategy.execute(agent_input.message, context)
        
        return self._build_output(response, context, start_time)
    
    async def shutdown(self) -> None:
        """Graceful shutdown: save state, cleanup extensions, clear bus."""
        await self.state_manager.cleanup()
        await self.memory.cleanup()  # Audit #4: IMemory.cleanup() was missing
        for ext in list(self.registry.providers.values()) + \
                   list(self.registry.tools.values()) + \
                   list(self.registry.skills.values()):
            await ext.cleanup()
        self.bus.clear()
```

---

## 13. Checkpoint Transport Mechanism (fixes #17)

> Specifies how `CheckpointManager.wait_for_human_response()` receives human input.

The transport is **pluggable** via a `CheckpointTransport` interface:

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

@dataclass
class HumanResponse:
    """Response from human at a checkpoint."""
    approved: bool
    feedback: Optional[str] = None

class CheckpointTransport(ABC):
    """How to present checkpoints to humans and receive responses."""
    
    @abstractmethod
    async def prompt_human(self, task_id: str, description: str, 
                           metadata: dict) -> HumanResponse:
        """
        Present the checkpoint to a human and wait for response.
        Implementations must handle their own timeout logic.
        """
        pass

class StdinTransport(CheckpointTransport):
    """CLI-based: prompts via stdin (default for local development)."""
    async def prompt_human(self, task_id: str, description: str,
                           metadata: dict) -> HumanResponse:
        # Uses asyncio.to_thread(input, ...) to avoid blocking
        print(f"\n⏸️  CHECKPOINT: {description}")
        print(f"   Task: {task_id}")
        response = await asyncio.to_thread(input, "Approve? [y/N]: ")
        approved = response.strip().lower() in ("y", "yes")
        feedback = None
        if not approved:
            feedback = await asyncio.to_thread(input, "Feedback (optional): ")
        return HumanResponse(approved=approved, feedback=feedback or None)

class WebhookTransport(CheckpointTransport):
    """HTTP-based: POST to webhook, poll for response (for production)."""
    async def prompt_human(self, task_id: str, description: str,
                           metadata: dict) -> HumanResponse:
        # POST checkpoint to webhook_url, then poll for approval
        pass
```

```yaml
# config/agent.yaml
checkpoints:
  enabled: true
  transport: "stdin"             # stdin | webhook
  webhook_url: "${CHECKPOINT_WEBHOOK_URL}"  # Only if transport=webhook
  # ... triggers as defined in §8
```

---

## 14. Document Parser Tool Specification (fixes #20)

```yaml
# extensions/tools/doc_parser/config.yaml
supported_formats:
  - pdf         # Uses pypdf
  - docx        # Uses python-docx
  - md          # Uses markdown
  - txt         # Plain text

pdf:
  extract_images: false          # Whether to extract embedded images
  max_pages: 100                 # Max pages to parse per document
  
chunking:
  enabled: true                  # Auto-chunk large documents
  strategy: "recursive"          # recursive | page | paragraph
  chunk_size: 512                # Target tokens per chunk
  chunk_overlap: 50              # Overlap tokens
```

```python
class DocParserTool(ITool):
    """
    Parses documents into structured text. Supports PDF, DOCX, MD, TXT.
    """
    
    @property
    def name(self) -> str:
        return "doc_parser"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    @property
    def description(self) -> str:
        return (
            "Parse a document file and extract its text content. "
            "Supports PDF, DOCX, Markdown, and plain text files. "
            "Returns structured text with page/section metadata. "
            "Use when the user provides a file path or URL to a document."
        )
    
    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the document file"
                },
                "format": {
                    "type": "string",
                    "enum": ["pdf", "docx", "md", "txt", "auto"],
                    "description": "Document format. 'auto' detects from extension.",
                    "default": "auto"
                },
                "pages": {
                    "type": "string",
                    "description": "Page range for PDF, e.g. '1-5' or '1,3,5'. Default: all.",
                    "default": "all"
                },
                "chunk": {
                    "type": "boolean",
                    "description": "Whether to chunk the output for vector storage.",
                    "default": False  # NOTE (fixes #25): Python `False`, not JSON `false`
                }
            },
            "required": ["file_path"]
        }
    
    @property
    def returns(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Extracted text content"},
                "pages": {"type": "integer", "description": "Total pages (PDF only)"},
                "format": {"type": "string", "description": "Detected format"},
                "chunks": {
                    "type": "array",
                    "description": "Chunked text (only if chunk=true)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "metadata": {"type": "object"}
                        }
                    }
                }
            }
        }
    
    # --- Audit #15: _get_parser was called but never defined ---
    def _get_parser(self, fmt: str) -> Optional[Callable]:
        """
        Return an async parser function for the given format.
        Returns None if format is unsupported.
        
        Each parser has signature: async (file_path: Path, params: dict) -> tuple[str, dict]
        returning (extracted_text, metadata_dict).
        """
        parsers = {
            "pdf": self._parse_pdf,
            "docx": self._parse_docx,
            "md": self._parse_md,
            "txt": self._parse_txt,
        }
        return parsers.get(fmt)
    
    async def _parse_pdf(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Extract text from PDF using pypdf."""
        from pypdf import PdfReader
        reader = PdfReader(str(file_path))
        pages_param = params.get("pages", "all")
        # Parse page range
        if pages_param == "all":
            page_indices = range(len(reader.pages))
        else:
            page_indices = self._parse_page_range(pages_param, len(reader.pages))
        text = "\n\n".join(reader.pages[i].extract_text() or "" for i in page_indices)
        return text, {"pages": len(reader.pages)}
    
    async def _parse_docx(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Extract text from DOCX using python-docx."""
        from docx import Document
        doc = Document(str(file_path))
        text = "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return text, {"paragraphs": len(doc.paragraphs)}
    
    async def _parse_md(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Read Markdown file as-is (already text)."""
        text = file_path.read_text(encoding="utf-8")
        return text, {"format": "md"}
    
    async def _parse_txt(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Read plain text file."""
        text = file_path.read_text(encoding="utf-8")
        return text, {"format": "txt"}
    
    @staticmethod
    def _parse_page_range(spec: str, total: int) -> list[int]:
        """Parse '1-5' or '1,3,5' into list of 0-based page indices."""
        indices = []
        for part in spec.split(","):
            if "-" in part:
                start, end = part.split("-", 1)
                indices.extend(range(int(start) - 1, min(int(end), total)))
            else:
                idx = int(part) - 1
                if 0 <= idx < total:
                    indices.append(idx)
        return indices
    
    # --- Audit #14: _chunk_text was called but never defined ---
    def _chunk_text(self, text: str, metadata: dict) -> list[dict]:
        """
        Split text into chunks for vector storage.
        Uses config from initialize() (chunk_size, chunk_overlap).
        Returns list of {"text": str, "metadata": dict} dicts.
        """
        chunk_size = self._config.get("chunking", {}).get("chunk_size", 512)
        overlap = self._config.get("chunking", {}).get("chunk_overlap", 50)
        
        # Simple character-based chunking (recursive strategy placeholder)
        chunks = []
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk_text = text[start:end]
            chunks.append({
                "text": chunk_text,
                "metadata": {**metadata, "chunk_index": len(chunks)}
            })
            start = end - overlap  # Overlap with previous chunk
        return chunks
    
    async def initialize(self, config: dict) -> None:
        """Store config for chunking parameters."""
        self._config = config
    
    async def execute(self, context: Context, params: dict) -> Result:
        """Parse document and return text content."""
        file_path = Path(params["file_path"])
        if not file_path.exists():
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"File not found: {file_path}",
                error_type="FileNotFoundError"
            )
        
        fmt = params.get("format", "auto")
        if fmt == "auto":
            fmt = file_path.suffix.lstrip(".").lower()
        
        # Delegate to format-specific parser
        parser = self._get_parser(fmt)
        if not parser:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"Unsupported format: {fmt}",
                error_type="UnsupportedFormatError"
            )
        
        text, metadata = await parser(file_path, params)
        
        result_data = {
            "text": text,
            "format": fmt,
            **metadata
        }
        
        if params.get("chunk", False):
            result_data["chunks"] = self._chunk_text(text, metadata)
        
        return Result(status=ResultStatus.SUCCESS, data=result_data)
```

---

## 15. Configuration Precedence Rules (fixes #21)

> When the same field appears in multiple config files, this is the resolution order.

| Priority | Source | Example |
|----------|--------|---------|
| 1 (highest) | **Runtime override** (CLI args, API params) | `--provider openai` |
| 2 | **Blueprint YAML** (`agents/blueprints/*.yaml`) | `provider: "claude"` |
| 3 | **Agent config** (`config/agent.yaml`) | `default_provider: "claude"` |
| 4 (lowest) | **Provider defaults** (`config/providers.yaml`) | `model: "claude-sonnet-4-20250514"` |

**Conflict resolution for `model` field (fixes #21):**

- `providers.yaml` defines the **default model per provider** (used when no override exists)
- `agent.yaml` defines the **global default model** (overrides provider default)
- Blueprint YAML defines the **per-agent model** (overrides agent.yaml)
- Runtime params override everything

```python
def resolve_model(runtime_params: dict, blueprint: dict, 
                  agent_config: dict, provider_config: dict) -> str:
    """Resolve model name using precedence chain."""
    return (
        runtime_params.get("model")
        or blueprint.get("model")
        or agent_config.get("model")
        or provider_config.get("model")
        or "claude-sonnet-4-20250514"  # Ultimate fallback
    )
```

---

## 16. Extensions Configuration Schema (fixes #18)

> Defines `config/extensions.yaml` — referenced by MASTER_PLAN.md §3.3 and §5.

```yaml
# config/extensions.yaml
# Lists which extensions to load and their configuration.
# The Registry scans only extensions listed here (not all of extensions/).

providers:
  - name: "claude"
    path: "extensions/providers/claude"   # Relative to project root
    enabled: true
    config:                               # Passed to initialize()
      api_key: "${ANTHROPIC_API_KEY}"
  
  - name: "openai"
    path: "extensions/providers/openai"
    enabled: true
    config:
      api_key: "${OPENAI_API_KEY}"
  
  - name: "local"
    path: "extensions/providers/local"
    enabled: false                        # Disabled by default
    config:
      base_url: "http://localhost:11434"

tools:
  - name: "web_search"
    path: "extensions/tools/web_search"
    enabled: true
    config: {}                            # Uses tool's own config.yaml
  
  - name: "doc_parser"
    path: "extensions/tools/doc_parser"
    enabled: true
    config: {}
  
  - name: "vector_store"
    path: "extensions/tools/vector_store"
    enabled: true
    config: {}

skills:
  - name: "research"
    path: "extensions/skills/research"
    enabled: true
    config: {}
```

**Schema rules:**
- Each entry must have `name`, `path`, and `enabled`
- `config` is optional; merged with the extension's own `config.yaml` if present
- Extensions with `enabled: false` are not loaded by the Registry
- Order within each section does not matter (Registry handles dependency ordering)

**Blueprint vs extensions.yaml validation (fixes #19):**

> When a blueprint references a tool or skill (e.g., `tools: [web_search]`) that
> is `enabled: false` in `extensions.yaml`, the Engine raises a **startup error**
> with a clear message listing the missing extensions. This is checked after
> `Registry.discover()` completes and before any request is processed.

```python
# In Engine.__init__() after registry.discover():
def _validate_blueprint(self, blueprint: dict) -> None:
    """Ensure all blueprint-referenced tools/skills are registered."""
    missing_tools = [
        t for t in blueprint.get("tools", [])
        if t not in self.registry.tools
    ]
    missing_skills = [
        s for s in blueprint.get("skills", [])
        if s not in self.registry.skills
    ]
    if missing_tools or missing_skills:
        raise ValueError(
            f"Blueprint '{blueprint.get('name')}' references disabled/missing extensions: "
            f"tools={missing_tools}, skills={missing_skills}. "
            f"Enable them in config/extensions.yaml or remove from blueprint."
        )
```

**Config merge semantics (fixes #10):**

When both `extensions.yaml` config and the extension's own `config.yaml` exist,
merging follows these rules:

1. **Shallow merge at top level:** Keys from `extensions.yaml` override matching
   keys in the extension's `config.yaml`.
2. **Extension config is the base:** The extension's `config.yaml` provides defaults.
3. **extensions.yaml wins on conflict:** Any key present in both files uses the
   `extensions.yaml` value.

> [!WARNING]
> **Shallow merge limitation (fixes #22):** `base.update(override)` is a
> top-level-only merge. If the extension's config has a nested dict like
> `tavily: {api_key: "...", timeout: 10}` and extensions.yaml overrides
> `config: {tavily: {timeout: 5}}`, the entire `tavily` dict is replaced,
> **losing** `api_key`. To avoid this, keep extensions.yaml overrides
> at the top level or duplicate all nested keys when overriding.

```python
# Merge implementation (in Registry._load_from_manifest):
import yaml

def _merge_config(ext_config_path: Path, override: dict) -> dict:
    """Merge extension's own config.yaml with extensions.yaml overrides.
    
    WARNING: This is a SHALLOW merge. Nested dicts are replaced entirely,
    not merged recursively. See #22 for rationale.
    
    Audit #22: ext_config_path is constructed by _load_from_manifest as:
        ext_config_path = project_root / entry["path"] / "config.yaml"
    where entry["path"] comes from extensions.yaml (e.g., "extensions/tools/web_search").
    See the updated _load_from_manifest in interfaces.md §6 for the call site.
    """
    base = {}
    if ext_config_path.exists():
        with open(ext_config_path) as f:
            base = yaml.safe_load(f) or {}
    # Shallow merge: override wins on conflict
    base.update(override)
    return base
```

> Example: If `web_search/config.yaml` has `timeout_seconds: 10` and
> `extensions.yaml` has `config: {timeout_seconds: 5}`, the merged result
> is `timeout_seconds: 5` (extensions.yaml wins).

---

## 17. State Management Specification (fixes MASTER_PLAN state.py gap)

> **Purpose:** Defines `core/state.py` — the lightweight state manager referenced
> by MASTER_PLAN.md Phase 1 step 1.7 but never specified.

`state.py` provides a `StateManager` class that coordinates `AgentInstance` lifecycle,
session creation, and state persistence. It is NOT the same as `AgentInstance.save_state()`
(which persists a single instance). StateManager orchestrates multiple instances.

```python
# core/state.py
from pathlib import Path
from typing import Optional, Dict
from core.types import AgentInstance

class StateManager:
    """
    Manages agent instance lifecycle and session state.
    Created once by Engine at startup.
    """
    
    def __init__(self, runtime_dir: Path):
        """
        Args:
            runtime_dir: Path to agents/runtime/instances/ folder.
        """
        self.runtime_dir = runtime_dir
        self._instances: Dict[str, AgentInstance] = {}
    
    async def create_session(self, instance: AgentInstance) -> None:
        """Register a new agent instance for tracking."""
        self._instances[instance.id] = instance
        instance.state_file.parent.mkdir(parents=True, exist_ok=True)
    
    async def get_session(self, session_id: str) -> Optional[AgentInstance]:
        """Retrieve an active session by ID."""
        return self._instances.get(session_id)
    
    async def save_all(self) -> None:
        """Persist state for all active instances."""
        for instance in self._instances.values():
            await instance.save_state()
    
    async def cleanup(self) -> None:
        """Save all state and clear references on shutdown."""
        await self.save_all()
        self._instances.clear()
    
    def list_sessions(self) -> list[str]:
        """List all active session IDs."""
        return list(self._instances.keys())
```

---

## 18. ISkill Trigger Evaluation (fixes #20)

> **Purpose:** Specifies who evaluates `ISkill.triggers` and when.

Skill triggers are evaluated by the **Engine** (not the Router). The evaluation
applies at **all scaling levels** and is checked before the normal agentic loop.

```python
# In Engine — called before strategy.execute()
def _match_skill(self, user_message: str) -> Optional['ISkill']:
    """
    Check if any registered skill's triggers match the user message.
    Uses simple substring matching (case-insensitive).
    
    Returns the first matching skill, or None if no match.
    Skills are checked in registration order.
    """
    msg_lower = user_message.lower()
    for skill in self.registry.skills.values():
        for trigger in skill.triggers:
            if trigger.lower() in msg_lower:
                return skill
    return None
```

**Behavior when a skill matches:**

1. The Engine calls `skill.execute(context, params)` instead of the normal strategy
2. The skill orchestrates its own tool calls internally via `self.get_tool(name)`
3. The skill returns a `Result` which the Engine wraps into a `Response`
4. If no skill matches, the Engine proceeds with the normal strategy

```python
# In Engine.run_full() — before strategy.execute():
skill = self._match_skill(agent_input.message)
if skill:
    result = await skill.execute(context, {"message": agent_input.message})
    # Wrap skill Result into a Response for _build_output()
    response = Response(
        content=result.data if isinstance(result.data, str) else json.dumps(result.data),
        tool_calls=[],
        stop_reason=StopReason.END_TURN,
        usage=Usage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
        model=self.config.get("model", "unknown"),
    )
else:
    response = await self.strategy.execute(agent_input.message, context)
```

> [!NOTE]
> Trigger matching is intentionally simple (substring). For advanced matching
> (regex, NLP-based intent), override `_match_skill()` in a custom Engine subclass.
