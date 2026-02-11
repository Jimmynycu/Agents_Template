# Interface Definitions Reference

> **Purpose:** Complete interface specifications for the agent template system.  
> **Referenced by:** [MASTER_PLAN.md](../plan/MASTER_PLAN.md) Section 4.4

---

## Overview

| Interface | Purpose | File | Extends |
|-----------|---------|------|---------|
| `IExtension` | Base for all extensions | `core/interfaces/extension.py` | ABC |
| `IProvider` | LLM provider abstraction | `core/interfaces/provider.py` | **IExtension** |
| `ITool` | Atomic tool operations | `core/interfaces/tool.py` | **IExtension** |
| `IMemory` | Conversation + vector memory | `core/interfaces/memory.py` | ABC |
| `ISkill` | Multi-step workflows | `core/interfaces/skill.py` | **IExtension** |

---

## Inheritance Hierarchy

```
IExtension (base for all discoverable extensions)
├── IProvider   (LLM providers — discoverable by registry)
├── ITool       (atomic tools — discoverable by registry)
└── ISkill      (multi-step workflows — discoverable by registry)

IMemory (standalone — not an extension, injected via config)
```

> **Design Decision (fixes #4, #5):** `ITool` and `IProvider` both extend `IExtension`.
> This allows the Registry to use a **single unified discovery pattern**: scan `extensions/`
> folders, find all `IExtension` subclasses, and categorize them by their `.type` property.
> `IMemory` is NOT an extension because memory is a singleton system service, not a
> pluggable component the LLM can invoke.

---

## 1. IExtension Interface (Base)

```python
from abc import ABC, abstractmethod
from core.types import Context, Result

class IExtension(ABC):
    """
    Base interface for all discoverable extensions.
    The Registry uses this to find and load tools, providers, and skills.
    """
    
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
    async def initialize(self, config: dict) -> None:
        """
        Called once on startup with extension config.
        
        NOTE (fixes #16): This is async to allow providers/tools that need
        async setup (e.g., testing API connectivity, opening DB connections).
        Use `await` for any I/O-bound initialization.
        """
        pass
    
    @abstractmethod
    async def execute(self, context: Context, params: dict) -> Result:
        """Execute the extension's main functionality"""
        pass
    
    @abstractmethod
    async def cleanup(self) -> None:
        """
        Called on shutdown for cleanup.
        
        NOTE (fixes #3): This is async to allow cleanup of async resources
        (e.g., closing DB connections, flushing HTTP sessions, stopping
        background tasks). Use `await` for any I/O-bound teardown.
        """
        pass
    
    @abstractmethod
    async def health_check(self) -> bool:
        """
        Return True if extension is healthy.
        
        NOTE (fixes #21): Made async because health checks may need to
        ping external APIs, databases, or other async resources.
        """
        pass
```

---

## 2. IProvider Interface (extends IExtension)

```python
from typing import List, Optional, AsyncIterator
from core.types import Message, Response, Context, Result, ResultStatus
from core.interfaces.extension import IExtension

class IProvider(IExtension):
    """
    Abstract base for LLM providers.
    Extends IExtension so the Registry can discover providers automatically.
    
    NOTE (fixes #1): Concrete providers should implement chat(), stream(),
    supports_tools(), model, name, version, initialize(), cleanup(), and
    health_check(). Do NOT override execute() — it delegates to chat()
    automatically for registry compatibility. If you must customize
    execute(), call super().execute() or ensure it returns
    Result(status=ResultStatus.SUCCESS, data=<Response>).
    
    NOTE (fixes #2): IProvider.execute() returns Result(data=Response).
    This is an INTENTIONAL exception to the Result.data JSON-serializable
    constraint (types.md §3). Provider results are consumed internally by
    the Engine (which extracts content/tool_calls from the Response object)
    and are NEVER passed through to_tool_result(). If you need to serialize
    a provider result, call response.to_dict() first.
    """
    
    @property
    def type(self) -> str:
        return "provider"  # Always "provider" for IProvider
    
    @property
    @abstractmethod
    def model(self) -> str:
        """Current model being used"""
        pass
    
    @abstractmethod
    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[dict]] = None,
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
        """
        Stream response tokens as plain text.
        
        NOTE (fixes #12): stream() yields text-only string chunks. It does NOT
        handle tool calls. If the model wants to call a tool, use chat() instead.
        Streaming is intended for real-time display of text responses only.
        If the model returns a tool_use stop_reason during a non-streaming call,
        the engine should fall back to chat() for that turn.
        """
        pass
    
    # IExtension.execute() delegates to chat() for providers
    async def execute(self, context: Context, params: dict) -> Result:
        """
        Providers use chat() instead. This wraps it for registry compatibility.
        DO NOT override this in concrete providers (fixes #1).
        """
        response = await self.chat(
            messages=context.messages,
            tools=params.get("tools"),
            temperature=params.get("temperature", 0.7),
            max_tokens=params.get("max_tokens", 4096),
        )
        return Result(status=ResultStatus.SUCCESS, data=response)
```

---

## 3. ITool Interface (extends IExtension)

```python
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
        return "tool"  # Always "tool" for ITool
    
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

## 4. IMemory Interface (standalone, NOT an extension)

> **Why standalone:** Memory is a singleton system service injected into Context.
> It is NOT a tool the LLM can invoke, and there is only ever one active memory
> implementation per agent. It does not need registry discovery.
>
> **Configuration (fixes #9):** Memory is configured in `config/agent.yaml` under
> the `memory` key. The Engine (not the Registry) instantiates the single IMemory
> implementation at startup and injects it into every Context.
>
> ```yaml
> # config/agent.yaml
> memory:
>   backend: "chromadb"           # chromadb | sqlite | in_memory
>   config:                       # Passed to the IMemory implementation's __init__
>     persist_directory: "./data/memory"
>     embedding_model: "text-embedding-3-small"
>     chunk_size: 512
>     chunk_overlap: 50
> ```
>
> ```python
> # In Engine.__init__():
> MEMORY_BACKENDS = {
>     "chromadb": ChromaMemory,
>     "sqlite": SQLiteMemory,
>     "in_memory": InMemoryMemory,
> }
> memory_cfg = config.get("memory", {"backend": "in_memory", "config": {}})
> memory_cls = MEMORY_BACKENDS[memory_cfg["backend"]]
> self.memory = memory_cls(**memory_cfg.get("config", {}))
> ```

```python
from abc import ABC, abstractmethod
from typing import List, Optional, Any
from datetime import datetime, timezone
from dataclasses import dataclass, field
from core.types import Message

@dataclass
class MemoryEntry:
    """A single memory entry"""
    id: str                      # Unique ID
    content: str                 # The stored content
    metadata: dict[str, Any]     # Arbitrary metadata
    embedding: Optional[List[float]] = None  # Vector embedding if computed
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)  # Fixes #1: UTC, not local time
    )
    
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
        """Store a conversation message. Returns: entry ID"""
        pass
    
    @abstractmethod
    async def get_conversation(
        self, 
        session_id: str, 
        limit: Optional[int] = None
    ) -> List[Message]:
        """Retrieve conversation history. Returns messages in chronological order."""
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
        """Store content in vector memory. Returns: entry ID"""
        pass
    
    @abstractmethod
    async def search(
        self,
        query: str,
        collection: str = "default",
        limit: int = 5,
        metadata_filter: Optional[dict] = None  # Renamed from `filter` (fixes #13)
    ) -> List[SearchResult]:
        """Semantic search in vector memory. Returns ranked results."""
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
        """Example: 'text-embedding-3-small'"""
        pass
    
    @property
    @abstractmethod
    def chunk_size(self) -> int:
        """Document chunk size. Default recommendation: 512 tokens"""
        pass
    
    @property
    @abstractmethod
    def chunk_overlap(self) -> int:
        """Overlap between chunks. Default recommendation: 50 tokens"""
        pass
    
    # === Lifecycle (fixes #10) ===
    
    @abstractmethod
    async def initialize(self) -> None:
        """
        Called once at startup to set up connections.
        
        Unlike IExtension.initialize(config), IMemory receives its config
        via __init__ (see config/agent.yaml memory section). This method
        handles async setup that __init__ cannot (e.g., opening DB connections,
        verifying ChromaDB collections exist).
        """
        pass
    
    @abstractmethod
    async def cleanup(self) -> None:
        """
        Called on shutdown to release resources.
        
        Close database connections, flush pending writes, etc.
        The Engine calls this during its shutdown() sequence.
        """
        pass
```

---

## 5. ISkill Interface (extends IExtension)

```python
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
    
    async def initialize(self, config: dict) -> None:
        """
        Initialize the skill. Tool references are resolved AFTER initialization
        by the registry calling set_tools().
        
        NOTE (fixes #6): Do NOT declare _tools as a class-level dict.
        Instance state must only be created in initialize() or __init__().
        
        IMPORTANT (fixes #19): Concrete skills that override initialize() MUST
        call `await super().initialize(config)` as their first line. Failing to
        do so will leave `self._tools` uninitialized, causing set_tools() and
        get_tool() to raise AttributeError.
        """
        self._tools: Dict[str, ITool] = {}  # Instance-level, not class-level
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
```

---

## 6. Registry Discovery Pattern

> Shows how the unified IExtension hierarchy enables automatic discovery.
>
> **Discovery model (fixes #11):** The Registry does NOT blindly scan the
> `extensions/` directory. It reads `config/extensions.yaml` (see operations.md §16)
> to get the explicit list of extensions to load, then imports only those paths.
> This prevents accidental loading of disabled/experimental extensions.

```python
# core/registry.py (simplified)
class Registry:
    """Loads IExtension subclasses listed in config/extensions.yaml."""
    
    def __init__(self):
        self.providers: Dict[str, IProvider] = {}
        self.tools: Dict[str, ITool] = {}
        self.skills: Dict[str, ISkill] = {}
    
    async def discover(self, extensions_config: dict, project_root: Path) -> None:
        """
        Load extensions listed in config/extensions.yaml.
        Only enabled extensions are loaded.
        
        Args:
            extensions_config: Parsed extensions.yaml dict with keys
                               'providers', 'tools', 'skills'.
            project_root: Project root for resolving relative paths.
        
        IMPORTANT (fixes #22): Discovery order matters. Tools and providers
        are loaded FIRST (pass 1), then skills (pass 2). This guarantees
        that when set_tools() is called on a skill, ALL tools are already
        registered regardless of config order.
        """
        all_extensions = await self._load_from_manifest(extensions_config, project_root)
        
        # Pass 1: Load providers and tools
        for ext in all_extensions:
            if ext.type == "provider":
                self.providers[ext.name] = ext
            elif ext.type == "tool":
                self.tools[ext.name] = ext
        
        # Pass 2: Load skills (tools are now fully available)
        for ext in all_extensions:
            if ext.type == "skill":
                self.skills[ext.name] = ext
                ext.set_tools(self.tools)  # Safe: all tools loaded in pass 1
    
    async def _load_from_manifest(
        self, extensions_config: dict, project_root: Path
    ) -> List[IExtension]:
        """
        Import modules from paths listed in extensions.yaml.
        Skips entries with enabled=false.
        Uses importlib to dynamically load Python modules and find
        IExtension subclasses within each module.
        
        NOTE (fixes #7): This is an async method because ext.initialize()
        is async.
        """
        extensions = []
        for section in ["providers", "tools", "skills"]:
            for entry in extensions_config.get(section, []):
                if not entry.get("enabled", True):
                    continue
                module_path = project_root / entry["path"]
                # Audit #22: Merge extension's own config.yaml with extensions.yaml overrides
                # Uses _merge_config from operations.md §16
                ext_config_path = module_path / "config.yaml"
                merged_config = _merge_config(ext_config_path, entry.get("config", {}))
                ext = self._import_extension(module_path)
                await ext.initialize(merged_config)  # Pass merged config
                extensions.append(ext)
        return extensions
    
    def _import_extension(self, module_path: Path) -> IExtension:
        """
        Dynamically import a Python module and find the IExtension subclass (audit #2).
        
        Convention: Each extension folder contains a Python file with exactly one
        IExtension subclass. The file to import is determined by probing for common
        names in order: provider.py, tool.py, skill.py, then __init__.py.
        
        Args:
            module_path: Absolute path to the extension folder
                         (e.g., project_root / "extensions/tools/web_search")
        
        Returns:
            An instantiated (but NOT initialized) IExtension subclass.
        
        Raises:
            FileNotFoundError: No importable .py file found in folder.
            TypeError: No IExtension subclass found in the module.
        """
        import importlib.util, inspect
        
        # Determine which .py file to import
        for candidate in ["provider.py", "tool.py", "skill.py", "__init__.py"]:
            py_file = module_path / candidate
            if py_file.exists():
                break
        else:
            raise FileNotFoundError(
                f"No importable Python file in {module_path}. "
                f"Expected one of: provider.py, tool.py, skill.py, __init__.py"
            )
        
        # Dynamic import
        module_name = f"ext_{module_path.name}"
        spec = importlib.util.spec_from_file_location(module_name, py_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        
        # Find the IExtension subclass (first match wins)
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, IExtension) and obj is not IExtension:
                return obj()  # Instantiate and return
        
        raise TypeError(f"No IExtension subclass found in {py_file}")
```

---

## Tool vs Skill Distinction

| Aspect | Tool | Skill |
|--------|------|-------|
| **Purpose** | Single atomic operation | Multi-step workflow |
| **Complexity** | Simple, one action | Complex, orchestrates multiple tools |
| **Example** | `web_search`, `read_file` | `research` (uses web_search + doc_parser + memory) |
| **Interface** | `ITool` (extends IExtension) | `ISkill` (extends IExtension) |
| **Called by** | LLM directly via tool_calls | Engine when specific task detected |
| **State** | Stateless | Can maintain state across steps |
| **Discovery** | Registry scans `extensions/tools/` | Registry scans `extensions/skills/` |
