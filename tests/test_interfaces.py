"""
Unit Tests — Core Interfaces

Verifies that all ABCs are properly abstract and can be subclassed.
"""

import pytest
from abc import ABC
from core.interfaces.extension import IExtension
from core.interfaces.provider import IProvider
from core.interfaces.tool import ITool
from core.interfaces.memory import IMemory, MemoryEntry, SearchResult
from core.interfaces.skill import ISkill


class TestIExtension:

    def test_cannot_instantiate(self):
        """IExtension is abstract and cannot be instantiated directly."""
        with pytest.raises(TypeError):
            IExtension()

    def test_subclass_requires_methods(self):
        """Subclass must implement all abstract methods."""
        class Incomplete(IExtension):
            pass
        with pytest.raises(TypeError):
            Incomplete()

    def test_subclass_works(self):
        """Complete subclass can be instantiated."""
        class Complete(IExtension):
            @property
            def name(self): return "test"
            @property
            def version(self): return "1.0"
            async def initialize(self, config): pass
            async def cleanup(self): pass
            async def health_check(self): return True

        ext = Complete()
        assert ext.name == "test"
        assert ext.version == "1.0"
        assert ext.type == "extension"


class TestIProvider:

    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            IProvider()

    def test_type_is_provider(self):
        """IProvider.type returns 'provider'."""
        class TestProvider(IProvider):
            @property
            def name(self): return "test"
            @property
            def version(self): return "1.0"
            @property
            def model(self): return "test-model"
            def supports_tools(self): return True
            async def initialize(self, config): pass
            async def cleanup(self): pass
            async def health_check(self): return True
            async def chat(self, messages, **kwargs): pass
            async def stream(self, messages, **kwargs):
                yield "test"

        p = TestProvider()
        assert p.type == "provider"
        assert p.model == "test-model"


class TestITool:

    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            ITool()

    def test_type_is_tool(self):
        class TestTool(ITool):
            @property
            def name(self): return "test"
            @property
            def version(self): return "1.0"
            @property
            def description(self): return "A test tool"
            @property
            def parameters(self): return {"type": "object", "properties": {}}
            async def initialize(self, config): pass
            async def cleanup(self): pass
            async def health_check(self): return True
            async def execute(self, context, params): pass

        t = TestTool()
        assert t.type == "tool"
        assert t.description == "A test tool"

    def test_to_schema(self):
        """to_schema() generates MCP-compatible schema."""
        class SchemaTool(ITool):
            @property
            def name(self): return "my_tool"
            @property
            def version(self): return "1.0"
            @property
            def description(self): return "Does things"
            @property
            def parameters(self): return {
                "type": "object",
                "properties": {"x": {"type": "string"}},
                "required": ["x"]
            }
            async def initialize(self, config): pass
            async def cleanup(self): pass
            async def health_check(self): return True
            async def execute(self, context, params): pass

        schema = SchemaTool().to_schema()
        assert schema["name"] == "my_tool"
        assert schema["description"] == "Does things"
        assert "input_schema" in schema
        assert schema["input_schema"]["properties"]["x"]["type"] == "string"


class TestIMemory:

    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            IMemory()


class TestISkill:

    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            ISkill()

    def test_type_is_skill(self):
        class TestSkill(ISkill):
            @property
            def name(self): return "test"
            @property
            def version(self): return "1.0"
            @property
            def triggers(self): return ["hello"]
            @property
            def required_tools(self): return []
            async def initialize(self, config): pass
            async def cleanup(self): pass
            async def health_check(self): return True
            async def execute(self, context, params): pass

        s = TestSkill()
        assert s.type == "skill"
        assert s.triggers == ["hello"]


class TestMemoryEntry:

    def test_creation(self):
        entry = MemoryEntry(
            id="entry-1",
            content="Some memory",
            metadata={"source": "test"},
            collection="default",
        )
        assert entry.id == "entry-1"
        assert entry.content == "Some memory"
        assert entry.embedding is None


class TestSearchResult:

    def test_creation(self):
        entry = MemoryEntry(id="1", content="found", metadata={}, collection="c")
        sr = SearchResult(entry=entry, score=0.95)
        assert sr.score == 0.95
        assert sr.entry.content == "found"
