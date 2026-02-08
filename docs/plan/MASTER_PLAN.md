# Enterprise Agent Template System - Master Plan

> **Version:** 2.0  
> **Created:** 2026-02-08  
> **Last Updated:** 2026-02-08 23:14  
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
│   └── extensions.yaml           # Which extensions to load
│
├── 📁 core/
│   ├── __init__.py
│   ├── types.py                  # 📖 Implement from types.md
│   ├── 📁 interfaces/
│   │   ├── __init__.py
│   │   ├── provider.py           # 📖 Implement from interfaces.md
│   │   ├── tool.py               # 📖 Implement from interfaces.md
│   │   ├── memory.py             # 📖 Implement from interfaces.md
│   │   └── extension.py          # 📖 Implement from interfaces.md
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
│   │   └── research_agent.yaml
│   └── 📁 runtime/               # 📖 See operations.md for purpose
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
| 1.2 | `core/interfaces/provider.py` | 📖 [interfaces.md](../specs/interfaces.md) §1 |
| 1.3 | `core/interfaces/tool.py` | 📖 [interfaces.md](../specs/interfaces.md) §2 |
| 1.4 | `core/interfaces/memory.py` | 📖 [interfaces.md](../specs/interfaces.md) §3 |
| 1.5 | `core/interfaces/extension.py` | 📖 [interfaces.md](../specs/interfaces.md) §4 |
| 1.6 | `core/state.py` | Basic state management |
| 1.7 | `core/bus.py` | 📖 [operations.md](../specs/operations.md) §5 |
| 1.8 | `core/registry.py` | Extension loader |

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

**Verification:** End-to-end test with mock provider

---

### Phase 5: Research Agent

| Step | File | Description |
|------|------|-------------|
| 5.1 | `agents/blueprints/research_agent.yaml` | Agent config |
| 5.2 | `config/agent.yaml` | Main config |
| 5.3 | `config/extensions.yaml` | Extension list |
| 5.4 | `main.py` | Entry point |

**Verification:** Full research query succeeds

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
sentence-transformers>=2.2.0    # Local embeddings fallback

# Infrastructure
pydantic>=2.0.0
pyyaml>=6.0.0
python-dotenv>=1.0.0
rich>=13.0.0
jsonschema>=4.20.0              # Tool parameter validation

# Testing
pytest>=8.0.0
pytest-asyncio>=0.23.0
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

```yaml
claude:
  api_key: "${ANTHROPIC_API_KEY}"
  model: "claude-sonnet-4-20250514"

openai:
  api_key: "${OPENAI_API_KEY}"
  model: "gpt-4o"
```

---

## Appendix: Change Log

| Date | Version | Changes |
|------|---------|---------|
| 2026-02-08 | 2.0 | Modularized: extracted code to types.md, interfaces.md, operations.md |
| 2026-02-08 | 1.1 | Resolved 17 ambiguities |
| 2026-02-08 | 1.0 | Initial plan created |

---

*This document is the single source of truth for the Enterprise Agent Template System project.*
