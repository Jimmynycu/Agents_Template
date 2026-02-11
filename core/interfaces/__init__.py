"""
Enterprise Agent Template System - Interfaces Package

All abstract base classes for the extension system.
"""

from core.interfaces.extension import IExtension
from core.interfaces.provider import IProvider
from core.interfaces.tool import ITool
from core.interfaces.memory import IMemory, MemoryEntry, SearchResult
from core.interfaces.skill import ISkill

__all__ = [
    "IExtension",
    "IProvider",
    "ITool",
    "IMemory",
    "MemoryEntry",
    "SearchResult",
    "ISkill",
]
