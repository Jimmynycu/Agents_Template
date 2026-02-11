"""
Vector Store Tool — LLM-facing wrapper for IMemory store/search.

Implements: docs/specs/operations.md §4
"""

import logging
from core.types import Context, Result, ResultStatus
from core.interfaces.tool import ITool

logger = logging.getLogger(__name__)


class VectorStoreTool(ITool):
    """
    Store or search content in vector memory.
    Delegates to context.memory (IMemory) under the hood.
    """

    def __init__(self):
        self._config: dict = {}

    @property
    def name(self) -> str:
        return "vector_store"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return (
            "Store or search content in vector memory. Use 'store' to save "
            "information for later retrieval. Use 'search' to find relevant "
            "previously stored content by semantic similarity."
        )

    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["store", "search"],
                    "description": "Whether to store or search content",
                },
                "content": {
                    "type": "string",
                    "description": "Content to store (required for 'store' action)",
                },
                "query": {
                    "type": "string",
                    "description": "Search query (required for 'search' action)",
                },
                "collection": {
                    "type": "string",
                    "default": "default",
                    "description": "Collection name for organizing entries",
                },
                "metadata": {
                    "type": "object",
                    "default": {},
                    "description": "Metadata to attach (store action only)",
                },
                "limit": {
                    "type": "integer",
                    "default": 5,
                    "minimum": 1,
                    "maximum": 50,
                    "description": "Max results to return (search action only)",
                },
            },
            "required": ["action"],
        }

    async def initialize(self, config: dict) -> None:
        self._config = config

    async def execute(self, context: Context, params: dict) -> Result:
        """Execute store or search against context.memory."""
        if context.memory is None:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message="No memory backend configured",
                error_type="ConfigurationError",
            )

        action = params.get("action", "search")

        if action == "store":
            content = params.get("content")
            if not content:
                return Result(
                    status=ResultStatus.ERROR,
                    data=None,
                    error_message="'content' is required for 'store' action",
                    error_type="ValidationError",
                )
            entry_id = await context.memory.store(
                content=content,
                metadata=params.get("metadata", {}),
                collection=params.get("collection", "default"),
            )
            return Result(status=ResultStatus.SUCCESS, data={"entry_id": entry_id})

        elif action == "search":
            query = params.get("query")
            if not query:
                return Result(
                    status=ResultStatus.ERROR,
                    data=None,
                    error_message="'query' is required for 'search' action",
                    error_type="ValidationError",
                )
            results = await context.memory.search(
                query=query,
                collection=params.get("collection", "default"),
                limit=params.get("limit", 5),
            )
            return Result(
                status=ResultStatus.SUCCESS,
                data=[
                    {
                        "content": r.entry.content,
                        "score": r.score,
                        "metadata": r.entry.metadata,
                        "id": r.entry.id,
                    }
                    for r in results
                ],
            )

        else:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"Unknown action: {action}. Use 'store' or 'search'.",
                error_type="ValidationError",
            )

    async def cleanup(self) -> None:
        pass

    async def health_check(self) -> bool:
        return True
