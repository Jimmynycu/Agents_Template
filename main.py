"""
Enterprise Agent Template System — CLI Entry Point

Usage:
    python main.py "What is quantum computing?"
    python main.py --provider openai --level 2 "Compare Python and Rust"
    python main.py --interactive
"""

import asyncio
import argparse
import json
import logging
import sys
from pathlib import Path

import yaml

from core.types import AgentInput, AgentInputConfig
from core.bus import EventBus
from core.state import StateManager
from core.registry import Registry
from core.memory import InMemoryMemory
from core.engine import Engine
from agents.runtime.agent_factory import AgentFactory


def setup_logging(config: dict) -> None:
    """Configure logging from agent.yaml settings."""
    log_config = config.get("logging", {})
    level = getattr(logging, log_config.get("level", "INFO").upper(), logging.INFO)
    fmt = log_config.get("format", "text")

    if fmt == "json":
        logging.basicConfig(
            level=level,
            format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
        )
    else:
        logging.basicConfig(
            level=level,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )


def load_config(args: argparse.Namespace) -> dict:
    """Load and merge configuration from all sources (operations.md §15)."""
    project_root = Path(__file__).parent

    # Load base configs
    agent_config_path = project_root / "config" / "agent.yaml"
    agent_config = {}
    if agent_config_path.exists():
        with open(agent_config_path) as f:
            agent_config = yaml.safe_load(f) or {}

    # Apply CLI overrides (highest precedence)
    if args.provider:
        agent_config["default_provider"] = args.provider
    if args.level:
        agent_config["scaling_level"] = args.level
    if args.model:
        agent_config["model"] = args.model
    if args.debug:
        agent_config["debug"] = True

    return agent_config


async def run_single(message: str, config: dict) -> dict:
    """Run a single message through the engine."""
    project_root = Path(__file__).parent

    # Initialize components
    bus = EventBus()
    memory = InMemoryMemory()
    state_manager = StateManager(project_root / "agents" / "runtime" / "instances")
    registry = Registry()

    # Load extensions
    extensions_path = project_root / "config" / "extensions.yaml"
    if extensions_path.exists():
        with open(extensions_path) as f:
            extensions_config = yaml.safe_load(f) or {}
        await registry.discover(extensions_config, project_root)

    # Create agent factory
    agent_factory = AgentFactory(
        blueprints_dir=project_root / "agents" / "blueprints",
        runtime_dir=project_root / "agents" / "runtime" / "instances",
    )

    # Create and start engine
    engine = Engine(
        config=config,
        memory=memory,
        bus=bus,
        registry=registry,
        state_manager=state_manager,
        agent_factory=agent_factory,
    )
    await engine.start()

    try:
        agent_input = AgentInput(message=message)
        result = await engine.run_full(agent_input)
        return result
    finally:
        await engine.shutdown()


async def run_interactive(config: dict) -> None:
    """Run an interactive chat loop."""
    project_root = Path(__file__).parent

    bus = EventBus()
    memory = InMemoryMemory()
    state_manager = StateManager(project_root / "agents" / "runtime" / "instances")
    registry = Registry()

    extensions_path = project_root / "config" / "extensions.yaml"
    if extensions_path.exists():
        with open(extensions_path) as f:
            extensions_config = yaml.safe_load(f) or {}
        await registry.discover(extensions_config, project_root)

    agent_factory = AgentFactory(
        blueprints_dir=project_root / "agents" / "blueprints",
        runtime_dir=project_root / "agents" / "runtime" / "instances",
    )

    engine = Engine(
        config=config,
        memory=memory,
        bus=bus,
        registry=registry,
        state_manager=state_manager,
        agent_factory=agent_factory,
    )
    await engine.start()

    session_id = None
    print("\n🤖 Agent Template System — Interactive Mode")
    print(f"   Provider: {config.get('default_provider', 'claude')}")
    print(f"   Level: {config.get('scaling_level', 1)}")
    print("   Type 'quit' or 'exit' to stop.\n")

    try:
        while True:
            try:
                user_input = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\nGoodbye! 👋")
                break

            if user_input.lower() in ("quit", "exit", "q"):
                print("\nGoodbye! 👋")
                break

            if not user_input:
                continue

            agent_input = AgentInput(message=user_input)
            result = await engine.run_full(agent_input, session_id=session_id)

            # Persist session for multi-turn
            if session_id is None:
                session_id = result.get("debug", {}).get("task_id", "session-default")

            print(f"\nAgent: {result.get('content', 'No response')}")

            if config.get("debug"):
                meta = result.get("metadata", {})
                print(f"\n  [tokens: {meta.get('usage', {}).get('total_tokens', '?')} | "
                      f"cost: ${meta.get('cost_usd', 0):.4f} | "
                      f"time: {meta.get('duration_ms', '?')}ms]")
            print()

    finally:
        await engine.shutdown()


def main():
    parser = argparse.ArgumentParser(
        description="Enterprise Agent Template System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("message", nargs="?", help="Message to send to the agent")
    parser.add_argument("--provider", "-p", help="LLM provider (claude, openai, local)")
    parser.add_argument("--model", "-m", help="Model name override")
    parser.add_argument("--level", "-l", type=int, choices=[1, 2, 3, 4],
                        help="Scaling level (1-4)")
    parser.add_argument("--interactive", "-i", action="store_true",
                        help="Run in interactive chat mode")
    parser.add_argument("--debug", "-d", action="store_true",
                        help="Enable debug output")
    parser.add_argument("--json", "-j", action="store_true",
                        help="Output raw JSON instead of formatted text")

    args = parser.parse_args()
    config = load_config(args)
    setup_logging(config)

    if args.interactive:
        asyncio.run(run_interactive(config))
    elif args.message:
        result = asyncio.run(run_single(args.message, config))
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(result.get("content", "No response"))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
