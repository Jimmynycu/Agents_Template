"""
ISkill — Multi-step workflow interface.

Extends IExtension. Skills orchestrate multiple tools.
Implements: docs/specs/interfaces.md §5
"""

from abc import abstractmethod
from typing import List, Dict, Optional
from core.interfaces.extension import IExtension
from core.interfaces.tool import ITool


class ISkill(IExtension):
    """
    Skills are multi-step workflows that orchestrate tools.
    They are HIGHER-LEVEL than tools.

    Example: ResearchSkill
    - Uses web_search tool to find sources
    - Uses doc_parser tool to extract content
    - Uses vector_store tool to cache results
    - Synthesizes into final report
    """

    @property
    def type(self) -> str:
        return "skill"

    @property
    @abstractmethod
    def triggers(self) -> List[str]:
        """
        Keywords/patterns that trigger this skill.
        Example: ["research", "find information about", "look up"]
        """
        pass

    @property
    @abstractmethod
    def required_tools(self) -> List[str]:
        """
        Tool names this skill depends on.
        Example: ["web_search", "doc_parser", "vector_store"]
        """
        pass

    async def initialize(self, config: dict) -> None:
        """
        Initialize the skill. Tool references are resolved AFTER initialization
        by the registry calling set_tools().

        IMPORTANT: Concrete skills that override initialize() MUST
        call `await super().initialize(config)` as their first line.
        """
        self._tools: Dict[str, ITool] = {}
        self._config = config

    def set_tools(self, tools: Dict[str, ITool]) -> None:
        """
        Called by the Registry after all tools are loaded.
        Injects resolved tool references into the skill.
        """
        missing = [t for t in self.required_tools if t not in tools]
        if missing:
            raise ValueError(f"Skill '{self.name}' missing required tools: {missing}")
        self._tools = {name: tools[name] for name in self.required_tools}

    def get_tool(self, name: str) -> ITool:
        """Get a resolved tool by name."""
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not available in skill '{self.name}'")
        return self._tools[name]
