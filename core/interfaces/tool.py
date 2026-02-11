"""
ITool — Atomic tool operations interface.

Extends IExtension so the Registry can discover tools automatically.
Implements: docs/specs/interfaces.md §3
"""

from abc import abstractmethod
from typing import Any, Optional
from core.types import Context, Result
from core.interfaces.extension import IExtension


class ITool(IExtension):
    """
    Abstract base class for all tools.
    Tools are ATOMIC operations: single-purpose, deterministic, no orchestration.
    Extends IExtension so the Registry can discover tools automatically.

    Examples: web_search, read_file, calculate, parse_pdf
    """

    @property
    def type(self) -> str:
        return "tool"

    @property
    @abstractmethod
    def description(self) -> str:
        """
        Clear description for the LLM to understand when to use this tool.
        Should explain: what it does, when to use it, what it returns.
        """
        pass

    @property
    @abstractmethod
    def parameters(self) -> dict:
        """
        JSON Schema for tool parameters. MCP-compatible format.

        Example:
        {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query"
                }
            },
            "required": ["query"]
        }
        """
        pass

    @property
    def returns(self) -> dict:
        """JSON Schema for return type (optional but recommended)."""
        return {"type": "any"}

    def validate_params(self, params: dict) -> tuple[bool, Optional[str]]:
        """
        Validate parameters before execution.
        Returns: (is_valid, error_message)
        """
        try:
            import jsonschema
            jsonschema.validate(params, self.parameters)
            return True, None
        except jsonschema.ValidationError as e:
            return False, str(e.message)

    @abstractmethod
    async def execute(self, context: Context, params: dict) -> Result:
        """
        Execute the tool with given parameters.

        Args:
            context: Execution context with agent state, memory, etc.
            params: Validated parameters matching self.parameters schema

        Returns:
            Result with status and data
        """
        pass

    def to_schema(self) -> dict:
        """Convert to MCP-compatible tool schema for provider."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }
