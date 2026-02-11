"""
Agent Factory — Creates AgentInstance from blueprint YAML.

Implements: docs/specs/operations.md §10
"""

import yaml
import logging
from pathlib import Path
from core.types import AgentInstance

logger = logging.getLogger(__name__)


class AgentFactory:
    """
    Creates AgentInstance objects from blueprint YAML files.
    Blueprints live in agents/blueprints/*.yaml.
    Runtime instances get a folder in agents/runtime/instances/{session_id}/.
    """

    def __init__(self, blueprints_dir: Path, runtime_dir: Path):
        """
        Args:
            blueprints_dir: Path to agents/blueprints/
            runtime_dir: Path to agents/runtime/instances/
        """
        self.blueprints_dir = blueprints_dir
        self.runtime_dir = runtime_dir
        self._blueprints: dict[str, dict] = {}
        self._load_blueprints()

    def _load_blueprints(self) -> None:
        """Load all blueprint YAML files from the blueprints directory."""
        if not self.blueprints_dir.exists():
            logger.warning(f"Blueprints directory not found: {self.blueprints_dir}")
            return

        for yaml_file in self.blueprints_dir.glob("*.yaml"):
            with open(yaml_file) as f:
                blueprint = yaml.safe_load(f) or {}
            name = blueprint.get("name", yaml_file.stem)
            self._blueprints[name] = blueprint
            logger.info(f"Loaded blueprint: {name}")

    def create(self, blueprint_name: str, session_id: str) -> AgentInstance:
        """
        Create a new AgentInstance from a named blueprint.

        Args:
            blueprint_name: Name of the blueprint (e.g., 'research_agent')
            session_id: Unique session ID for this instance

        Returns:
            AgentInstance ready for use
        """
        blueprint = self._blueprints.get(blueprint_name)
        if blueprint is None:
            available = list(self._blueprints.keys())
            raise ValueError(
                f"Blueprint '{blueprint_name}' not found. Available: {available}"
            )

        instance_dir = self.runtime_dir / session_id
        instance_dir.mkdir(parents=True, exist_ok=True)

        return AgentInstance(
            id=session_id,
            blueprint=blueprint,
            state_file=instance_dir / "state.json",
            memory_file=instance_dir / "memory.db",
        )

    def list_blueprints(self) -> list[str]:
        """List all available blueprint names."""
        return list(self._blueprints.keys())
