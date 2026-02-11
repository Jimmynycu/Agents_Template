# Anthropic Multi-Agent Architecture — Deep Research Report

> **Date:** 2026-02-11  
> **Purpose:** Comprehensive analysis of how Anthropic builds multi-agent systems, extracted from official documentation and engineering blog posts. This report serves as the foundation for building our Enterprise Agent Template System.  
> **Sources:** Anthropic Engineering Blog, Claude Documentation, Claude Agent SDK, Claude Cowork/Agent Teams announcements

---

## Table of Contents

1. [Core Philosophy](#1-core-philosophy)
2. [The Taxonomy: Workflows vs Agents](#2-the-taxonomy-workflows-vs-agents)
3. [The Building Block: Augmented LLM](#3-the-building-block-augmented-llm)
4. [Five Composable Workflow Patterns](#4-five-composable-workflow-patterns)
5. [Autonomous Agents](#5-autonomous-agents)
6. [Multi-Agent Architecture (Production)](#6-multi-agent-architecture-production)
7. [Prompt Engineering for Agents](#7-prompt-engineering-for-agents)
8. [Tool Design (ACI)](#8-tool-design-aci)
9. [Agent Evaluation](#9-agent-evaluation)
10. [Production Reliability](#10-production-reliability)
11. [Claude Agent SDK & MCP](#11-claude-agent-sdk--mcp)
12. [Claude Cowork & Agent Teams](#12-claude-cowork--agent-teams)
13. [Key Takeaways for Our Template](#13-key-takeaways-for-our-template)

---

## 1. Core Philosophy

Anthropic's agent design philosophy can be summarized in **three sentences**:

> *"Success in the LLM space isn't about building the most sophisticated system. It's about building the right system for your needs. Start with simple prompts, optimize them with comprehensive evaluation, and add multi-step agentic systems only when simpler solutions fall short."*

### Three Core Principles

| # | Principle | What It Means |
|---|-----------|---------------|
| 1 | **Maintain simplicity** | Start with direct LLM API calls. Add complexity only when it demonstrably improves outcomes |
| 2 | **Prioritize transparency** | Explicitly show the agent's planning steps. Users and developers must see what the agent is doing |
| 3 | **Craft the ACI** | Agent-Computer Interface (tools) deserve as much design attention as Human-Computer Interfaces |

> [!IMPORTANT]
> Anthropic explicitly warns against "framework-first" development. They recommend starting with raw LLM API calls and only introducing frameworks when you understand what's happening underneath. "Incorrect assumptions about what's under the hood are a common source of customer error."

---

## 2. The Taxonomy: Workflows vs Agents

Anthropic draws a **critical architectural distinction**:

| Concept | Definition | Control Flow | Best For |
|---------|-----------|--------------|----------|
| **Workflows** | LLMs + tools orchestrated through **predefined code paths** | Deterministic, developer-controlled | Well-defined tasks with known steps |
| **Agents** | LLMs **dynamically direct** their own processes and tool usage | Non-deterministic, model-controlled | Open-ended problems with unpredictable paths |

### Decision Framework

```
Is the task well-defined with known steps?
├── YES → Can a single LLM call handle it?
│   ├── YES → Use a simple prompt (no agent needed)
│   └── NO → Use a Workflow pattern
└── NO → Does it require flexibility and model-driven decisions?
    ├── YES → Use an Agent
    └── MAYBE → Start with a Workflow, upgrade to Agent if needed
```

> [!TIP]
> For most applications, **optimizing single LLM calls with retrieval and in-context examples is usually enough**. Agents trade latency and cost for better task performance.

---

## 3. The Building Block: Augmented LLM

Every agentic system starts with the same foundational building block — an LLM enhanced with:

```mermaid
graph LR
    A["Augmented LLM"] --> B["🔍 Retrieval"]
    A --> C["🔧 Tools"]
    A --> D["💾 Memory"]
    
    B --> E["Search queries<br/>RAG / Vector DB"]
    C --> F["APIs, file ops,<br/>compute, browser"]
    D --> G["Short-term context<br/>Long-term storage"]
```

### Key Design Points

- The LLM **actively uses** these capabilities — generating search queries, selecting tools, deciding what to remember
- Implementation should provide an **easy, well-documented interface**
- The **Model Context Protocol (MCP)** is the recommended integration standard — it allows developers to connect with third-party tools via a standardized client

---

## 4. Five Composable Workflow Patterns

Anthropic identifies **five reusable patterns** that can be mixed, matched, and composed:

### Pattern 1: Prompt Chaining

```mermaid
graph LR
    A["Input"] --> B["LLM Call 1"]
    B --> C{"Gate/Check"}
    C -->|Pass| D["LLM Call 2"]
    D --> E["LLM Call 3"]
    E --> F["Output"]
    C -->|Fail| G["Error / Retry"]
```

| Aspect | Detail |
|--------|--------|
| **What** | Sequential steps where each LLM call processes the previous output |
| **When** | Task can be cleanly decomposed into **fixed subtasks** |
| **Tradeoff** | Higher accuracy at the cost of higher latency |
| **Key Feature** | Programmatic "gates" between steps to verify progress |
| **Examples** | Generate copy → translate; Write outline → validate → write document |

### Pattern 2: Routing

```mermaid
graph TD
    A["Input"] --> B["Classifier<br/>(LLM or Rule)"]
    B -->|Type A| C["Specialized<br/>Handler A"]
    B -->|Type B| D["Specialized<br/>Handler B"]
    B -->|Type C| E["Specialized<br/>Handler C"]
```

| Aspect | Detail |
|--------|--------|
| **What** | Classify input and direct to specialized processing paths |
| **When** | Distinct categories requiring different handling; resource optimization needed |
| **Key Benefit** | Separation of concerns — optimizing for one input type doesn't hurt others |
| **Examples** | Customer service (general vs refund vs tech support); Route easy questions to cheap model, hard questions to expensive model |

### Pattern 3: Parallelization

```mermaid
graph TD
    A["Input"] --> B["Sectioning / Voting"]
    B --> C["LLM Call A"]
    B --> D["LLM Call B"]
    B --> E["LLM Call C"]
    C --> F["Aggregator"]
    D --> F
    E --> F
    F --> G["Output"]
```

| Aspect | Detail |
|--------|--------|
| **What** | Multiple LLMs work simultaneously, outputs aggregated |
| **Variation 1: Sectioning** | Task divided into independent subtasks run in parallel |
| **Variation 2: Voting** | Same task run multiple times for diverse outputs / higher confidence |
| **When** | Subtasks are truly independent; multiple perspectives improve quality |
| **Examples** | Guardrails (one LLM responds, another screens); Code vulnerability review; Content moderation with vote thresholds |

### Pattern 4: Orchestrator-Workers

```mermaid
graph TD
    A["Complex Task"] --> B["🎯 Orchestrator LLM"]
    B -->|"Dynamically<br/>creates subtasks"| C["Worker 1"]
    B --> D["Worker 2"]
    B --> E["Worker N"]
    C --> F["Synthesizer"]
    D --> F
    E --> F
    F --> G["Final Output"]
```

| Aspect | Detail |
|--------|--------|
| **What** | Central LLM dynamically breaks down tasks, delegates to workers, synthesizes results |
| **Key Difference from Parallelization** | Subtasks are **not predefined** — the orchestrator determines them based on input |
| **When** | Complex tasks where subtasks **can't be predicted in advance** |
| **Examples** | Coding products (multi-file changes); Research (multi-source information gathering) |

> [!NOTE]
> This is Anthropic's **primary production pattern** for their multi-agent research system.

### Pattern 5: Evaluator-Optimizer

```mermaid
graph LR
    A["Input"] --> B["Generator LLM"]
    B --> C["Output"]
    C --> D["Evaluator LLM"]
    D -->|"Feedback"| B
    D -->|"Satisfied"| E["Final Output"]
```

| Aspect | Detail |
|--------|--------|
| **What** | One LLM generates, another evaluates and provides feedback in a loop |
| **When** | Clear evaluation criteria exist; iterative refinement demonstrably improves quality |
| **Key Insight** | Works when (1) human feedback could improve the output, and (2) an LLM can provide similar feedback |
| **Examples** | Literary translation; Complex search; Code/SQL self-correction |

---

## 5. Autonomous Agents

When LLMs are mature enough in understanding, reasoning, tool use, and error recovery, they can operate as **autonomous agents**:

### Agent Loop Architecture

```mermaid
graph TD
    A["User Command or<br/>Interactive Discussion"] --> B["Agent Plans"]
    B --> C["Agent Executes<br/>(Uses Tools)"]
    C --> D["Gets Ground Truth<br/>(Tool Results, Code Output)"]
    D --> E{"Assess Progress"}
    E -->|"More work needed"| C
    E -->|"Blocked / Checkpoint"| F["Human Feedback"]
    F --> C
    E -->|"Complete / Max iterations"| G["Task Complete"]
```

### Key Design Properties

| Property | Description |
|----------|-------------|
| **Ground Truth** | Agent must verify progress at each step via tool results, not assumptions |
| **Human Checkpoints** | Pause for human feedback at defined points or when blocked |
| **Stopping Conditions** | Max iterations, completion criteria, or timeout to maintain control |
| **Sandboxed Testing** | Extensive testing in sandboxed environments before production |
| **Cost Awareness** | Higher costs + potential for compounding errors = needs guardrails |

---

## 6. Multi-Agent Architecture (Production)

### The Research System Architecture

Anthropic's **production multi-agent system** (Claude Research) uses the **Orchestrator-Worker pattern**:

```mermaid
graph TD
    U["User Query"] --> L["🎯 Lead Agent<br/>(Claude Opus 4)"]
    L -->|"Analyzes query,<br/>develops strategy"| S1["🔍 Subagent 1<br/>(Claude Sonnet 4)"]
    L --> S2["🔍 Subagent 2<br/>(Claude Sonnet 4)"]  
    L --> S3["🔍 Subagent 3<br/>(Claude Sonnet 4)"]
    L --> S4["🔍 Subagent N<br/>(Claude Sonnet 4)"]
    
    S1 -->|"Compressed<br/>findings"| L
    S2 --> L
    S3 --> L
    S4 --> L
    
    L --> R["📝 Final Answer"]
```

### Why Multi-Agent?

| Benefit | Explanation |
|---------|-------------|
| **Parallel Reasoning** | Each subagent explores different aspects simultaneously in separate context windows |
| **Compression** | Subagents distill vast information, returning only the most important tokens to the lead agent |
| **Separation of Concerns** | Distinct tools, prompts, and exploration trajectories per subagent |
| **Scalable Performance** | Multi-agent + Opus 4 subagents outperformed single-agent Opus 4 by **90.2%** on research evals |
| **Context Overflow** | Handles tasks that exceed single context window limits |

### Performance Data

| Factor | Impact on Performance |
|--------|----------------------|
| **Token Usage** | Explains **80%** of performance variance |
| **Number of Tool Calls** | Significant secondary factor |
| **Model Choice** | Important — upgrading model > doubling token budget |

### Token Cost Reality

| Mode | Token Usage (relative to chat) |
|------|-------------------------------|
| Standard Chat | 1× |
| Single Agent | ~4× |
| **Multi-Agent** | **~15×** |

> [!WARNING]
> Multi-agent systems are only economically viable for **high-value tasks** where increased performance justifies the cost. Not every task needs multi-agent.

### When Multi-Agent Works Best

- ✅ Heavy parallelization (multiple independent directions)
- ✅ Information exceeding single context windows
- ✅ Interfacing with numerous complex tools
- ✅ Breadth-first queries with independent branches
- ❌ Tasks requiring all agents to share the same context
- ❌ Many sequential dependencies between agents
- ❌ Most coding tasks (fewer truly parallelizable subtasks)

---

## 7. Prompt Engineering for Agents

Anthropic identified **8 critical principles** for prompting multi-agent systems:

### The 8 Principles

| # | Principle | Key Lesson |
|---|-----------|------------|
| 1 | **Think like your agents** | Build simulations, watch agents step-by-step, develop accurate mental models of behavior |
| 2 | **Teach the orchestrator to delegate** | Each subagent needs: objective, output format, tool guidance, source guidance, task boundaries |
| 3 | **Scale effort to complexity** | Embed scaling rules: simple = 1 agent/3-10 tools; moderate = 2-4 agents/10-15 tools each; complex = 10+ agents |
| 4 | **Tool design is critical** | Explicit heuristics: examine all tools first, match to intent, prefer specialized over generic |
| 5 | **Let agents improve themselves** | Claude 4 models are excellent prompt engineers — they can diagnose failures and rewrite tool descriptions (40% faster task completion) |
| 6 | **Start wide, then narrow** | Broad queries first → evaluate results → progressively narrow focus |
| 7 | **Guide the thinking process** | Extended thinking = controllable scratchpad; Interleaved thinking after tool results for quality assessment |
| 8 | **Parallel tool calling** | Lead agent spawns 3-5 subagents in parallel; subagents use 3+ tools in parallel → **90% faster research** |

### Early Failure Modes They Fixed

| Problem | Solution |
|---------|----------|
| Spawning 50 subagents for simple queries | Scaling rules embedded in prompts |
| Endless web scouring for nonexistent sources | Stopping conditions and effort budgets |
| Agents distracting each other with excessive updates | Clear task boundaries and separation |
| Vague instructions causing duplicated work | Detailed task descriptions per subagent |
| Overly long, specific search queries | "Start wide, then narrow" strategy |

---

## 8. Tool Design (ACI)

Anthropic treats **Agent-Computer Interface (ACI)** design with the same rigor as Human-Computer Interface (HCI) design:

### Tool Design Principles

| Principle | Implementation |
|-----------|----------------|
| **Empathize with the model** | If the tool description confuses *you*, it will confuse the model |
| **Great docstrings** | Include examples, edge cases, input format requirements, boundaries from other tools |
| **Descriptive naming** | Parameter names should be self-explanatory |
| **Test extensively** | Run many example inputs in a workbench, observe mistakes, iterate |
| **Poka-yoke (mistake-proof)** | Design arguments so that it's physically hard to make mistakes |
| **Format for the model** | Use formats close to what the model sees in training data; avoid unnecessary escaping |

### Critical Insight: Format Matters

> *"Some formats are much more difficult for an LLM to write than others."*

| ❌ Bad Format | ✅ Better Format | Why |
|--------------|-----------------|-----|
| Diffs (require knowing chunk header line counts) | Full file rewrites | No counting required |
| JSON-wrapped code (requires escaping) | Markdown code blocks | No escaping overhead |
| Relative file paths | Absolute file paths | No ambiguity about location |

> [!TIP]
> Anthropic spent **more time optimizing tools than prompts** for their SWE-bench agent. Tool engineering is often more impactful than prompt engineering.

---

## 9. Agent Evaluation

### Challenges

Traditional eval assumes: Input X → Path Y → Output Z.  
Multi-agent systems **don't work this way** — agents take different valid paths to the same goal.

### Anthropic's Evaluation Strategy

| Method | Details |
|--------|---------|
| **Start small, start immediately** | Begin with ~20 test queries representing real usage patterns; effect sizes are large early on |
| **LLM-as-Judge** | Single LLM call with scoring rubric (0.0-1.0 + pass/fail) across: factual accuracy, citation accuracy, completeness, source quality, tool efficiency |
| **Human evaluation** | Catches edge cases automation misses: hallucinated answers, system failures, subtle source selection biases |
| **Behavioral monitoring** | Monitor decision patterns and interaction structures (not individual conversation content) for privacy |

### Key Evaluation Insight

> *"Multi-agent systems have emergent behaviors — small changes to the lead agent can unpredictably change how subagents behave. The best prompts are not strict instructions, but frameworks for collaboration."*

---

## 10. Production Reliability

### Engineering Challenges in Production

| Challenge | Solution |
|-----------|----------|
| **Stateful errors compound** | Resume from checkpoints (not restart); let agents adapt to tool failures |
| **Non-deterministic debugging** | Full production tracing; monitor agent decision patterns |
| **Deployment disrupts running agents** | Rainbow deployments (gradual traffic shift, old + new versions coexist) |
| **Synchronous bottlenecks** | Currently synchronous (simpler) → moving to async (harder but faster) |

### Error Handling Architecture

```mermaid
graph TD
    A["Agent Running"] --> B{"Error Occurs?"}
    B -->|"No"| C["Continue"]
    B -->|"Yes"| D{"Error Type?"}
    D -->|"Tool Failure"| E["Notify Agent<br/>(Let it adapt)"]
    D -->|"System Failure"| F["Resume from<br/>Last Checkpoint"]
    D -->|"Max Retries"| G["Graceful Degradation"]
    E --> C
    F --> C
```

---

## 11. Claude Agent SDK & MCP

### Claude Agent SDK Architecture

| Component | Description |
|-----------|-------------|
| **Core Loop** | Gather context → Take action → Verify work → Repeat |
| **Execution Environment** | Sandboxed containers for security and isolation |
| **Persistence** | Long-running processes maintaining conversational state |
| **Subagents** | Modular task-specific subagents for delegation |
| **Background Tasks** | Long-running operations that don't block the main agent |
| **Plugins** | Extensible integration points for external tools |

### Model Context Protocol (MCP)

MCP is Anthropic's open standard (like "USB-C for AI") for connecting agents to external systems:

```mermaid
graph LR
    A["AI Agent"] <-->|"MCP"| B["MCP Server 1<br/>(Database)"]
    A <-->|"MCP"| C["MCP Server 2<br/>(APIs)"]
    A <-->|"MCP"| D["MCP Server 3<br/>(File System)"]
    A <-->|"MCP"| E["MCP Server N<br/>(Any Service)"]
```

| MCP Feature | Description |
|-------------|-------------|
| **Prompts** | Reusable prompt templates |
| **Tools** | Functions the agent can call |
| **Resources** | Files, images, JSON data, etc. |
| **Standardized** | One protocol → any service |

### Memory Model

| Type | Description |
|------|-------------|
| **Short-term** | Conversational context within a session |
| **Long-term** | Project Memory — retains architectural decisions, style preferences across sessions |
| **Storage** | Files in a designated `/memory` directory (developer controls backend: disk, DB, etc.) |
| **Context Management** | Context Compaction (beta) — summarizes older context as token limits approach |

---

## 12. Claude Cowork & Agent Teams

### Agent Teams (Claude Code)

Multiple Claude instances collaborate in parallel:

```mermaid
graph TD
    A["🎯 Team Lead<br/>(Session 1)"] -->|"Assigns tasks"| B["👷 Teammate 1"]
    A --> C["👷 Teammate 2"]
    A --> D["👷 Teammate 3"]
    B -->|"Returns results"| A
    C --> A
    D --> A
    A --> E["Synthesized Result"]
```

| Feature | Detail |
|---------|--------|
| **Pattern** | One session acts as team lead, others work independently |
| **Best For** | Parallel exploration: research, feature dev, debugging |
| **Coordination** | Shared Git repository, lock files for conflict resolution |
| **Demonstrated** | 16 parallel agents built a Rust-based C compiler from scratch |

### Cowork (Desktop Autonomy)

| Feature | Detail |
|---------|--------|
| **What** | Claude performs work autonomously on user's desktop |
| **How** | Interacts with files in a designated folder |
| **Tasks** | Organizing documents, extracting data, drafting reports |
| **Enterprise (Q3 2026)** | SSO, audit logs, SOC 2/GDPR/HIPAA compliance, team management |
| **Plugins** | Domain-specific plugins for finance, sales, marketing, legal |

---

## 13. Key Takeaways for Our Template

### What to Copy from Anthropic

| Concept | How to Apply to Our Template |
|---------|------------------------------|
| **Start simple, add complexity** | Template should offer a "bare minimum" mode (single agent + tools) that scales up |
| **Composable patterns** | Each of the 5 workflow patterns should be a pluggable module |
| **Augmented LLM as building block** | Every agent in our template gets retrieval + tools + memory out of the box |
| **MCP integration** | Use MCP as the standard tool interface — users bring their own MCP servers |
| **Orchestrator-Worker as default multi-agent** | Primary multi-agent template should be orchestrator-worker |
| **Prompt-driven behavior** | Agent personality/behavior controlled via prompts, not code changes |
| **Scaling rules in prompts** | Embed complexity-sensing logic so agents don't over-invest in simple tasks |
| **Tool design > prompt engineering** | Template should ship with well-designed tool interfaces, not just great prompts |
| **Eval from day one** | Include a basic eval harness in the template |
| **Checkpoint-based error recovery** | Build resume-from-checkpoint into the core agent loop |

### Architecture Recommendation for Our Template

```mermaid
graph TB
    subgraph "Layer 3: Multi-Agent (Optional)"
        O["Orchestrator"] --> W1["Worker 1"]
        O --> W2["Worker 2"]
        O --> WN["Worker N"]
    end
    
    subgraph "Layer 2: Workflows (Composable)"
        PC["Prompt Chain"]
        RT["Router"]
        PL["Parallelizer"]
        EO["Eval-Optimizer"]
    end
    
    subgraph "Layer 1: Foundation (Always Present)"
        AL["Augmented LLM"]
        AL --> R["Retrieval"]
        AL --> T["Tools (MCP)"]
        AL --> M["Memory"]
    end
    
    O -.->|"Uses"| PC
    O -.-> RT
    O -.-> PL
    O -.-> EO
    W1 -.->|"Is an"| AL
    W2 -.-> AL
    WN -.-> AL
```

### Customization Strategy

Based on Anthropic's approach, our template should offer **three levels of customization**:

| Level | Target User | What They Change |
|-------|-------------|-----------------|
| **Config-only** | Solo founders, non-technical | YAML/JSON config: model selection, tools to enable, agent personality prompt |
| **Pattern-level** | Startup engineers | Choose + compose workflow patterns, add custom tools, adjust scaling rules |
| **Architecture-level** | Enterprise teams | Custom orchestrators, specialized subagents, eval pipelines, deployment configs |

---

## References

1. **"Building Effective Agents"** — Anthropic Engineering Blog  
   https://www.anthropic.com/engineering/building-effective-agents

2. **"How We Built Our Multi-Agent Research System"** — Anthropic Engineering Blog  
   https://www.anthropic.com/engineering/built-multi-agent-research-system

3. **Claude Agent SDK Documentation** — Anthropic  
   https://platform.claude.com/docs/en/agent-sdk/overview

4. **Model Context Protocol** — Anthropic  
   https://modelcontextprotocol.io/

5. **Anthropic Cookbook: Agent Patterns** — Anthropic  
   https://platform.claude.com/cookbook/patterns-agents-basic-workflows

6. **Claude Opus 4.6 Release** — Anthropic, February 2026  
   https://www.anthropic.com

7. **Claude Cowork Announcement** — Anthropic, January 2026

---

*Report compiled for the Agents_Template project. This document should be treated as a living reference that guides architectural decisions for the Enterprise Agent Template System.*
