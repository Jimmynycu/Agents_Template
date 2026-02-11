"""
State Management — Manages agent instance lifecycle and session state.

Implements: docs/specs/operations.md §17
"""

from pathlib import Path
from typing import Optional, Dict, List
from core.types import AgentInstance


class StateManager:
    """
    Manages agent instance lifecycle and session state.
    Created once by Engine at startup.
    """

    def __init__(self, runtime_dir: Path):
        """
        Args:
            runtime_dir: Path to agents/runtime/instances/ folder.
        """
        self.runtime_dir = runtime_dir
        self._instances: Dict[str, AgentInstance] = {}

    async def create_session(self, instance: AgentInstance) -> None:
        """Register a new agent instance for tracking."""
        self._instances[instance.id] = instance
        instance.state_file.parent.mkdir(parents=True, exist_ok=True)

    async def get_session(self, session_id: str) -> Optional[AgentInstance]:
        """Retrieve an active session by ID."""
        return self._instances.get(session_id)

    async def save_all(self) -> None:
        """Persist state for all active instances."""
        for instance in self._instances.values():
            await instance.save_state()

    async def cleanup(self) -> None:
        """Save all state and clear references on shutdown."""
        await self.save_all()
        self._instances.clear()

    def list_sessions(self) -> List[str]:
        """List all active session IDs."""
        return list(self._instances.keys())
