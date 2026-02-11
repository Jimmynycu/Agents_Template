# Customization Guide

> How to configure, extend, and personalize the Enterprise Agent Template System.

---

## 1. Configuration Overview

The system uses a layered configuration model. Settings resolve in this order (highest priority first):

| Priority | Source | File |
|----------|--------|------|
| 1 | CLI arguments | `--provider openai --level 2` |
| 2 | Blueprint YAML | `agents/blueprints/*.yaml` |
| 3 | Agent config | `config/agent.yaml` |
| 4 | Provider defaults | `config/providers.yaml` |

---

## 2. Changing the Default Provider

Edit `config/agent.yaml`:

```yaml
default_provider: openai    # claude | openai | local
model: gpt-4o               # Model name for the chosen provider
```

Or override at runtime:

```bash
python main.py --provider openai --model gpt-4o-mini "Hello"
```

---

## 3. Scaling Levels

Change the scaling level in `config/agent.yaml`:

```yaml
scaling_level: 1   # 1-4
```

| Level | Behavior | Best For |
|-------|----------|----------|
| **1** | Single agent + tools | Simple tasks, low cost |
| **2** | Router classifies and delegates | Mixed workloads |
| **3** | Orchestrator decomposes into parallel subtasks | Complex research |
| **4** | Level 3 + cost tracking, checkpoints | Production use |

### Level 2 Router Categories

Customize the router's classification categories:

```yaml
# config/agent.yaml
router:
  confidence_threshold: 0.7
  categories:
    - name: coding
      description: "Programming and debugging"
    - name: research
      description: "Information lookup and analysis"
    - name: creative
      description: "Writing and brainstorming"
    - name: math
      description: "Calculations and data analysis"
  category_overrides:
    coding:
      provider: openai
      model: gpt-4o
    research:
      provider: claude
```

---

## 4. Memory Backend

The default is `in_memory` (no persistence). For persistent vector storage:

```yaml
# config/agent.yaml
memory:
  backend: chromadb
  embedding_model: text-embedding-3-small
  chunk_size: 512
  chunk_overlap: 50
```

> **Note:** ChromaDB requires `chromadb` in your dependencies and a writable `data/` directory.

---

## 5. Creating a Custom Agent Blueprint

Create a new YAML file in `agents/blueprints/`:

```yaml
# agents/blueprints/coding_agent.yaml
name: coding_agent
description: "An AI coding assistant"

provider: openai
model: gpt-4o
scaling_level: 1

system_prompt: |
  You are an expert software engineer. Help users write,
  debug, and review code. Always explain your reasoning.

tools:
  - doc_parser
  - vector_store

skills: []

max_turns: 20
temperature: 0.3
```

Use it by setting the blueprint in `config/agent.yaml`:

```yaml
blueprint: coding_agent
```

---

## 6. Enabling Checkpoints (Level 4)

Checkpoints pause execution for human approval:

```yaml
# config/agent.yaml
scaling_level: 4
checkpoints:
  enabled: true
  transport: stdin              # stdin (CLI) or webhook (production)
  cost_threshold_usd: 1.00     # Pause when cost exceeds this

  # For webhook transport:
  # webhook_url: "https://your-server.com/checkpoint"
```

When triggered, the CLI will prompt:

```
⏸️  CHECKPOINT: Session cost $1.05 exceeds threshold $1.00
   Task: task-a1b2c3d4
Approve? [y/N]:
```

---

## 7. Extension Management

Control which extensions are loaded in `config/extensions.yaml`:

```yaml
tools:
  - name: web_search
    path: extensions/tools/web_search
    enabled: true        # Set to false to disable
    config:
      timeout: 15        # Override extension's config.yaml
```

**Rules:**
- `enabled: false` → extension is not loaded
- `config` values override the extension's own `config.yaml` (shallow merge)
- If a blueprint references a disabled extension, the Engine raises an error at startup

---

## 8. Cost Tracking

Token pricing is configured in `config/pricing.yaml`:

```yaml
claude-sonnet-4-20250514:
  input_per_million: 3.00
  output_per_million: 15.00

gpt-4o:
  input_per_million: 2.50
  output_per_million: 10.00
```

View cost in debug mode:

```bash
python main.py --debug "What is quantum computing?"
# Output includes: [tokens: 1523 | cost: $0.0089 | time: 2341ms]
```

---

## 9. Logging

```yaml
# config/agent.yaml
logging:
  level: DEBUG         # DEBUG | INFO | WARNING | ERROR
  format: json         # json | text
```

JSON format outputs structured logs suitable for log aggregation tools.

---

## 10. Event Bus Subscriptions

Subscribe to system events programmatically:

```python
from core.bus import EventBus, Event, EventType

bus = EventBus()

async def on_tool_called(event: Event):
    print(f"Tool called: {event.payload['tool']}")

bus.subscribe(EventType.TOOL_CALLED, on_tool_called)
```

Available events: `AGENT_STARTED`, `TASK_STARTED`, `TOOL_CALLED`, `TOOL_COMPLETED`, `WORKER_SPAWNED`, `CHECKPOINT_REACHED`, and more. See `core/bus.py` for the full list.
