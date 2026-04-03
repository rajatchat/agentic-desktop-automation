"""Bedrock Knowledge Base integration — list and query KBs."""

import json
import boto3
import config as cfg

REGION = cfg.get("aws.region", "ap-south-1")
KB_MODEL_ARN = cfg.get("models.kb_model_arn", "")

_agent_client = None
_runtime_client = None


def _get_agent_client():
    global _agent_client
    if _agent_client is None:
        _agent_client = boto3.client("bedrock-agent", region_name=REGION)
    return _agent_client


def _get_runtime_client():
    global _runtime_client
    if _runtime_client is None:
        _runtime_client = boto3.client("bedrock-agent-runtime", region_name=REGION)
    return _runtime_client


def list_knowledge_bases() -> list[dict]:
    """List all Bedrock Knowledge Bases in the account."""
    client = _get_agent_client()
    kbs = []
    paginator = client.get_paginator("list_knowledge_bases")
    for page in paginator.paginate():
        for kb in page.get("knowledgeBaseSummaries", []):
            kbs.append({
                "id": kb["knowledgeBaseId"],
                "name": kb.get("name", ""),
                "description": kb.get("description", ""),
                "status": kb.get("status", ""),
            })
    return kbs


def query_knowledge_base(kb_id: str, query: str, max_results: int = 5) -> dict:
    """Query a Bedrock Knowledge Base using RetrieveAndGenerate."""
    client = _get_runtime_client()
    try:
        response = client.retrieve_and_generate(
            input={"text": query},
            retrieveAndGenerateConfiguration={
                "type": "KNOWLEDGE_BASE",
                "knowledgeBaseConfiguration": {
                    "knowledgeBaseId": kb_id,
                    "modelArn": KB_MODEL_ARN,
                },
            },
        )
        output_text = response.get("output", {}).get("text", "")
        citations = []
        for citation in response.get("citations", []):
            for ref in citation.get("retrievedReferences", []):
                loc = ref.get("location", {})
                citations.append({
                    "text": ref.get("content", {}).get("text", "")[:300],
                    "location": loc.get("s3Location", {}).get("uri", "")
                        or loc.get("webLocation", {}).get("url", "")
                        or str(loc),
                })
        return {"answer": output_text, "citations": citations}
    except Exception as e:
        return {"answer": "", "error": str(e), "citations": []}


def retrieve_from_kb(kb_id: str, query: str, max_results: int = 5) -> list[dict]:
    """Retrieve relevant chunks from a Knowledge Base (retrieve only, no generation)."""
    client = _get_runtime_client()
    try:
        response = client.retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={"text": query},
            retrievalConfiguration={
                "vectorSearchConfiguration": {"numberOfResults": max_results}
            },
        )
        results = []
        for r in response.get("retrievalResults", []):
            loc = r.get("location", {})
            results.append({
                "text": r.get("content", {}).get("text", ""),
                "score": r.get("score", 0),
                "location": loc.get("s3Location", {}).get("uri", "")
                    or loc.get("webLocation", {}).get("url", "")
                    or str(loc),
            })
        return results
    except Exception as e:
        return [{"text": f"Error: {e}", "score": 0, "location": ""}]
