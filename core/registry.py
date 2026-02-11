"""
Registry — Dynamic extension discovery and loading.

Loads IExtension subclasses listed in config/extensions.yaml.
Implements: docs/specs/interfaces.md §6, operations.md §16
"""

import importlib
import importlib.util
import inspect
import logging
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from core.interfaces.extension import IExtension
from core.interfaces.provider import IProvider
from core.interfaces.tool import ITool
from core.interfaces.skill import ISkill

logger = logging.getLogger(__name__)


def _merge_config(ext_config_path: Path, override: dict) -> dict:
    """
    Merge extension's own config.yaml with extensions.yaml overrides.

    WARNING: This is a SHALLOW merge. Nested dicts are replaced entirely,
    not merged recursively.
    """
    base: dict = {}
    if ext_config_path.exists():
        with open(ext_config_path) as f:
            base = yaml.safe_load(f) or {}
    # Shallow merge: override wins on conflict
    base.update(override)
    return base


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

        IMPORTANT: Discovery order matters. Tools and providers
        are loaded FIRST (pass 1), then skills (pass 2). This guarantees
        that when set_tools() is called on a skill, ALL tools are already
        registered regardless of config order.
        """
        all_extensions = await self._load_from_manifest(extensions_config, project_root)

        # Pass 1: Load providers and tools
        for ext in all_extensions:
            if ext.type == "provider":
                self.providers[ext.name] = ext  # type: ignore
            elif ext.type == "tool":
                self.tools[ext.name] = ext  # type: ignore

        # Pass 2: Load skills (tools are now fully available)
        for ext in all_extensions:
            if ext.type == "skill":
                self.skills[ext.name] = ext  # type: ignore
                ext.set_tools(self.tools)  # type: ignore

    async def _load_from_manifest(
        self, extensions_config: dict, project_root: Path
    ) -> List[IExtension]:
        """
        Import modules from paths listed in extensions.yaml.
        Skips entries with enabled=false.
        """
        extensions: List[IExtension] = []
        for section in ["providers", "tools", "skills"]:
            for entry in extensions_config.get(section, []):
                if not entry.get("enabled", True):
                    logger.info(f"Skipping disabled extension: {entry.get('name', '?')}")
                    continue
                module_path = project_root / entry["path"]
                # Merge extension's own config.yaml with extensions.yaml overrides
                ext_config_path = module_path / "config.yaml"
                merged_config = _merge_config(ext_config_path, entry.get("config", {}))
                try:
                    ext = self._import_extension(module_path)
                    await ext.initialize(merged_config)
                    extensions.append(ext)
                    logger.info(f"Loaded extension: {ext.name} v{ext.version} ({ext.type})")
                except Exception as e:
                    logger.error(f"Failed to load extension from {module_path}: {e}")
                    raise
        return extensions

    def _import_extension(self, module_path: Path) -> IExtension:
        """
        Dynamically import a Python module and find the IExtension subclass.

        Convention: Each extension folder contains a Python file with exactly one
        IExtension subclass. The file to import is determined by probing for common
        names in order: provider.py, tool.py, skill.py, then __init__.py.
        """
        # Determine which .py file to import
        py_file: Optional[Path] = None
        for candidate in ["provider.py", "tool.py", "skill.py", "__init__.py"]:
            candidate_path = module_path / candidate
            if candidate_path.exists():
                py_file = candidate_path
                break

        if py_file is None:
            raise FileNotFoundError(
                f"No importable Python file in {module_path}. "
                f"Expected one of: provider.py, tool.py, skill.py, __init__.py"
            )

        # Dynamic import
        module_name = f"ext_{module_path.name}"
        spec = importlib.util.spec_from_file_location(module_name, py_file)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot create module spec for {py_file}")

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        # Find the IExtension subclass (first concrete match wins)
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, IExtension)
                and obj is not IExtension
                and obj is not IProvider
                and obj is not ITool
                and obj is not ISkill
                and not inspect.isabstract(obj)
            ):
                return obj()  # Instantiate and return

        raise TypeError(f"No concrete IExtension subclass found in {py_file}")
