"""Supervisor agent backed by Bedrock reasoning model with extended thinking."""

import botocore.config
from strands import Agent
from strands.models import BedrockModel
import config as cfg
from tools import (
    read_file, write_file, list_directory, read_image, read_pdf,
    read_docx, read_excel, create_directory, file_info, rename_file,
    query_knowledgebase, web_search, WORKSPACE_ROOT,
)

SYSTEM_PROMPT = f"""You are a powerful desktop automation supervisor agent. \
You can interact with the user's local filesystem and Bedrock Knowledge Bases.

SECURITY RULES:
- All filesystem operations are sandboxed to: {WORKSPACE_ROOT}
- You CANNOT access files outside this workspace.
- For web searches, ask the user for confirmation BEFORE executing.
  Call web_search with confirm='no' first, then confirm='yes' after approval.

Capabilities: read/write files, list dirs, read images/PDF/Word/Excel with vision, \
rename files, query Knowledge Bases, web search (with confirmation).

When a Knowledge Base is selected, use query_knowledgebase to search it. \
Include citations. Format responses well for HTML display."""

TOOLS = [
    read_file, write_file, list_directory, read_image, read_pdf,
    read_docx, read_excel, create_directory, file_info, rename_file,
    query_knowledgebase, web_search,
]


def create_supervisor_agent() -> Agent:
    """Create and return the supervisor agent with Bedrock reasoning model."""
    model = BedrockModel(
        model_id=cfg.get("models.reasoning_model_id"),
        region_name=cfg.get("aws.region"),
        streaming=True,
        max_tokens=cfg.get("agent.max_tokens", 32768),
        boto_client_config=botocore.config.Config(
            read_timeout=cfg.get("agent.read_timeout", 120),
            connect_timeout=cfg.get("agent.connect_timeout", 10),
            retries={"max_attempts": cfg.get("agent.max_retries", 2), "mode": "adaptive"},
        ),
        additional_request_fields={
            "anthropic_beta": ["interleaved-thinking-2025-05-14"],
            "thinking": {"type": "enabled", "budget_tokens": cfg.get("agent.thinking_budget_tokens", 10000)},
        },
    )
    return Agent(model=model, tools=TOOLS, system_prompt=SYSTEM_PROMPT)
