"""
Research Skill — Multi-step research workflow.

Orchestrates web_search, doc_parser, and vector_store to produce
comprehensive research reports.
"""

import json
import logging
from typing import List, Dict

from core.types import Context, Result, ResultStatus
from core.interfaces.skill import ISkill

logger = logging.getLogger(__name__)


class ResearchSkill(ISkill):
    """
    Multi-step research workflow:
    1. Search the web for relevant sources
    2. Parse any provided documents
    3. Store findings in vector memory
    4. Synthesize into a structured report
    """

    @property
    def name(self) -> str:
        return "research"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def triggers(self) -> List[str]:
        return [
            "research",
            "find information about",
            "look up",
            "investigate",
            "write a report on",
        ]

    @property
    def required_tools(self) -> List[str]:
        return ["web_search", "doc_parser", "vector_store"]

    async def initialize(self, config: dict) -> None:
        await super().initialize(config)
        self._max_sources = config.get("max_sources", 5)

    async def execute(self, context: Context, params: dict) -> Result:
        """Execute the research workflow."""
        message = params.get("message", "")
        findings: List[dict] = []

        # Step 1: Web search
        try:
            web_search = self.get_tool("web_search")
            search_result = await web_search.execute(
                context,
                {"query": message, "num_results": self._max_sources},
            )
            if search_result.status == ResultStatus.SUCCESS and search_result.data:
                findings.extend(search_result.data)
                logger.info(f"Research: found {len(search_result.data)} web sources")
        except Exception as e:
            logger.warning(f"Research web search failed: {e}")

        # Step 2: Store findings in vector memory for retrieval
        try:
            vector_store = self.get_tool("vector_store")
            for finding in findings:
                await vector_store.execute(context, {
                    "action": "store",
                    "content": f"{finding.get('title', '')}: {finding.get('snippet', '')}",
                    "metadata": {
                        "source": finding.get("url", "unknown"),
                        "type": "web_search_result",
                    },
                    "collection": "research",
                })
        except Exception as e:
            logger.warning(f"Research vector store failed: {e}")

        # Step 3: Process any attached files
        files = params.get("files", [])
        if context and hasattr(context, 'shared_state'):
            files.extend(context.shared_state.get("files", []))

        for file_path in files:
            try:
                doc_parser = self.get_tool("doc_parser")
                parse_result = await doc_parser.execute(
                    context,
                    {"file_path": file_path, "chunk": True},
                )
                if parse_result.status == ResultStatus.SUCCESS:
                    doc_data = parse_result.data
                    findings.append({
                        "title": file_path,
                        "snippet": doc_data.get("text", "")[:500],
                        "url": f"file://{file_path}",
                    })
            except Exception as e:
                logger.warning(f"Research doc parse failed for {file_path}: {e}")

        # Step 4: Build report
        if not findings:
            return Result(
                status=ResultStatus.PARTIAL,
                data="No sources found for this research query. Try rephrasing.",
            )

        report_sections = []
        report_sections.append(f"# Research Report: {message}\n")
        report_sections.append(f"**Sources found:** {len(findings)}\n")

        for i, finding in enumerate(findings, 1):
            title = finding.get("title", f"Source {i}")
            snippet = finding.get("snippet", "No preview available")
            url = finding.get("url", "")
            report_sections.append(f"## {i}. {title}")
            if url:
                report_sections.append(f"**Source:** {url}")
            report_sections.append(f"\n{snippet}\n")

        report = "\n".join(report_sections)

        return Result(
            status=ResultStatus.SUCCESS,
            data=report,
        )

    async def cleanup(self) -> None:
        pass

    async def health_check(self) -> bool:
        # Check that all required tools are available
        try:
            for tool_name in self.required_tools:
                self.get_tool(tool_name)
            return True
        except KeyError:
            return False
