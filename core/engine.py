"""
Engine — Core orchestration engine with strategy pattern for scaling levels.

Implements: docs/specs/operations.md §12, §1, §7, §8, §13, §15, §18
"""

import asyncio
import json
import re
import time
import uuid
import logging
import yaml
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, List, Dict, Any

from core.types import (
    Context, Response, Message, MessageRole, AgentConfig, StopReason,
    AgentInput, ToolCall, Usage, Result, ResultStatus,
    SubTask, SubTaskStatus, AgentInstance, AgentInstanceStatus,
)
from core.bus import EventBus, Event, EventType
from core.state import StateManager
from core.registry import Registry
from core.interfaces.provider import IProvider
from core.interfaces.memory import IMemory

logger = logging.getLogger(__name__)


# =============================================================================
# JSON Parsing Utils (operations.md §11)
# =============================================================================

def _parse_json_safe(text: str) -> Optional[Any]:
    """
    Safely parse JSON from LLM output.
    Handles markdown code fences, trailing commas, etc.
    """
    if not text:
        return None

    # Strip markdown code fences
    cleaned = re.sub(r"```(?:json)?\s*", "", text)
    cleaned = re.sub(r"```\s*$", "", cleaned)
    cleaned = cleaned.strip()

    # Try direct parse first
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Try removing trailing commas before } or ]
    no_trailing = re.sub(r",\s*([}\]])", r"\1", cleaned)
    try:
        return json.loads(no_trailing)
    except json.JSONDecodeError:
        pass

    # Try extracting first JSON object or array
    for pattern in [r'\{[^{}]*\}', r'\[[^\[\]]*\]']:
        match = re.search(pattern, cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                continue

    return None


def _parse_subtasks(text: str) -> List[SubTask]:
    """
    Parse LLM output into SubTask objects.
    Expected format is a JSON array of objects with keys:
    subtask, focus, tools_needed.
    """
    parsed = _parse_json_safe(text)
    if parsed is None:
        return []
    if isinstance(parsed, dict) and "subtasks" in parsed:
        parsed = parsed["subtasks"]
    if not isinstance(parsed, list):
        return []
    return [SubTask.from_dict(item, idx) for idx, item in enumerate(parsed)]


def resolve_model(runtime_params: dict, blueprint: dict,
                  agent_config: dict, provider_config: dict) -> str:
    """Resolve model name using precedence chain (operations.md §15)."""
    return (
        runtime_params.get("model")
        or blueprint.get("model")
        or agent_config.get("model")
        or provider_config.get("model")
        or "claude-sonnet-4-20250514"
    )


# =============================================================================
# Checkpoint Transport (operations.md §13)
# =============================================================================

class HumanResponse:
    """Response from human at a checkpoint."""
    def __init__(self, approved: bool, feedback: Optional[str] = None):
        self.approved = approved
        self.feedback = feedback


class CheckpointTransport(ABC):
    """How to present checkpoints to humans and receive responses."""

    @abstractmethod
    async def prompt_human(self, task_id: str, description: str,
                           metadata: dict) -> HumanResponse:
        pass


class StdinTransport(CheckpointTransport):
    """CLI-based: prompts via stdin (default for local development)."""

    async def prompt_human(self, task_id: str, description: str,
                           metadata: dict) -> HumanResponse:
        print(f"\n⏸️  CHECKPOINT: {description}")
        print(f"   Task: {task_id}")
        response = await asyncio.to_thread(input, "Approve? [y/N]: ")
        approved = response.strip().lower() in ("y", "yes")
        feedback = None
        if not approved:
            feedback = await asyncio.to_thread(input, "Feedback (optional): ")
        return HumanResponse(approved=approved, feedback=feedback or None)


# =============================================================================
# Execution Strategies (operations.md §12, §1)
# =============================================================================

class ExecutionStrategy(ABC):
    """
    Base strategy for each scaling level.

    NOTE: Strategies MUST call self.engine.record_tool_call(tc) for every
    ToolCall the LLM emits during execution.
    """

    def __init__(self, engine: 'Engine', provider: IProvider,
                 registry: Registry, config: dict):
        self.engine = engine
        self.provider = provider
        self.registry = registry
        self.config = config

    @abstractmethod
    async def execute(self, user_message: str, context: Context) -> Response:
        pass

    async def _run_tool(self, tool_call: ToolCall, context: Context) -> Result:
        """Execute a tool call and return the result."""
        tool = self.registry.tools.get(tool_call.name)
        if tool is None:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"Unknown tool: {tool_call.name}",
                error_type="ToolNotFoundError",
            )
        try:
            result = await tool.execute(context, tool_call.arguments)
            return result
        except Exception as e:
            logger.error(f"Tool '{tool_call.name}' failed: {e}")
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=str(e),
                error_type=type(e).__name__,
            )

    def _get_tool_schemas(self) -> List[dict]:
        """Get MCP-compatible tool schemas for provider."""
        return [tool.to_schema() for tool in self.registry.tools.values()]


class SingleAgentStrategy(ExecutionStrategy):
    """
    Level 1: Single agent with agentic loop.
    One LLM + tools, iterates until end_turn or max_turns.
    """

    async def execute(self, user_message: str, context: Context) -> Response:
        max_turns = self.config.get("max_turns", 10)
        tool_schemas = self._get_tool_schemas()

        for turn in range(max_turns):
            context.current_turn = turn

            response = await self.provider.chat(
                messages=context.messages,
                tools=tool_schemas if tool_schemas else None,
            )

            # Record any tool calls
            for tc in response.tool_calls:
                self.engine.record_tool_call(tc)

            if not response.has_tool_calls:
                # Model is done
                return response

            # Execute tool calls
            assistant_msg = Message(
                role=MessageRole.ASSISTANT,
                content=response.content,
                tool_calls=response.tool_calls,
            )
            context.messages.append(assistant_msg)

            tool_results = []
            for tc in response.tool_calls:
                await self.engine.bus.publish(Event(
                    type=EventType.TOOL_CALLED,
                    payload={"tool": tc.name, "args": tc.arguments},
                    task_id=context.task_id,
                ))

                result = await self._run_tool(tc, context)
                tool_result = result.to_tool_result(tc.id)
                tool_results.append(tool_result)

                event_type = EventType.TOOL_COMPLETED if result.status == ResultStatus.SUCCESS else EventType.TOOL_FAILED
                await self.engine.bus.publish(Event(
                    type=event_type,
                    payload={"tool": tc.name, "result_status": result.status.value},
                    task_id=context.task_id,
                ))

            # Add results to conversation
            tool_msg = Message(
                role=MessageRole.TOOL,
                tool_results=tool_results,
            )
            context.messages.append(tool_msg)

        # If we hit max_turns, return the last response
        return response


class RouterStrategy(ExecutionStrategy):
    """
    Level 2: Router + specialized agents.
    Uses LLM classifier to route to the best provider/model.
    """

    async def execute(self, user_message: str, context: Context) -> Response:
        router_config = self.config.get("router", {})
        categories = router_config.get("categories", [
            {"name": "coding", "description": "Programming and code tasks"},
            {"name": "research", "description": "Information lookup and analysis"},
            {"name": "creative", "description": "Creative writing and brainstorming"},
            {"name": "general", "description": "General conversation"},
        ])
        confidence_threshold = router_config.get("confidence_threshold", 0.7)

        # Step 1: Classify the request
        classify_prompt = self._build_classify_prompt(user_message, categories)
        classify_messages = [
            Message(role=MessageRole.SYSTEM, content="You are a request classifier. Respond with JSON only."),
            Message(role=MessageRole.USER, content=classify_prompt),
        ]

        classify_response = await self.provider.chat(
            messages=classify_messages,
            temperature=0.0,
            max_tokens=256,
        )

        classification = _parse_json_safe(classify_response.content or "")

        # Step 2: Route based on classification
        if classification and classification.get("confidence", 0) >= confidence_threshold:
            category = classification.get("category", "general")
            # Look for a category-specific provider/model override
            category_config = router_config.get("category_overrides", {}).get(category, {})
            provider_name = category_config.get("provider", self.provider.name)
            target_provider = self.registry.providers.get(provider_name, self.provider)
        else:
            target_provider = self.provider

        # Step 3: Execute with the routed provider using Level 1 strategy
        single = SingleAgentStrategy(self.engine, target_provider, self.registry, self.config)
        return await single.execute(user_message, context)

    def _build_classify_prompt(self, message: str, categories: List[dict]) -> str:
        cat_list = "\n".join(f"- {c['name']}: {c['description']}" for c in categories)
        return (
            f"Classify this request into one of these categories:\n{cat_list}\n\n"
            f"Request: {message}\n\n"
            f"Respond with JSON: {{\"category\": \"...\", \"confidence\": 0.0-1.0}}"
        )


class OrchestratorStrategy(ExecutionStrategy):
    """
    Level 3: Orchestrator + parallel workers.
    Decomposes tasks into subtasks, runs them in parallel.
    """

    async def execute(self, user_message: str, context: Context) -> Response:
        # Step 1: Decompose task into subtasks
        decompose_prompt = (
            f"Break this task into independent subtasks that can be worked on in parallel.\n\n"
            f"Task: {user_message}\n\n"
            f"Available tools: {', '.join(self.registry.tools.keys())}\n\n"
            f"Respond with JSON array:\n"
            f'[{{"subtask": "description", "focus": "area", "tools_needed": ["tool1"]}}]'
        )

        decompose_messages = [
            Message(role=MessageRole.SYSTEM, content="You are a task decomposition expert. Respond with JSON only."),
            Message(role=MessageRole.USER, content=decompose_prompt),
        ]

        decompose_response = await self.provider.chat(
            messages=decompose_messages,
            temperature=0.0,
            max_tokens=1024,
        )

        subtasks = _parse_subtasks(decompose_response.content or "")
        if not subtasks:
            # Fallback to single agent if decomposition fails
            logger.warning("Task decomposition failed; falling back to Level 1")
            single = SingleAgentStrategy(self.engine, self.provider, self.registry, self.config)
            return await single.execute(user_message, context)

        # Step 2: Run subtasks in parallel
        async def run_worker(subtask: SubTask) -> SubTask:
            subtask.status = SubTaskStatus.RUNNING
            subtask.worker_id = f"worker-{uuid.uuid4().hex[:8]}"

            await self.engine.bus.publish(Event(
                type=EventType.WORKER_SPAWNED,
                payload={"subtask_id": subtask.id, "description": subtask.description},
                task_id=context.task_id,
            ))

            worker_context = Context(
                agent_id=subtask.worker_id,
                config=context.config,
                messages=[
                    Message(role=MessageRole.SYSTEM, content="You are a focused research worker. Complete only your assigned subtask."),
                    Message(role=MessageRole.USER, content=f"Subtask: {subtask.description}\nFocus: {subtask.focus}"),
                ],
                current_turn=0,
                task_id=context.task_id,
                memory=context.memory,
                bus=context.bus,
            )

            single = SingleAgentStrategy(self.engine, self.provider, self.registry, self.config)
            try:
                response = await single.execute(subtask.description, worker_context)
                subtask.result = Result(status=ResultStatus.SUCCESS, data=response.content)
                subtask.status = SubTaskStatus.COMPLETED
            except Exception as e:
                subtask.result = Result(
                    status=ResultStatus.ERROR, data=None,
                    error_message=str(e), error_type=type(e).__name__,
                )
                subtask.status = SubTaskStatus.FAILED

            await self.engine.bus.publish(Event(
                type=EventType.WORKER_COMPLETED,
                payload={"subtask_id": subtask.id, "status": subtask.status.value},
                task_id=context.task_id,
            ))
            return subtask

        completed = await asyncio.gather(*[run_worker(st) for st in subtasks])

        # Step 3: Synthesize results
        results_text = "\n\n---\n\n".join(
            f"### Subtask: {st.description}\n{st.result.data if st.result else 'No result'}"
            for st in completed
        )

        synthesis_messages = [
            Message(role=MessageRole.SYSTEM, content="You are a synthesis expert. Combine the worker results into a coherent final answer."),
            Message(role=MessageRole.USER, content=f"Original request: {user_message}\n\nWorker results:\n{results_text}\n\nSynthesize into a final answer."),
        ]

        final_response = await self.provider.chat(messages=synthesis_messages)
        return final_response


class ProductionStrategy(ExecutionStrategy):
    """
    Level 4: Full production mode.
    Level 3 + cost tracking, rate limiting, checkpoints, observability.
    """

    async def execute(self, user_message: str, context: Context) -> Response:
        # Check checkpoint conditions before execution
        checkpoint_config = self.config.get("checkpoints", {})
        if checkpoint_config.get("enabled", False):
            transport = self.engine.checkpoint_transport
            if transport:
                # Check cost threshold
                max_cost = checkpoint_config.get("cost_threshold_usd", 1.0)
                if self.engine.session_cost_usd > max_cost:
                    human_resp = await transport.prompt_human(
                        task_id=context.task_id,
                        description=f"Session cost ${self.engine.session_cost_usd:.2f} exceeds threshold ${max_cost:.2f}",
                        metadata={"current_cost": self.engine.session_cost_usd},
                    )
                    if not human_resp.approved:
                        return Response(
                            content=f"⏸️ Execution paused by human. Feedback: {human_resp.feedback}",
                            tool_calls=[], stop_reason=StopReason.END_TURN,
                            usage=Usage(0, 0, 0), model=self.provider.model,
                        )

        # Delegate to Level 3 orchestrator
        orchestrator = OrchestratorStrategy(self.engine, self.provider, self.registry, self.config)
        response = await orchestrator.execute(user_message, context)

        # Track cost
        if response.usage:
            cost = self.engine._calculate_cost(response.usage, response.model)
            self.engine.session_cost_usd += cost

        return response


# =============================================================================
# Engine (operations.md §12)
# =============================================================================

class Engine:
    """
    Main engine. Selects strategy based on config scaling_level.
    Owns StateManager, AgentFactory, EventBus, and IMemory.
    """

    STRATEGIES: Dict[int, type] = {
        1: SingleAgentStrategy,
        2: RouterStrategy,
        3: OrchestratorStrategy,
        4: ProductionStrategy,
    }

    def __init__(
        self,
        config: dict,
        memory: IMemory,
        bus: EventBus,
        registry: Registry,
        state_manager: StateManager,
        agent_factory: Any = None,
        checkpoint_transport: Optional[CheckpointTransport] = None,
    ):
        self.config = config
        self.memory = memory
        self.bus = bus
        self.registry = registry
        self.state_manager = state_manager
        self.agent_factory = agent_factory
        self.checkpoint_transport = checkpoint_transport or StdinTransport()

        # Cost tracking
        self.session_cost_usd: float = 0.0
        self._pricing: dict = {}
        self._all_tool_calls: List[ToolCall] = []

        # Strategy selection
        level = config.get("scaling_level", 1)
        strategy_cls = self.STRATEGIES.get(level, SingleAgentStrategy)

        # Get default provider
        default_provider_name = config.get("default_provider", "claude")
        provider = registry.providers.get(default_provider_name)
        if provider is None and registry.providers:
            provider = next(iter(registry.providers.values()))
        if provider is None:
            raise ValueError(f"No provider available. Requested: {default_provider_name}")

        self.strategy = strategy_cls(self, provider, registry, config)

    async def start(self) -> None:
        """
        Async initialization — MUST be called after __init__() and before run_full().
        """
        await self.memory.initialize()

        # Load pricing config if exists
        pricing_path = Path(self.config.get("pricing_config", "config/pricing.yaml"))
        if pricing_path.exists():
            with open(pricing_path) as f:
                self._pricing = yaml.safe_load(f) or {}

        await self.bus.publish(Event(
            type=EventType.AGENT_STARTED,
            payload={"scaling_level": self.config.get("scaling_level", 1)},
        ))

    def record_tool_call(self, tc: ToolCall) -> None:
        """Record a tool call for metadata tracking."""
        self._all_tool_calls.append(tc)

    def _build_context(self, agent_input: AgentInput, task_id: str,
                       session_id: str) -> Context:
        """Construct Context from AgentInput."""
        return Context(
            agent_id=session_id,
            config=AgentConfig(
                scaling_level=self.config.get("scaling_level", 1),
                provider=self.config.get("default_provider", "claude"),
                model=self.config.get("model", "claude-sonnet-4-20250514"),
                debug=self.config.get("debug", False),
            ),
            messages=[Message(role=MessageRole.USER, content=agent_input.message)],
            current_turn=0,
            task_id=task_id,
            memory=self.memory,
            bus=self.bus,
        )

    def _match_skill(self, user_message: str) -> Optional[Any]:
        """
        Check if any registered skill's triggers match the user message.
        Uses simple substring matching (case-insensitive).
        Returns the first matching skill, or None.
        """
        msg_lower = user_message.lower()
        for skill in self.registry.skills.values():
            for trigger in skill.triggers:
                if trigger.lower() in msg_lower:
                    return skill
        return None

    def _calculate_cost(self, usage: Usage, model: str) -> float:
        """Calculate USD cost from token usage and pricing config."""
        model_pricing = self._pricing.get(model, {})
        prompt_cost = (usage.prompt_tokens / 1_000_000) * model_pricing.get("input_per_million", 0)
        completion_cost = (usage.completion_tokens / 1_000_000) * model_pricing.get("output_per_million", 0)
        return prompt_cost + completion_cost

    def _build_output(self, response: Response, context: Context,
                      start_time: float) -> dict:
        """Build AgentOutput dict from response."""
        duration_ms = int((time.time() - start_time) * 1000)
        return {
            "content": response.content,
            "metadata": {
                "model": response.model,
                "usage": {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                },
                "stop_reason": response.stop_reason.value,
                "duration_ms": duration_ms,
                "tools_called": [tc.name for tc in self._all_tool_calls],
                "cost_usd": self.session_cost_usd,
            },
            "debug": {
                "task_id": context.task_id,
                "scaling_level": context.config.scaling_level,
                "tool_calls": [
                    {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                    for tc in self._all_tool_calls
                ],
                "turns": context.current_turn,
            },
        }

    async def run_full(self, agent_input: AgentInput,
                       session_id: Optional[str] = None) -> dict:
        """
        High-level entry point called by main.py.
        Creates Context, runs strategy, builds output dict.
        """
        self._all_tool_calls = []
        task_id = f"task-{uuid.uuid4().hex[:8]}"
        if session_id is None:
            session_id = f"session-{uuid.uuid4().hex[:8]}"

        # Reuse existing session or create new one
        existing = await self.state_manager.get_session(session_id)
        if existing:
            instance = existing
        else:
            if self.agent_factory:
                blueprint_name = self.config.get("blueprint", "research_agent")
                instance = self.agent_factory.create(blueprint_name, session_id)
                await self.state_manager.create_session(instance)

        context = self._build_context(agent_input, task_id, session_id)
        start_time = time.time()

        await self.bus.publish(Event(
            type=EventType.TASK_STARTED,
            payload={"message": agent_input.message},
            task_id=task_id,
        ))

        try:
            # Skill matching (operations.md §18)
            skill = self._match_skill(agent_input.message)
            if skill:
                result = await skill.execute(context, {"message": agent_input.message})
                response = Response(
                    content=result.data if isinstance(result.data, str) else json.dumps(result.data),
                    tool_calls=[],
                    stop_reason=StopReason.END_TURN,
                    usage=Usage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
                    model=self.config.get("model", "unknown"),
                )
                logger.info("Skill '%s' handled request", skill.name)
            else:
                response = await self.strategy.execute(agent_input.message, context)

            # Track cost
            if response.usage:
                cost = self._calculate_cost(response.usage, response.model)
                self.session_cost_usd += cost

            await self.bus.publish(Event(
                type=EventType.TASK_COMPLETED,
                payload={"task_id": task_id},
                task_id=task_id,
            ))

        except Exception as e:
            await self.bus.publish(Event(
                type=EventType.TASK_FAILED,
                payload={"error": str(e)},
                task_id=task_id,
            ))
            raise

        return self._build_output(response, context, start_time)

    async def shutdown(self) -> None:
        """Graceful shutdown: save state, cleanup extensions, clear bus."""
        await self.state_manager.cleanup()
        await self.memory.cleanup()
        for ext in (
            list(self.registry.providers.values())
            + list(self.registry.tools.values())
            + list(self.registry.skills.values())
        ):
            await ext.cleanup()
        self.bus.clear()

        await self.bus.publish(Event(
            type=EventType.AGENT_STOPPED,
            payload={},
        ))

    def _validate_blueprint(self, blueprint: dict) -> None:
        """Ensure all blueprint-referenced tools/skills are registered."""
        missing_tools = [
            t for t in blueprint.get("tools", [])
            if t not in self.registry.tools
        ]
        missing_skills = [
            s for s in blueprint.get("skills", [])
            if s not in self.registry.skills
        ]
        if missing_tools or missing_skills:
            raise ValueError(
                f"Blueprint '{blueprint.get('name')}' references disabled/missing extensions: "
                f"tools={missing_tools}, skills={missing_skills}. "
                f"Enable them in config/extensions.yaml or remove from blueprint."
            )
