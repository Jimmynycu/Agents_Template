# Adding Custom Providers

> Step-by-step guide to integrating a new LLM provider.

---

## Overview

Providers extend `IProvider` (which extends `IExtension`). They translate between the system's `Message`/`Response` types and the external API's format. The Registry discovers them automatically.

**Built-in providers:** Claude (Anthropic), OpenAI, Local (Ollama).

---

## Step 1: Create the Provider Directory

```
extensions/providers/your_provider/
├── __init__.py
└── provider.py
```

---

## Step 2: Implement the Provider Class

```python
# extensions/providers/your_provider/provider.py

import os
import logging
from typing import List, Optional, AsyncIterator

from core.types import (
    Message, MessageRole, Response, ToolCall,
    Usage, StopReason, Context, Result, ResultStatus,
)
from core.interfaces.provider import IProvider

logger = logging.getLogger(__name__)


class YourProvider(IProvider):
    """Your custom LLM provider."""

    def __init__(self):
        self._client = None
        self._model: str = "your-default-model"
        self._api_key: str = ""

    # --- Identity ---

    @property
    def name(self) -> str:
        return "your_provider"    # Unique name, used in config

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def model(self) -> str:
        return self._model

    # --- Lifecycle ---

    async def initialize(self, config: dict) -> None:
        """Set up the API client."""
        self._api_key = config.get("api_key", "")
        # Resolve ${ENV_VAR} references
        if self._api_key.startswith("${") and self._api_key.endswith("}"):
            self._api_key = os.environ.get(self._api_key[2:-1], "")

        self._model = config.get("model", "your-default-model")

        # Import and initialize your SDK
        # import your_sdk
        # self._client = your_sdk.AsyncClient(api_key=self._api_key)

    async def cleanup(self) -> None:
        self._client = None

    async def health_check(self) -> bool:
        return self._client is not None and bool(self._api_key)

    # --- Core Methods ---

    def supports_tools(self) -> bool:
        """Does this provider support function/tool calling?"""
        return True  # or False

    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[dict]] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> Response:
        """
        Send messages and get a response.

        You MUST:
        1. Convert our Message objects → your API's format
        2. Make the API call
        3. Convert the API response → our Response object
        """
        if self._client is None:
            raise RuntimeError("Provider not initialized")

        # --- Step 1: Convert messages ---
        api_messages = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                api_messages.append({"role": "system", "content": msg.content})
            elif msg.role == MessageRole.USER:
                api_messages.append({"role": "user", "content": msg.content})
            elif msg.role == MessageRole.ASSISTANT:
                api_messages.append({"role": "assistant", "content": msg.content})
            elif msg.role == MessageRole.TOOL:
                for tr in msg.tool_results:
                    api_messages.append({
                        "role": "tool",
                        "tool_call_id": tr.tool_call_id,
                        "content": tr.content,
                    })

        # --- Step 2: Convert tools ---
        api_tools = None
        if tools and self.supports_tools():
            api_tools = [
                {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {}),
                }
                for t in tools
            ]

        # --- Step 3: Make API call ---
        # response = await self._client.chat(
        #     model=self._model,
        #     messages=api_messages,
        #     tools=api_tools,
        #     temperature=temperature,
        #     max_tokens=max_tokens,
        # )

        # --- Step 4: Convert response ---
        # Parse content and tool calls from your API's response format
        content_text = "Hello from your provider!"  # Replace with actual
        tool_calls = []  # Parse ToolCall objects if any

        return Response(
            content=content_text,
            tool_calls=tool_calls,
            stop_reason=StopReason.END_TURN,
            usage=Usage(
                prompt_tokens=0,     # From API response
                completion_tokens=0,
                total_tokens=0,
            ),
            model=self._model,
            raw_response=None,       # Store original for debugging
        )

    async def stream(
        self,
        messages: List[Message],
        **kwargs,
    ) -> AsyncIterator[str]:
        """Stream response tokens as plain text."""
        if self._client is None:
            raise RuntimeError("Provider not initialized")

        # Convert messages and stream
        # async for chunk in self._client.stream(...):
        #     yield chunk.text
        yield "Streaming not implemented yet"
```

---

## Step 3: Create the Package Init

```python
# extensions/providers/your_provider/__init__.py
from extensions.providers.your_provider.provider import YourProvider
```

---

## Step 4: Add Provider Config

```yaml
# config/providers.yaml
your_provider:
  api_key: "${YOUR_PROVIDER_API_KEY}"
  model: "your-default-model"
```

---

## Step 5: Register in extensions.yaml

```yaml
# config/extensions.yaml
providers:
  # ... existing providers ...
  - name: your_provider
    path: extensions/providers/your_provider
    enabled: true
    config:
      api_key: "${YOUR_PROVIDER_API_KEY}"
```

---

## Step 6: Add Pricing (Optional)

```yaml
# config/pricing.yaml
your-default-model:
  input_per_million: 1.00
  output_per_million: 5.00
```

---

## Step 7: Use It

```bash
# As default provider
python main.py --provider your_provider "Hello world"

# Or set in a blueprint
```

```yaml
# agents/blueprints/my_agent.yaml
provider: your_provider
model: your-default-model
```

---

## Message Format Conversion Reference

Your provider must convert between these types:

### Input: Our `Message` → Your API

| Our Field | Type | Notes |
|-----------|------|-------|
| `msg.role` | `MessageRole` enum | `.value` gives `"system"`, `"user"`, `"assistant"`, `"tool"` |
| `msg.content` | `str \| None` | Text content |
| `msg.tool_calls` | `List[ToolCall]` | For assistant messages with tool use |
| `msg.tool_results` | `List[ToolResult]` | For tool response messages |

### Output: Your API → Our `Response`

| Our Field | Type | Required |
|-----------|------|----------|
| `content` | `str \| None` | Text response |
| `tool_calls` | `List[ToolCall]` | Each needs `id`, `name`, `arguments` dict |
| `stop_reason` | `StopReason` | `END_TURN`, `MAX_TOKENS`, `TOOL_USE`, `STOP_SEQUENCE` |
| `usage` | `Usage` | `prompt_tokens`, `completion_tokens`, `total_tokens` |
| `model` | `str` | Model name from API response |

---

## Key Rules

| Rule | Why |
|------|-----|
| Do NOT override `execute()` | The default in `IProvider` delegates to `chat()` |
| Do NOT override `type` | It returns `"provider"` for Registry classification |
| `stream()` yields text only | No tool call handling in streaming mode |
| Handle missing API keys gracefully | Log a warning in `initialize()`, raise in `chat()` |
| `raw_response` is for debugging | Store the original API response object |
