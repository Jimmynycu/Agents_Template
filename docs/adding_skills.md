# Adding Custom Skills

> Step-by-step guide to creating multi-step workflow skills.

---

## Overview

Skills are **multi-step workflows** that orchestrate multiple tools. They extend `ISkill` (which extends `IExtension`) and are triggered by keyword matching in user messages.

**Example:** The built-in `ResearchSkill` chains web_search → vector_store → doc_parser into a research report.

---

## When to Use Skills vs Tools

| Use a Tool | Use a Skill |
|------------|-------------|
| Single action | Multi-step workflow |
| Deterministic | May involve LLM calls |
| No tool dependencies | Orchestrates other tools |
| e.g., "search the web" | e.g., "research quantum computing" |

---

## Step 1: Create the Skill Directory

```
extensions/skills/your_skill/
├── __init__.py
└── skill.py
```

---

## Step 2: Implement the Skill Class

```python
# extensions/skills/your_skill/skill.py

import logging
from typing import List, Dict

from core.types import Context, Result, ResultStatus
from core.interfaces.skill import ISkill

logger = logging.getLogger(__name__)


class YourSkill(ISkill):
    """Multi-step workflow for [description]."""

    @property
    def name(self) -> str:
        return "your_skill"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def triggers(self) -> List[str]:
        """Keywords that activate this skill (case-insensitive substring match)."""
        return [
            "analyze",
            "generate report",
            "deep dive into",
        ]

    @property
    def required_tools(self) -> List[str]:
        """Tools this skill needs. The Engine injects them via set_tools()."""
        return ["web_search", "doc_parser"]

    async def initialize(self, config: dict) -> None:
        """Called once at startup."""
        await super().initialize(config)  # Stores config internally
        self._max_depth = config.get("max_depth", 3)

    async def execute(self, context: Context, params: dict) -> Result:
        """
        Main workflow logic.

        Access tools via self.get_tool("tool_name").
        Each tool is fully initialized and ready to use.
        """
        message = params.get("message", "")

        # Step 1: Use a tool
        try:
            search = self.get_tool("web_search")
            search_result = await search.execute(context, {
                "query": message,
                "num_results": 5,
            })
        except KeyError:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message="web_search tool not available",
            )

        # Step 2: Process results
        if search_result.status != ResultStatus.SUCCESS:
            return Result(
                status=ResultStatus.PARTIAL,
                data="Search returned no results",
            )

        # Step 3: Build output
        findings = search_result.data or []
        report = f"# Analysis: {message}\n\n"
        report += f"Found {len(findings)} sources.\n"

        for i, item in enumerate(findings, 1):
            title = item.get("title", f"Source {i}")
            report += f"\n## {i}. {title}\n"
            report += f"{item.get('snippet', 'No preview')}\n"

        return Result(status=ResultStatus.SUCCESS, data=report)

    async def cleanup(self) -> None:
        pass

    async def health_check(self) -> bool:
        """Verify all required tools are available."""
        try:
            for tool_name in self.required_tools:
                self.get_tool(tool_name)
            return True
        except KeyError:
            return False
```

---

## Step 3: Create the Package Init

```python
# extensions/skills/your_skill/__init__.py
from extensions.skills.your_skill.skill import YourSkill
```

---

## Step 4: Register in extensions.yaml

```yaml
# config/extensions.yaml
skills:
  - name: your_skill
    path: extensions/skills/your_skill
    enabled: true
    config:
      max_depth: 5
```

---

## Step 5: Add to a Blueprint

```yaml
# agents/blueprints/my_agent.yaml
tools:
  - web_search
  - doc_parser

skills:
  - your_skill    # Triggers on matching keywords
```

---

## How Skill Triggering Works

1. User sends message: `"Deep dive into machine learning"`
2. Engine calls `_match_skill(message)` before running the strategy
3. Checks each skill's `triggers` list for substring matches
4. Match found: `"deep dive into"` → `YourSkill`
5. Engine calls `skill.execute(context, {"message": ...})`
6. Skill result is returned directly (strategy is skipped)

**Priority:** Skills are checked **before** the strategy executes. If no skill matches, the normal strategy runs.

---

## Key Rules

| Rule | Why |
|------|-----|
| `triggers` should be specific | Avoid false matches like `"the"` |
| Use `self.get_tool()` not direct imports | Tools are injected by the Engine |
| Return `Result`, not raw data | Consistent with tool return format |
| Handle missing tools gracefully | Check in `health_check()` |
| `required_tools` must all be registered | Engine validates at startup |
