# Interface Definitions Reference

> **Purpose:** Complete interface specifications for the agent template system.  
> **Referenced by:** [MASTER_PLAN.md](../plan/MASTER_PLAN.md) Section 6

---

## Overview

| Interface | Purpose | File |
|-----------|---------|------|
| `IProvider` | LLM provider abstraction | `core/interfaces/provider.py` |
| `ITool` | Atomic tool operations | `core/interfaces/tool.py` |
| `IMemory` | Conversation + vector memory | `core/interfaces/memory.py` |
| `IExtension` | Base for all extensions | `core/interfaces/extension.py` |
| `ISkill` | Multi-step workflows | `core/interfaces/skill.py` |

---

## 1. IProvider Interface

```python
from abc import ABC, abstractmethod
from typing import List, Optional, AsyncIterator
from core.types import Message, Response, ToolSchema

class IProvider(ABC):
    """Abstract base for LLM providers"""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier (e.g., 'claude', 'openai')"""
        pass
    
    @property
    @abstractmethod
    def model(self) -> str:
        """Current model being used"""
        pass
    
    @abstractmethod
    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[ToolSchema]] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> Response:
        """Send messages and get response, optionally with tool definitions"""
        pass
    
    @abstractmethod
    def supports_tools(self) -> bool:
        """Does this provider support tool/function calling?"""
        pass
    
    @abstractmethod
    async def stream(
        self,
        messages: List[Message],
        **kwargs
    ) -> AsyncIterator[str]:
        """Stream response tokens"""
        pass
```

---

## 2. ITool Interface

```python
from abc import ABC, abstractmethod
from typing import Any, Optional
from core.types import Context, Result

class ITool(ABC):
    """
    Abstract base class for all tools.
    Tools are ATOMIC operations: single-purpose, deterministic, no orchestration.
    
    Examples: web_search, read_file, calculate, parse_pdf
    """
    
    @property
    @abstractmethod
    def name(self) -> str:
        """
        Unique tool identifier. Must be snake_case.
        Example: "web_search", "parse_document"
        """
        pass
    
    @property
    @abstractmethod
    def description(self) -> str:
        """
        Clear description for the LLM to understand when to use this tool.
        Should explain: what it does, when to use it, what it returns.
        
        Example: "Search the web for information. Use when you need current 
        information not in your training data. Returns a list of search results 
        with titles, URLs, and snippets."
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
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return",
                    "default": 5,
                    "minimum": 1,
                    "maximum": 20
                }
            },
            "required": ["query"]
        }
        """
        pass
    
    @property
    def returns(self) -> dict:
        """
        JSON Schema for return type (optional but recommended).
        
        Example:
        {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "snippet": {"type": "string"}
                }
            }
        }
        """
        return {"type": "any"}
    
    def validate_params(self, params: dict) -> tuple[bool, Optional[str]]:
        """
        Validate parameters before execution.
        Returns: (is_valid, error_message)
        Default implementation uses JSON Schema validation.
        """
        try:
            import jsonschema
            jsonschema.validate(params, self.parameters)
            return True, None
        except jsonschema.ValidationError as e:
            return False, str(e.message)
    
    @abstractmethod
    async def execute(self, params: dict, context: Context) -> Result:
        """
        Execute the tool with given parameters.
        
        Args:
            params: Validated parameters matching self.parameters schema
            context: Execution context with agent state, memory, etc.
        
        Returns:
            Result with status and data
        """
        pass
    
    def to_schema(self) -> dict:
        """Convert to MCP-compatible tool schema for provider"""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters
        }
```

---

## 3. IMemory Interface

```python
from abc import ABC, abstractmethod
from typing import List, Optional, Any
from datetime import datetime
from dataclasses import dataclass, field
from core.types import Message

@dataclass
class MemoryEntry:
    """A single memory entry"""
    id: str                      # Unique ID
    content: str                 # The stored content
    metadata: dict[str, Any]     # Arbitrary metadata
    embedding: Optional[List[float]] = None  # Vector embedding if computed
    created_at: datetime = field(default_factory=datetime.now)
    
@dataclass
class SearchResult:
    """Result from memory search"""
    entry: MemoryEntry
    score: float                 # Similarity score (0-1, higher is better)
    
class IMemory(ABC):
    """
    Abstract base class for memory systems.
    Handles both conversation memory and long-term vector storage.
    """
    
    # === Conversation Memory ===
    
    @abstractmethod
    async def store_message(self, message: Message, session_id: str) -> str:
        """
        Store a conversation message.
        Returns: entry ID
        """
        pass
    
    @abstractmethod
    async def get_conversation(
        self, 
        session_id: str, 
        limit: Optional[int] = None
    ) -> List[Message]:
        """
        Retrieve conversation history for a session.
        Args:
            session_id: Session identifier
            limit: Max messages to return (None = all)
        Returns: Messages in chronological order
        """
        pass
    
    @abstractmethod
    async def clear_conversation(self, session_id: str) -> None:
        """Clear all messages for a session"""
        pass
    
    # === Long-term Vector Memory ===
    
    @abstractmethod
    async def store(
        self,
        content: str,
        metadata: dict[str, Any],
        collection: str = "default"
    ) -> str:
        """
        Store content in vector memory.
        Args:
            content: Text to store (will be embedded)
            metadata: Arbitrary metadata to attach
            collection: Collection/namespace to store in
        Returns: entry ID
        """
        pass
    
    @abstractmethod
    async def search(
        self,
        query: str,
        collection: str = "default",
        limit: int = 5,
        filter: Optional[dict] = None
    ) -> List[SearchResult]:
        """
        Semantic search in vector memory.
        Args:
            query: Search query (will be embedded)
            collection: Collection to search in
            limit: Max results
            filter: Metadata filter (e.g., {"source": "pdf"})
        Returns: Ranked search results
        """
        pass
    
    @abstractmethod
    async def delete(self, entry_id: str) -> bool:
        """Delete a memory entry by ID. Returns True if deleted."""
        pass
    
    @abstractmethod
    async def clear_collection(self, collection: str) -> None:
        """Clear all entries in a collection"""
        pass
    
    # === Configuration ===
    
    @property
    @abstractmethod
    def embedding_model(self) -> str:
        """
        Which embedding model is used.
        Example: "text-embedding-3-small"
        """
        pass
    
    @property
    @abstractmethod
    def chunk_size(self) -> int:
        """
        Document chunk size for vector storage.
        Default recommendation: 512 tokens
        """
        pass
    
    @property
    @abstractmethod
    def chunk_overlap(self) -> int:
        """
        Overlap between chunks.
        Default recommendation: 50 tokens
        """
        pass
```

---

## 4. IExtension Interface

```python
from abc import ABC, abstractmethod
from core.types import Context, Result

class IExtension(ABC):
    """Base interface for all extensions (tools, skills, future tech)"""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Unique extension identifier"""
        pass
    
    @property
    @abstractmethod
    def version(self) -> str:
        """Semantic version (e.g., '1.0.0')"""
        pass
    
    @property
    @abstractmethod
    def type(self) -> str:
        """Extension type: 'tool' | 'skill' | 'provider' | custom"""
        pass
    
    @abstractmethod
    def initialize(self, config: dict) -> None:
        """Called once on startup with extension config"""
        pass
    
    @abstractmethod
    async def execute(self, context: Context, params: dict) -> Result:
        """Execute the extension's main functionality"""
        pass
    
    @abstractmethod
    def cleanup(self) -> None:
        """Called on shutdown for cleanup"""
        pass
    
    @abstractmethod
    def health_check(self) -> bool:
        """Return True if extension is healthy"""
        pass
```

---

## 5. ISkill Interface (extends IExtension)

```python
from typing import List, Dict
from abc import abstractmethod
from core.interfaces.extension import IExtension
from core.interfaces.tool import ITool
from core.types import Context, Result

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
    
    # Tool registry (injected by the engine on initialization)
    _tools: Dict[str, ITool] = {}
    
    @property
    def type(self) -> str:
        return "skill"  # Always "skill" for ISkill
    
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
    
    def initialize(self, config: dict) -> None:
        """
        Called by engine on startup. Receives tool registry.
        Override to add custom initialization.
        """
        self._tools = config.get("tools", {})
        
        # Verify required tools are available
        missing = [t for t in self.required_tools if t not in self._tools]
        if missing:
            raise RuntimeError(f"Skill '{self.name}' missing required tools: {missing}")
    
    def get_tool(self, name: str) -> ITool:
        """Get a tool by name. Raises KeyError if not found."""
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found. Available: {list(self._tools.keys())}")
        return self._tools[name]
    
    async def call_tool(self, name: str, params: dict, context: Context) -> Result:
        """
        Convenience method to call a tool by name.
        Handles validation and error wrapping.
        """
        tool = self.get_tool(name)
        
        # Validate parameters
        is_valid, error = tool.validate_params(params)
        if not is_valid:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"Invalid params for {name}: {error}",
                error_type="ValidationError"
            )
        
        # Execute tool
        return await tool.execute(params, context)
    
    @abstractmethod
    async def execute(self, context: Context, params: dict) -> Result:
        """
        Execute the skill workflow.
        
        Override this to implement your multi-step logic.
        Use self.call_tool() to invoke tools.
        
        Example implementation:
        ```python
        async def execute(self, context: Context, params: dict) -> Result:
            # Step 1: Search the web
            search_result = await self.call_tool("web_search", {
                "query": params["topic"]
            }, context)
            
            if search_result.status != ResultStatus.SUCCESS:
                return search_result
            
            # Step 2: Parse documents
            docs = []
            for url in search_result.data[:3]:
                doc_result = await self.call_tool("doc_parser", {
                    "url": url["url"]
                }, context)
                if doc_result.status == ResultStatus.SUCCESS:
                    docs.append(doc_result.data)
            
            # Step 3: Store in memory for later
            await self.call_tool("vector_store", {
                "action": "store",
                "content": docs,
                "metadata": {"topic": params["topic"]}
            }, context)
            
            # Step 4: Synthesize report
            return Result(
                status=ResultStatus.SUCCESS,
                data={"sources": len(docs), "report": synthesize(docs)}
            )
        ```
        """
        pass
```

---

## Tool vs Skill Distinction

| Aspect | Tool | Skill |
|--------|------|-------|
| **Purpose** | Single atomic operation | Multi-step workflow |
| **Complexity** | Simple, one action | Complex, orchestrates multiple tools |
| **Example** | `web_search`, `read_file` | `research` (uses web_search + doc_parser + memory) |
| **Interface** | `ITool` | `ISkill` (extends `IExtension`) |
| **Called by** | LLM directly via tool_calls | Engine when specific task detected |
| **State** | Stateless | Can maintain state across steps |
