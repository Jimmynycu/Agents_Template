# Enterprise Agent Template System

> A plug-and-play AI agent framework with 4 scaling levels, extensible tools, and multi-provider support.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set API key
export ANTHROPIC_API_KEY="sk-..."

# 3. Run a query
python main.py "What is quantum computing?"

# 4. Or start interactive mode
python main.py --interactive
```

## Architecture

```
┌──────────────────────────────────────────────────────┐
│                     main.py (CLI)                     │
├──────────────────────────────────────────────────────┤
│                   Engine (core/engine.py)             │
│  ┌─────────┬─────────┬──────────────┬─────────────┐  │
│  │ Level 1 │ Level 2 │   Level 3    │   Level 4   │  │
│  │ Single  │ Router  │ Orchestrator │ Production  │  │
│  └─────────┴─────────┴──────────────┴─────────────┘  │
├──────────────────────────────────────────────────────┤
│  Registry ← extensions.yaml                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐           │
│  │Providers │  │  Tools   │  │  Skills  │           │
│  │ Claude   │  │WebSearch │  │ Research │           │
│  │ OpenAI   │  │DocParser │  │          │           │
│  │ Local    │  │VecStore  │  │          │           │
│  └──────────┘  └──────────┘  └──────────┘           │
├──────────────────────────────────────────────────────┤
│  EventBus │ StateManager │ IMemory │ AgentFactory    │
└──────────────────────────────────────────────────────┘
```

## Scaling Levels

| Level | Strategy | Description |
|-------|----------|-------------|
| **1** | Single Agent | One LLM + tools in an agentic loop |
| **2** | Router | LLM classifier routes to specialized agents |
| **3** | Orchestrator | Decomposes into parallel worker subtasks |
| **4** | Production | Level 3 + cost tracking, checkpoints, observability |

```bash
python main.py --level 2 "Compare Python and Rust performance"
```

## Project Structure

```
├── main.py                          # CLI entry point
├── requirements.txt                 # Dependencies
├── config/
│   ├── agent.yaml                   # Main configuration
│   ├── extensions.yaml              # Extension registry
│   ├── providers.yaml               # Provider API keys
│   └── pricing.yaml                 # Token pricing
├── core/
│   ├── types.py                     # All data types
│   ├── engine.py                    # Engine + 4 strategies
│   ├── bus.py                       # EventBus pub/sub
│   ├── state.py                     # StateManager
│   ├── memory.py                    # InMemoryMemory
│   ├── registry.py                  # Extension discovery
│   └── interfaces/
│       ├── extension.py             # IExtension (base)
│       ├── provider.py              # IProvider
│       ├── tool.py                  # ITool
│       ├── memory.py                # IMemory
│       └── skill.py                 # ISkill
├── extensions/
│   ├── providers/
│   │   ├── claude/provider.py       # Anthropic API
│   │   ├── openai/provider.py       # OpenAI API
│   │   └── local/provider.py        # Ollama
│   ├── tools/
│   │   ├── web_search/tool.py       # Tavily/Serper/DDG fallback
│   │   ├── doc_parser/tool.py       # PDF/DOCX/MD/TXT
│   │   └── vector_store/tool.py     # Store/search memory
│   └── skills/
│       └── research/skill.py        # Multi-step research
├── agents/
│   ├── blueprints/
│   │   └── research_agent.yaml      # Agent blueprint
│   └── runtime/
│       └── agent_factory.py         # Creates instances from blueprints
├── prompts/
│   └── system_prompts.yaml          # Reusable prompt templates
└── docs/
    ├── plan/MASTER_PLAN.md          # Master plan (spec)
    ├── specs/                       # Detailed specifications
    └── progress/PROGRESS.md         # Implementation tracker
```

## Adding a Custom Tool

Create a new folder in `extensions/tools/your_tool/`:

```python
# extensions/tools/your_tool/tool.py
from core.types import Context, Result, ResultStatus
from core.interfaces.tool import ITool

class YourTool(ITool):
    @property
    def name(self) -> str: return "your_tool"

    @property
    def version(self) -> str: return "1.0.0"

    @property
    def description(self) -> str:
        return "What this tool does and when to use it."

    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "input": {"type": "string", "description": "The input"}
            },
            "required": ["input"]
        }

    async def initialize(self, config: dict) -> None:
        pass

    async def execute(self, context: Context, params: dict) -> Result:
        return Result(status=ResultStatus.SUCCESS, data={"result": "done"})

    async def cleanup(self) -> None:
        pass

    async def health_check(self) -> bool:
        return True
```

Then register it in `config/extensions.yaml`:

```yaml
tools:
  - name: your_tool
    path: extensions/tools/your_tool
    enabled: true
    config: {}
```

## Adding a Provider

Same pattern — extend `IProvider` in `extensions/providers/your_provider/provider.py` and register in `extensions.yaml`.

## Configuration

Config precedence (highest → lowest):
1. **CLI args** (`--provider openai`)
2. **Blueprint YAML** (`agents/blueprints/*.yaml`)
3. **agent.yaml** (`config/agent.yaml`)
4. **providers.yaml** (`config/providers.yaml`)

## Documentation

- [Master Plan](docs/plan/MASTER_PLAN.md) — Full architecture and spec
- [Type Definitions](docs/specs/types.md) — All data types
- [Interfaces](docs/specs/interfaces.md) — Extension interfaces
- [Operations](docs/specs/operations.md) — Scaling, error handling, observability

## License

MIT