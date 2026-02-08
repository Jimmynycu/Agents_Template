# Operational Specifications Reference

> **Purpose:** Complete operational specifications for scaling, error handling, observability, etc.  
> **Referenced by:** [MASTER_PLAN.md](../plan/MASTER_PLAN.md) Section 7

---

## Overview

| Topic | Purpose |
|-------|---------|
| Scaling Logic | How levels 1-4 work |
| Error Handling | Retry, backoff, fallback strategies |
| Rate Limiting | Per-provider and global limits |
| Cost Tracking | Per request/session/daily/monthly |
| Checkpoints | Human-in-the-loop triggers |
| Observability | Logging, metrics, tracing |
| Event Bus | Inter-extension communication |
| Vector Store | Embedding and chunking config |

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

**Level 3 Task Decomposition Algorithm:**

```python
async def decompose_task(self, task: str, context: Context) -> List[SubTask]:
    """
    Orchestrator uses LLM to decompose tasks dynamically.
    """
    decompose_prompt = f"""
    Analyze this task and break it into 2-5 independent subtasks:
    Task: {task}
    
    Rules:
    - Each subtask should be completable by a single worker
    - Subtasks should be parallelizable (no dependencies)
    - Each subtask should take roughly equal effort
    
    Output JSON array:
    [{{"subtask": "description", "focus": "specific area", "tools_needed": ["tool1"]}}]
    """
    
    response = await self.provider.chat([Message(role=MessageRole.USER, 
                                                  content=decompose_prompt)])
    return parse_subtasks(response.content)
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
async def execute(self, params: dict, context: Context) -> Result:
    for provider in self.get_providers():  # Ordered by config
        try:
            results = await provider.search(params["query"])
            return Result(status=ResultStatus.SUCCESS, data=results)
        except APIKeyMissing:
            continue  # Try next provider
        except Timeout:
            continue  # Try next provider
        except Exception as e:
            self.log_error(provider.name, e)
            continue
    
    # All failed
    return Result(
        status=ResultStatus.ERROR,
        error_message="All search providers failed. Check API keys.",
        error_type="SearchProviderError"
    )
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
  
# Embedding configuration with multi-provider fallback
embedding:
  # Provider priority (tries in order until one works)
  providers:
    - name: "openai"
      model: "text-embedding-3-small"
      dimensions: 1536
      api_key: "${OPENAI_API_KEY}"
      
    - name: "claude"
      model: "claude-3-haiku"      # Use Claude for embeddings via prompt
      dimensions: 1024             # Manually chunked
      api_key: "${ANTHROPIC_API_KEY}"
      # Note: Anthropic doesn't have native embeddings, uses prompt-based approach
      
    - name: "local"
      model: "nomic-embed-text"    # Via Ollama
      dimensions: 768
      base_url: "http://localhost:11434"
      # No API key needed
      
    - name: "sentence-transformers"
      model: "all-MiniLM-L6-v2"    # Local Python library
      dimensions: 384
      # No API needed, runs in-process
  
  # Fallback behavior
  on_all_fail: "error"            # error | skip (store without embedding)
  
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

**Embedding Fallback Implementation:**

```python
class EmbeddingService:
    """Multi-provider embedding service with fallback"""
    
    async def embed(self, text: str) -> List[float]:
        """
        Generate embedding using configured providers in order.
        Falls back to next provider if current fails.
        """
        for provider_config in self.config["embedding"]["providers"]:
            try:
                return await self._embed_with_provider(text, provider_config)
            except APIKeyMissing:
                continue  # Try next
            except ServiceUnavailable:
                continue  # Try next
            except Exception as e:
                self.log_warning(f"Provider {provider_config['name']} failed: {e}")
                continue
        
        # All failed
        if self.config["embedding"]["on_all_fail"] == "error":
            raise EmbeddingError("All embedding providers failed")
        else:
            return []  # Return empty, store without embedding
    
    async def _embed_with_provider(self, text: str, config: dict) -> List[float]:
        match config["name"]:
            case "openai":
                return await self._openai_embed(text, config)
            case "claude":
                return await self._claude_embed(text, config)  # Prompt-based
            case "local":
                return await self._ollama_embed(text, config)
            case "sentence-transformers":
                return self._sentence_transformers_embed(text, config)  # Sync
            case _:
                raise ValueError(f"Unknown provider: {config['name']}")
```

---

## 5. Event Bus Message Format

```python
from enum import Enum
from dataclasses import dataclass
from datetime import datetime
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
    """Event message format"""
    type: EventType              # Event type enum
    timestamp: datetime          # When event occurred
    agent_id: str                # Which agent emitted
    task_id: Optional[str]       # Current task (if any)
    
    # Event-specific payload
    payload: dict[str, Any]
    
    # Tracing
    trace_id: str                # For distributed tracing
    parent_span_id: Optional[str] = None

# Example event
Event(
    type=EventType.TOOL_CALLED,
    timestamp=datetime.now(),
    agent_id="agent-123",
    task_id="task-456",
    payload={
        "tool_name": "web_search",
        "params": {"query": "AI frameworks"},
        "context_tokens": 1200
    },
    trace_id="trace-789"
)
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
from dataclasses import dataclass
from datetime import datetime
from core.types import Usage

@dataclass
class CostEntry:
    """Single cost record"""
    timestamp: datetime
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    task_id: str
    session_id: str

class CostTracker:
    """Tracks costs per request, session, and globally"""
    
    def record(self, usage: Usage, provider: str, model: str, 
               task_id: str, session_id: str) -> CostEntry:
        """Record usage and calculate cost"""
        cost = self.calculate_cost(usage, provider, model)
        entry = CostEntry(
            timestamp=datetime.now(),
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
        """Total cost today"""
        today = datetime.now().date()
        return sum(e.cost_usd for e in self.entries if e.timestamp.date() == today)
    
    def get_monthly_cost(self) -> float:
        """Total cost this month"""
        this_month = datetime.now().replace(day=1).date()
        return sum(e.cost_usd for e in self.entries if e.timestamp.date() >= this_month)
    
    def calculate_cost(self, usage: Usage, provider: str, model: str) -> float:
        if provider == "local":
            # Local models: track compute time, not tokens
            # Assume $0 direct cost
            return 0.0
        
        rates = self.pricing[provider][model]  # From config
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
      
    - type: "confidence_low"
      threshold: 0.5              # If agent confidence < 50%
      action: "require_approval"
  
  # Timeout for human response
  timeout_seconds: 300            # 5 minutes
  on_timeout: "cancel"            # cancel | continue | retry_notify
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
    async def check(self, context: Context, trigger_type: str, 
                   metadata: dict) -> CheckpointResult:
        """
        Check if checkpoint is needed and wait for approval if so.
        """
        checkpoint_config = self.get_trigger_config(trigger_type)
        
        if not self.should_trigger(checkpoint_config, metadata):
            return CheckpointResult(approved=True, skipped=True)
        
        # Publish checkpoint event
        await self.bus.publish(Event(
            type=EventType.CHECKPOINT_REACHED,
            payload={
                "trigger": trigger_type,
                "metadata": metadata,
                "requires_approval": checkpoint_config["action"] == "require_approval"
            }
        ))
        
        if checkpoint_config["action"] == "notify":
            return CheckpointResult(approved=True, notified=True)
        
        # Wait for human approval
        try:
            response = await asyncio.wait_for(
                self.wait_for_human_response(context.task_id),
                timeout=self.config.timeout_seconds
            )
            return CheckpointResult(
                approved=response.approved,
                feedback=response.feedback
            )
        except asyncio.TimeoutError:
            if self.config.on_timeout == "continue":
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

```python
# agents/runtime/agent_factory.py
class AgentFactory:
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
```
