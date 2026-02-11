# Enterprise Agent Template System - Master Plan

> **Version:** 2.5  
> **Created:** 2026-02-08  
> **Last Updated:** 2026-02-11 14:04  
> **Status:** 🟡 In Planning

---

## 📋 Quick Navigation

| Section | Purpose |
|---------|---------|
| [Executive Summary](#1-executive-summary) | What we're building and why |
| [Decision History](#2-decision-history) | All decisions made and rationale |
| [Architecture](#3-architecture) | Complete system design |
| [Specifications](#4-specifications) | I/O contracts (brief) + links to detail files |
| [File Structure](#5-file-structure) | Every file to create with descriptions |
| [Implementation Phases](#6-implementation-phases) | Step-by-step build instructions |
| [Current Progress](#7-current-progress) | What's done, what's next |
| [Verification](#8-verification) | How to test each phase |

---

## 📚 Reference Files

> **For detailed implementations, read these files:**

| File | Content | When to Read |
|------|---------|--------------|
| [types.md](../specs/types.md) | `Message`, `Response`, `Result`, `Context` classes | When implementing `core/types.py` |
| [interfaces.md](../specs/interfaces.md) | `IProvider`, `ITool`, `IMemory`, `IExtension`, `ISkill` | When implementing `core/interfaces/` |
| [operations.md](../specs/operations.md) | Error handling, rate limiting, checkpoints, observability | When implementing Level 4 features |

---

## 1. Executive Summary

### 1.1 What We're Building
A **plug-and-play AI agent template system** that:
- Solo developers can deploy in < 5 minutes with minimal configuration
- Scales from single-agent MVP to enterprise multi-agent production
- Follows Anthropic's proven patterns (Orchestrator-Workers, MCP)
- Is future-proof for new AI technologies via extension architecture

### 1.2 First Deliverable
**Research Agent** - An agent that:
- Searches the web for information
- Parses documents (PDF, Word, Markdown)
- Stores and retrieves from vector memory
- Outputs structured reports

### 1.3 Why This Approach
Based on Anthropic's "Building Effective Agents" guide:
> "The most successful implementations use simple, composable patterns rather than complex frameworks."

We follow their core principles:
1. **Simplicity** - Start with single-agent, add complexity only when needed
2. **Transparency** - Show agent planning steps
3. **Careful ACI** - Well-designed tool interfaces

---

## 2. Decision History

All decisions made during brainstorming, with rationale:

| # | Decision | Options Considered | Choice | Rationale |
|---|----------|-------------------|--------|-----------|
| 1 | Target User | Startups, Enterprise, Solo devs, All | **Solo devs → Enterprise** | Start simple, design for scale |
| 2 | Primary Use Case | Customer Support, Coding, Research, General, Workflow | **Research Agent** | Good example of all patterns |
| 3 | Language | Python, TypeScript, Both | **Python** | Anthropic's primary language |
| 4 | I/O Format | JSON, Natural Language, Tool-based | **Tool-based (MCP-style)** | Matches Anthropic's approach |
| 5 | Skeleton Complexity | Single, Orchestrator+Worker, Full Multi-agent | **All 4 levels** | Build MVP, validate scaling |
| 6 | Integrations | Web, Docs, VectorDB, All | **All** | Full research capability |
| 7 | LLM Support | Claude-only, Multi-provider | **Multi-provider** | Maximum flexibility |
| 8 | Architecture | Fixed structure, Plugin-based | **Extension-based** | Future-proof for new tech |

---

## 3. Architecture

### 3.1 High-Level System Design

```
┌──────────────────────────────────────────────────────────────────────┐
│                          AGENT TEMPLATE                               │
├──────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌────────────────┐   ┌────────────────┐   ┌────────────────┐        │
│  │    PROVIDERS   │   │      CORE      │   │   EXTENSIONS   │        │
│  │    (LLMs)      │   │    ENGINE      │   │    REGISTRY    │        │
│  │                │   │                │   │                │        │
│  │  ┌──────────┐  │   │  ┌──────────┐  │   │  ┌──────────┐  │        │
│  │  │ Claude   │  │◄──┼──┤ Engine   │──┼──►│  │  Tools   │  │        │
│  │  └──────────┘  │   │  └──────────┘  │   │  └──────────┘  │        │
│  │  ┌──────────┐  │   │  ┌──────────┐  │   │  ┌──────────┐  │        │
│  │  │ OpenAI   │  │   │  │ Registry │  │   │  │  Skills  │  │        │
│  │  └──────────┘  │   │  └──────────┘  │   │  └──────────┘  │        │
│  │  ┌──────────┐  │   │  ┌──────────┐  │   │  ┌──────────┐  │        │
│  │  │ Local    │  │   │  │ EventBus │  │   │  │ [Future] │  │        │
│  │  └──────────┘  │   │  └──────────┘  │   │  └──────────┘  │        │
│  │                │   │                │   │                │        │
│  └────────────────┘   └────────────────┘   └────────────────┘        │
│           ▲                   ▲                   ▲                  │
│           └───────────────────┼───────────────────┘                  │
│                               │                                      │
│                    ┌──────────────────┐                              │
│                    │      CONFIG      │                              │
│                    │   (YAML files)   │                              │
│                    └──────────────────┘                              │
│                                                                       │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2 Scaling Levels

| Level | Name | Features | When to Use |
|-------|------|----------|-------------|
| 1 | Single Agent (MVP) | Basic loop, tool calling, memory | Simple tasks |
| 2 | Router Pattern | Input classification, specialized agents | Distinct task categories |
| 3 | Orchestrator-Workers | Dynamic decomposition, parallel execution | Complex research |
| 4 | Full Production | Checkpoints, observability, error recovery | Enterprise deployment |

> **Implementation details for Levels 3-4:** See [operations.md](../specs/operations.md)

### 3.3 Future-Proof Extension System

When new technology emerges:
1. Creates a new folder in `extensions/[new_tech]/`
2. Implements the `IExtension` interface
3. Registers in `config/extensions.yaml`
4. **Zero changes to core engine required**

---

## 4. Specifications

### 4.1 Input Schema

```python
AgentInput = {
    "message": str,              # Required: Natural language request
    "config": {                  # Optional: Override defaults
        "output_format": str,    # "markdown" | "json" | "html"
        "max_sources": int,      # Maximum sources to search (default: 10)
        "depth": str,            # "quick" | "standard" | "detailed"
        "provider": str,         # Override default LLM provider
    },
    "context": {                 # Optional: Additional context
        "files": List[str],      # Paths to files to include
        "urls": List[str],       # URLs to fetch and include
        "history": List[dict],   # Previous conversation turns
    }
}
```

### 4.2 Output Schema

```python
AgentOutput = {
    "response": str,             # Main output (the answer/report)
    "metadata": {
        "sources_used": List[str],
        "tools_called": List[str],
        "tokens_used": int,
        "duration_ms": int,
        "provider": str,
        "scaling_level": int,
    },
    "artifacts": List[{"type": str, "path": str, "format": str}],
    "debug": {"thought_process": List[str], "tool_calls": List[dict]}
}
```

> **Who constructs `AgentOutput`? (fixes #6):**
> The **Engine** constructs `AgentOutput` after the strategy finishes execution.
> `Response` (from `types.md` §2) is the raw LLM return. The Engine transforms it:
>
> ```python
> # In Engine.run_full() — after strategy.execute() returns:
> def _build_output(self, response: Response, context: Context,
>                   start_time: float) -> dict:
>     """
>     NOTE (fixes #2): self._all_tool_calls is a List[ToolCall] that
>     accumulates every tool call made during a single run_full() invocation.
>     It is populated by the strategy during its execution loop (each
>     time the LLM emits tool_calls, they are appended to this list).
>     It is reset to [] at the start of each run_full() call.
>     """
>     return {
>         "response": response.content,
>         "metadata": {
>             "sources_used": context.shared_state.get("sources", []),
>             "tools_called": [tc.name for tc in self._all_tool_calls],
>             "tokens_used": response.usage.total_tokens,
>             "duration_ms": int((time.time() - start_time) * 1000),
>             "provider": response.model,
>             "scaling_level": self.config.get("scaling_level", 1),
>         },
>         "artifacts": context.shared_state.get("artifacts", []),
>         "debug": {
>             "thought_process": context.shared_state.get("thoughts", []),
>             "tool_calls": [tc.__dict__ for tc in self._all_tool_calls],
>         }
>     }
> ```
>
> `AgentInput` (from `types.md` §7) is the validated input. The full flow is:
> `AgentInput → Engine.run_full() → _build_context() → Strategy.execute() → Response → Engine._build_output() → AgentOutput dict`
>
> **Two entry points (fixes #1):**
> - `Engine.run(user_message, context)` — Low-level. Caller builds Context manually.
> - `Engine.run_full(agent_input)` — High-level. Engine builds Context, runs strategy, returns dict.
>   `main.py` always uses `run_full()`. See [operations.md](../specs/operations.md) §12 for full implementation.

### 4.3 Core Type Definitions

> **📖 Read:** [types.md](../specs/types.md)

| Type | Purpose |
|------|---------|
| `Message` | Single conversation message with role, content, tool_calls |
| `Response` | LLM response with content, tool_calls, stop_reason, usage |
| `Result` | Extension execution result with status, data, error info |
| `Context` | Execution context with agent state, memory, bus access |

### 4.4 Interface Definitions

> **📖 Read:** [interfaces.md](../specs/interfaces.md)

| Interface | Purpose | Implementation File |
|-----------|---------|---------------------|
| `IProvider` | LLM provider abstraction | `core/interfaces/provider.py` |
| `ITool` | Atomic tool operations | `core/interfaces/tool.py` |
| `IMemory` | Conversation + vector memory | `core/interfaces/memory.py` |
| `IExtension` | Base for all extensions | `core/interfaces/extension.py` |
| `ISkill` | Multi-step workflows | `core/interfaces/skill.py` |

### 4.5 Operational Specifications

> **📖 Read:** [operations.md](../specs/operations.md)

| Topic | Summary |
|-------|---------|
| Scaling Logic | Config-driven (`scaling_level: 1-4`), no auto-escalation |
| Error Handling | 3 retries, exponential backoff, fallback providers |
| Rate Limiting | Per-provider TPM/RPM + global budget |
| Cost Tracking | Per request/session/daily/monthly |
| Checkpoints | Tool-based, cost-based, iteration-based triggers |
| Observability | JSON logs, Prometheus metrics, OpenTelemetry traces |

---

## 5. File Structure

```
f:\Agents_Template\
│
├── 📁 docs/
│   ├── 📁 plan/
│   │   └── MASTER_PLAN.md        # This document (concise)
│   ├── 📁 progress/
│   │   └── PROGRESS.md           # Progress tracker
│   └── 📁 specs/
│       ├── types.md              # Type definitions detail
│       ├── interfaces.md         # Interface definitions detail
│       └── operations.md         # Operational specs detail
│
├── 📁 config/
│   ├── agent.yaml                # Main agent configuration
│   ├── providers.yaml            # LLM provider configurations
│   ├── extensions.yaml           # Which extensions to load (📖 see operations.md §16)
│   └── pricing.yaml              # Token pricing per provider/model (📖 see operations.md §7)
│
├── 📁 core/
│   ├── __init__.py
│   ├── types.py                  # 📖 Implement from types.md
│   ├── 📁 interfaces/
│   │   ├── __init__.py
│   │   ├── provider.py           # 📖 Implement from interfaces.md
│   │   ├── tool.py               # 📖 Implement from interfaces.md
│   │   ├── memory.py             # 📖 Implement from interfaces.md
│   │   ├── extension.py          # 📖 Implement from interfaces.md
│   │   └── skill.py              # 📖 Implement from interfaces.md §5
│   ├── engine.py                 # Main orchestration loop
│   ├── registry.py               # Dynamic extension loader
│   ├── bus.py                    # Event bus (📖 see operations.md)
│   └── state.py                  # Agent state management
│
├── 📁 extensions/
│   ├── __init__.py
│   ├── 📁 providers/
│   │   ├── 📁 claude/
│   │   ├── 📁 openai/
│   │   └── 📁 local/
│   ├── 📁 tools/
│   │   ├── 📁 web_search/        # 📖 See operations.md for fallback
│   │   ├── 📁 doc_parser/
│   │   └── 📁 vector_store/      # 📖 See operations.md for config
│   └── 📁 skills/
│       └── 📁 research/
│
├── 📁 agents/
│   ├── 📁 blueprints/
│   │   └── research_agent.yaml   # 📖 See §5.1 below for schema
│   └── 📁 runtime/               # 📖 See operations.md §10 for purpose
│
├── 📁 prompts/
│   └── system_prompts.yaml       # Reusable system prompts by agent type
│
├── 📁 tests/
├── main.py
├── requirements.txt
├── pyproject.toml
└── README.md
```

---

## 6. Implementation Phases

### Phase 1: Core Infrastructure ⏳ NEXT

| Step | File | Reference |
|------|------|-----------|
| 1.1 | `core/types.py` | 📖 [types.md](../specs/types.md) |
| 1.2 | `core/interfaces/extension.py` | 📖 [interfaces.md](../specs/interfaces.md) §1 |
| 1.3 | `core/interfaces/provider.py` | 📖 [interfaces.md](../specs/interfaces.md) §2 |
| 1.4 | `core/interfaces/tool.py` | 📖 [interfaces.md](../specs/interfaces.md) §3 |
| 1.5 | `core/interfaces/memory.py` | 📖 [interfaces.md](../specs/interfaces.md) §4 |
| 1.6 | `core/interfaces/skill.py` | 📖 [interfaces.md](../specs/interfaces.md) §5 |
| 1.7 | `core/state.py` | Basic state management |
| 1.8 | `core/bus.py` | 📖 [operations.md](../specs/operations.md) §5 |
| 1.9 | `core/registry.py` | 📖 [interfaces.md](../specs/interfaces.md) §6 |

**Verification:** `pytest tests/test_interfaces.py` passes

---

### Phase 2: Provider Adapters

| Step | File | Description |
|------|------|-------------|
| 2.1 | `extensions/providers/claude/provider.py` | Claude adapter |
| 2.2 | `extensions/providers/openai/provider.py` | OpenAI adapter |
| 2.3 | `extensions/providers/local/provider.py` | Ollama adapter |
| 2.4 | `config/providers.yaml` | Provider configs |

**Verification:** Each provider can complete a simple chat

---

### Phase 3: Core Tools

| Step | File | Reference |
|------|------|-----------|
| 3.1 | `extensions/tools/web_search/tool.py` | 📖 [operations.md](../specs/operations.md) §2 for fallback |
| 3.2 | `extensions/tools/doc_parser/tool.py` | PDF/Word/MD parser |
| 3.3 | `extensions/tools/vector_store/tool.py` | 📖 [operations.md](../specs/operations.md) §4 for config |

**Verification:** Each tool executes standalone

---

### Phase 4: Core Engine

| Step | File | Description |
|------|------|-------------|
| 4.1 | `core/engine.py` | Main loop (Level 1) |
| 4.2 | `core/engine.py` | Add routing (Level 2) |
| 4.3 | `core/engine.py` | Add workers (Level 3) - 📖 [operations.md](../specs/operations.md) §1 |
| 4.4 | `core/engine.py` | Add production (Level 4) - 📖 [operations.md](../specs/operations.md) §3,6,7,8,9 |
| 4.5 | `config/pricing.yaml` | Token pricing per provider/model - 📖 [operations.md](../specs/operations.md) §7 |

**Verification:** End-to-end test with mock provider

---

### Phase 5: Research Agent

| Step | File | Description |
|------|------|-------------|
| 5.1 | `agents/blueprints/research_agent.yaml` | 📖 See §5.1 Blueprint Schema below |
| 5.2 | `prompts/system_prompts.yaml` | System prompts for agent types |
| 5.3 | `config/agent.yaml` | Main config |
| 5.4 | `config/extensions.yaml` | Extension list |
| 5.5 | `main.py` | Entry point |

**Verification:** Full research query succeeds

#### 5.5 main.py Entry Point Specification (fixes #18)

> **Purpose:** `main.py` is the CLI entry point. It parses arguments, loads config,
> initializes the Engine, and runs the agent.
>
> **NOTE (fixes #12):** All three commands (`research`, `chat`, `list-blueprints`)
> and the `--test` flag are fully handled below.

```python
# main.py
import argparse
import asyncio
import yaml
import sys
from pathlib import Path
from core.engine import Engine
from core.registry import Registry
from core.types import AgentInput, AgentInputConfig

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise Agent Template")
    # Audit #9: command is optional (nargs="?") so --test works without it
    parser.add_argument("command", nargs="?", default=None,
                        choices=["research", "chat", "list-blueprints"],
                        help="Command to run")
    parser.add_argument("message", nargs="?", default=None,
                        help="User message (required for research/chat)")
    parser.add_argument("--blueprint", default="research_agent",
                        help="Blueprint name (default: research_agent)")
    parser.add_argument("--provider", default=None,
                        help="Override LLM provider")
    parser.add_argument("--model", default=None,
                        help="Override model")
    parser.add_argument("--level", type=int, default=None,
                        help="Override scaling level (1-4)")
    parser.add_argument("--output", choices=["markdown", "json", "html"],
                        default=None, help="Output format")
    parser.add_argument("--debug", action="store_true",
                        help="Enable debug output")
    parser.add_argument("--test", action="store_true",
                        help="Run integration self-test")
    parser.add_argument("--session", default=None,
                        help="Session ID for multi-turn chat (audit #7)")
    return parser.parse_args()

async def main():
    args = parse_args()
    
    # Handle --test before anything else (fixes #12)
    if args.test:
        from tests.integration import run_self_test
        success = await run_self_test()
        sys.exit(0 if success else 1)
    
    # Load configs
    project_root = Path(__file__).parent
    agent_config = yaml.safe_load((project_root / "config/agent.yaml").read_text())
    extensions_config = yaml.safe_load((project_root / "config/extensions.yaml").read_text())
    
    # Handle list-blueprints (no engine needed) (fixes #12)
    if args.command == "list-blueprints":
        blueprints_dir = project_root / "agents" / "blueprints"
        for bp in sorted(blueprints_dir.glob("*.yaml")):
            data = yaml.safe_load(bp.read_text())
            print(f"  {data.get('name', bp.stem):20s} - {data.get('description', 'No description')}")
        return
    
    # Audit #9: command is required for non-test usage
    if not args.command:
        print("Error: command is required. Use: research, chat, or list-blueprints", file=sys.stderr)
        sys.exit(1)
    
    # Commands that require a message (research, chat)
    if not args.message:
        print(f"Error: '{args.command}' requires a message argument.", file=sys.stderr)
        sys.exit(1)
    
    # Apply CLI overrides (highest precedence, see operations.md §15)
    if args.level:
        agent_config["scaling_level"] = args.level
    if args.provider:
        agent_config["default_provider"] = args.provider
    if args.model:  # Fixes #13: --model is now applied
        agent_config["model"] = args.model
    if args.debug:
        agent_config["debug"] = True
    if args.blueprint:
        agent_config["blueprint"] = args.blueprint
    
    # Initialize registry + engine
    registry = Registry()
    await registry.discover(extensions_config, project_root)
    engine = Engine(
        config=agent_config,
        registry=registry,
        project_root=project_root,  # Fixes #14: Engine uses this for StateManager/AgentFactory
    )
    await engine.start()  # Audit #3/#19: async init (memory, pricing, blueprint validation)
    
    # Build input (audit #6: provider is NOT passed here — it's already
    # applied to agent_config above via CLI override, so AgentInput doesn't need it)
    agent_input = AgentInput(
        message=args.message,
        config=AgentInputConfig(
            output_format=args.output or "markdown",
        )
    )
    
    # Determine session_id for chat continuity (audit #7/#8)
    session_id = args.session  # None for research (new session each time)
    if args.command == "chat" and session_id is None:
        # Chat defaults to a fixed session for conversational continuity
        session_id = "chat-default"
    
    # Run (fixes #1: use run_full which creates Context internally)
    try:
        output = await engine.run_full(agent_input, session_id=session_id)
        print(output["response"])
    finally:
        await engine.shutdown()

if __name__ == "__main__":
    asyncio.run(main())
```

> **Usage examples:**
> ```bash
> # Basic research query
> python main.py research "What are the latest AI agent frameworks?"
>
> # Chat mode (same as research but with conversational system prompt)
> python main.py chat "Explain quantum computing"
>
> # List available blueprints
> python main.py list-blueprints
>
> # Use a different provider and model (fixes #13)
> python main.py research "Compare React vs Vue" --provider openai --model gpt-4o
>
> # Run at scaling level 3 (parallel workers)
> python main.py research "Full market analysis" --level 3
>
> # Integration self-test
> python main.py --test
> ```

#### 5.1 Blueprint YAML Schema

> **Fixes ambiguity #12.** This is the canonical schema for any `agents/blueprints/*.yaml` file.

```yaml
# agents/blueprints/research_agent.yaml

# === Identity ===
name: "research-agent"           # Required. Agent display name
version: "1.0.0"                 # Required. Semantic version
description: "AI research assistant that searches, parses, and synthesizes information"

# === LLM Configuration ===
provider: "claude"               # Required. Which provider to use
model: "claude-sonnet-4-20250514"        # Required. Model name
temperature: 0.7                 # Optional. Default: 0.7
max_tokens: 4096                 # Optional. Default: 4096

# === System Prompt ===
# Two modes (fixes #20):
#   1. INLINE: Provide the prompt text directly (multi-line string)
#   2. REFERENCE: Set to "ref:<name>" to load from prompts/system_prompts.yaml
#
# Resolution logic (in Engine):
#   if system_prompt.startswith("ref:"):
#       key = system_prompt[4:]  # e.g., "research"
#       system_prompt = load_yaml("prompts/system_prompts.yaml")[key]["prompt"]
#
# Example inline:
system_prompt: |
  You are a research assistant. Your job is to:
  1. Search the web for relevant information
  2. Parse and analyze documents
  3. Store findings in memory for later retrieval
  4. Synthesize findings into clear, well-sourced reports
  
  Always cite your sources. Prefer recent information.

# Example reference (alternative to inline above):
# system_prompt: "ref:research"    # Loads from prompts/system_prompts.yaml

# === Tools (must match registered tool names) ===
tools:
  - web_search
  - doc_parser
  - vector_store

# === Skills (optional, must match registered skill names) ===
skills:
  - research

# === Scaling ===
scaling_level: 1                 # 1-4, see Architecture §3.2

# === Level 2 Router Config (only if scaling_level >= 2) ===
# router:                        # See operations.md §1 for full schema
#   categories: [...]

# === Output Defaults ===
defaults:
  output_format: "markdown"      # markdown | json | html
  max_sources: 10                # Max sources per research task
  depth: "standard"              # quick | standard | detailed

# === Guardrails ===
max_iterations: 20               # Max tool calls per request
max_cost_per_request_usd: 2.0    # Cost cap per request
timeout_seconds: 300             # Request timeout
```

> **📖 Config precedence:** When the same field (e.g., `model`, `provider`) appears in
> multiple config files, resolution follows: Runtime args > Blueprint YAML > agent.yaml > providers.yaml.
> See [operations.md](../specs/operations.md) §15 for full precedence rules.

#### 5.2 system_prompts.yaml Schema

> **Fixes ambiguity #11.** Reusable prompts referenced by blueprints.

```yaml
# prompts/system_prompts.yaml

# Each key is a prompt name that blueprints can reference
research:
  description: "System prompt for research agents"
  prompt: |
    You are a research assistant. Your job is to search, analyze, and synthesize.
    Always cite sources. Prefer recent information.

analysis:
  description: "System prompt for document analysis agents"
  prompt: |
    You are a document analysis expert. Compare, contrast, and extract insights.

general:
  description: "General-purpose assistant prompt"
  prompt: |
    You are a helpful assistant.
```

---

### Phase 6: Documentation

| Step | File | Description |
|------|------|-------------|
| 6.1 | `README.md` | Getting started |
| 6.2 | `docs/customization.md` | How to customize |
| 6.3 | `docs/adding_tools.md` | How to add new tools |
| 6.4 | `docs/adding_providers.md` | How to add providers |

---

## 7. Current Progress

| Phase | Status |
|-------|--------|
| Phase 1: Core Infrastructure | ⏳ Not Started |
| Phase 2: Provider Adapters | ⏳ Not Started |
| Phase 3: Core Tools | ⏳ Not Started |
| Phase 4: Core Engine | ⏳ Not Started |
| Phase 5: Research Agent | ⏳ Not Started |
| Phase 6: Documentation | ⏳ Not Started |

### Completed Items

- [x] Research Anthropic architecture
- [x] Brainstorm and validate requirements
- [x] Create master plan
- [x] Create detailed spec files (types, interfaces, operations)

### Next Actions

1. **NEXT:** Start Phase 1: Core Infrastructure
   - First file: `core/types.py` (📖 read [types.md](../specs/types.md))
   - Then: `core/interfaces/provider.py` (📖 read [interfaces.md](../specs/interfaces.md))

---

## 8. Verification

### 8.1 Unit Tests

```bash
pytest tests/test_interfaces.py -v    # Phase 1
pytest tests/test_providers.py -v     # Phase 2
pytest tests/test_tools.py -v         # Phase 3
pytest tests/test_engine.py -v        # Phase 4
```

### 8.2 Integration Tests

```bash
python main.py --test
python main.py research "test query" --level 1  # MVP
python main.py research "test query" --level 3  # Multi-agent
```

### 8.3 Manual Verification Checklist

**MVP (Level 1):**
- [ ] Solo dev can install in < 5 minutes
- [ ] Change provider via YAML only (no code)
- [ ] Research Agent completes web search
- [ ] Output matches expected schema

**Scale Test (Level 3):**
- [ ] `scaling_level: 3` works without code changes
- [ ] Multiple workers execute in parallel
- [ ] Results synthesize correctly

---

## 9. Dependencies

```
# Core
anthropic>=0.18.0
openai>=1.12.0
ollama>=0.1.0

# Tools
tavily-python>=0.3.0
chromadb>=0.4.0
pypdf>=3.0.0
python-docx>=0.8.0
markdown>=3.5.0
sentence-transformers>=2.2.0    # Local embedding fallback

# Infrastructure
pydantic>=2.0.0
pyyaml>=6.0.0
python-dotenv>=1.0.0
rich>=13.0.0
jsonschema>=4.20.0              # ITool.validate_params()
aiohttp>=3.9.0                  # Async HTTP

# Testing
pytest>=8.0.0
pytest-asyncio>=0.23.0
pytest-mock>=3.12.0
```

---

## 10. Configuration Examples

### agent.yaml

```yaml
name: "research-agent"
version: "1.0.0"
scaling_level: 1
default_provider: "claude"
model: "claude-sonnet-4-20250514"
defaults:
  output_format: "markdown"
  max_sources: 10
debug: false
```

### providers.yaml

> **Fixes ambiguity #8.** This shows the **minimal required** config.
> Rate limiting, concurrency, and global budgets are **optional Level 4 fields**.
> See [operations.md](../specs/operations.md) §6 for the full extended schema.
>
> **Model precedence (fixes #21):** If `model` is specified in both `providers.yaml` and
> `agent.yaml` or a blueprint, the blueprint wins. See [operations.md](../specs/operations.md) §15.

```yaml
# Minimal config (Levels 1-3) — only api_key and model required
claude:
  api_key: "${ANTHROPIC_API_KEY}"
  model: "claude-sonnet-4-20250514"

openai:
  api_key: "${OPENAI_API_KEY}"
  model: "gpt-4o"

local:
  base_url: "http://localhost:11434"
  model: "llama3"

# === Optional Level 4 fields (see operations.md §6 for full spec) ===
# claude:
#   api_key: "${ANTHROPIC_API_KEY}"
#   model: "claude-sonnet-4-20250514"
#   rate_limits:                     # Optional, Level 4 only
#     tokens_per_minute: 100000
#     requests_per_minute: 1000
#     concurrent_requests: 10
#
# global_rate_limits:                # Optional, Level 4 only
#   monthly_budget_usd: 100
```

---

## Appendix: Change Log

| Date | Version | Changes |
|------|---------|---------|
| 2026-02-11 | 2.5 | Resolved 23 implementation-blocking ambiguities: _all_tool_calls population contract (audit #1), _import_extension() definition (audit #2), IMemory.initialize() never called / async Engine.start() (audit #3/#19), memory.cleanup() in shutdown (audit #4), skill tool tracking limitation documented (audit #5), dead AgentInput.config.provider removed (audit #6), session reuse for chat (audit #7/#8), --test argparse fix (audit #9), doc_parser False note rewrite (audit #10), WebSearch fatal error handling (audit #11), _validate_blueprint() wired (audit #12), WebSearchTool merge note (audit #13), _chunk_text defined (audit #14), _get_parser defined (audit #15), pricing.yaml loading (audit #16), resolve_model wired (audit #17), JSON brace string awareness (audit #18), concrete SearchProviders (audit #20), VectorStoreTool.parameters (audit #21), config.yaml path resolution (audit #22), AgentFactory import fix (audit #23) |
| 2026-02-11 | 2.4 | Resolved 30 audit ambiguities: run() vs run_full() entry points (#1), _all_tool_calls accumulation (#2), CostTracker constructor (#3), CostTracker.entries init (#4), CostEntry UTC (#5), Event defaults (#6), _load_from_manifest async (#7), regex non-greedy (#8), AgentInstanceStatus enum (#9), IMemory lifecycle (#10), vector_store/IMemory relationship (#11), main.py chat/list-blueprints (#12), main.py --model usage (#13), Context creation (#14), ProductionStrategy bus wiring (#15), CheckpointManager Event (#16), ResultStatus import (#17), web_search methods (#18), blueprint validation (#19), skill trigger evaluation (#20), async health_check (#21), shallow merge warning (#22), MemoryEntry timezone import (#23), Response.to_dict() (#24), doc_parser False (#25), Engine+StateManager wiring (#26/#27), pricing.yaml Phase 4 (#28), _parse_json_safe docs (#29), section cross-refs (#30) |
| 2026-02-11 | 2.3 | Resolved 20 new ambiguities: MemoryEntry UTC (#1), IProvider.execute Result.data exception (#2), async cleanup (#3), Event UTC (#4), nested JSON regex (#5), AgentOutput→Response mapping (#6), AgentInput type (#7), state.py spec (#8), IMemory config/instantiation (#9), extensions.yaml merge semantics (#10), Registry manifest discovery (#11), doc_parser JSON default (#12), CostTracker model fallback (#13), web_search parameter schema (#14), Strategy constructor injection (#15), SubTaskStatus enum (#16), CheckpointManager constructor (#17), main.py entry point spec (#18), ISkill super() guard (#19), blueprint system_prompt resolution (#20) |
| 2026-02-11 | 2.2 | Resolved 22 ambiguities: IProvider.execute override (#1), web_search sig (#2), ISkill import (#3), skill.py in tree (#4), save_state docs (#5), UTC datetime (#6), EventBus class (#7), pricing schema (#8), config precedence (#9), router default_category (#10), regex non-greedy (#11), stream text-only (#12), filter rename (#13), engine strategy (#14), SubTask.index (#15), async init (#16), checkpoint transport (#17), extensions.yaml (#18), Result.data constraint (#19), doc_parser spec (#20), model precedence (#21), registry ordering (#22) |
| 2026-02-10 | 2.1 | Resolved 12 ambiguities: SubTask, AgentInstance, parse_subtasks, ITool/IProvider extends IExtension, Level 2 Router, blueprint schema, system_prompts.yaml, providers.yaml schema clarification |
| 2026-02-08 | 2.0 | Modularized: extracted code to types.md, interfaces.md, operations.md |
| 2026-02-08 | 1.1 | Resolved 17 ambiguities |
| 2026-02-08 | 1.0 | Initial plan created |

---

*This document is the single source of truth for the Enterprise Agent Template System project.*
