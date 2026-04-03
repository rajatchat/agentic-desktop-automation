"""FastAPI server with SSE streaming for the Strands supervisor agent."""

import json
import asyncio
import uuid
import traceback
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from agent import create_supervisor_agent

app = FastAPI(title="Desktop Agent API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store agents and token stats per session
sessions: dict[str, object] = {}
session_stats: dict[str, dict] = {}

# Context window limit (Claude Sonnet 4 = 200K input tokens)
CONTEXT_WINDOW_LIMIT = 200000
COMPACTION_THRESHOLD = 0.75  # Compact when 75% full


@app.post("/sessions")
async def create_session():
    session_id = str(uuid.uuid4())
    sessions[session_id] = create_supervisor_agent()
    session_stats[session_id] = {
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_tokens": 0,
        "request_count": 0,
        "compactions": 0,
    }
    return JSONResponse({"session_id": session_id})


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    sessions.pop(session_id, None)
    session_stats.pop(session_id, None)
    return JSONResponse({"status": "deleted"})


def _compact_context(agent, session_id: str):
    """Compact the agent's conversation history to free up context window space.

    Keeps the system prompt and last few exchanges, summarizes older ones.
    """
    messages = getattr(agent, "messages", None)
    if not messages or len(messages) <= 4:
        return

    # Keep first message (system context) and last 4 messages
    kept = messages[-4:]
    removed_count = len(messages) - 4

    # Build a summary of removed messages
    summary_parts = []
    for msg in messages[:-4]:
        role = msg.get("role", "unknown")
        content = msg.get("content", "")
        if isinstance(content, list):
            text_parts = [c.get("text", "") for c in content if isinstance(c, dict) and "text" in c]
            content = " ".join(text_parts)
        if content:
            summary_parts.append(f"[{role}]: {str(content)[:150]}")

    summary_text = (
        f"[Context compacted: {removed_count} messages summarized]\n"
        + "\n".join(summary_parts[:10])
    )

    # Replace history with summary + recent messages
    agent.messages = [
        {"role": "user", "content": [{"text": summary_text}]},
        {"role": "assistant", "content": [{"text": "Understood, I have the context from our previous conversation."}]},
    ] + kept

    if session_id in session_stats:
        session_stats[session_id]["compactions"] += 1


class StreamingCallback:
    """Callback handler that pushes token chunks to an asyncio queue."""

    def __init__(self, queue: asyncio.Queue, loop: asyncio.AbstractEventLoop):
        self.queue = queue
        self.loop = loop
        self.accumulated = ""

    def __call__(self, **kwargs):
        data = kwargs.get("data", "")
        if data:
            self.accumulated += data
            self.loop.call_soon_threadsafe(
                self.queue.put_nowait,
                {"event": "token", "data": json.dumps({"token": data, "accumulated": self.accumulated})},
            )


async def stream_agent_response(agent, prompt: str, session_id: str) -> AsyncGenerator[dict, None]:
    """Run the agent in a thread and stream token events via SSE."""
    loop = asyncio.get_event_loop()
    queue: asyncio.Queue = asyncio.Queue()
    done_event = asyncio.Event()

    callback = StreamingCallback(queue, loop)

    def run_agent():
        try:
            original_callback = getattr(agent, "callback_handler", None)
            agent.callback_handler = callback

            # Check if context compaction is needed
            stats = session_stats.get(session_id, {})
            if stats.get("total_input_tokens", 0) > CONTEXT_WINDOW_LIMIT * COMPACTION_THRESHOLD:
                _compact_context(agent, session_id)
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {"event": "compaction", "data": json.dumps({"message": "Context window compacted to free space."})},
                )

            result = agent(prompt)
            text = str(result)

            # Extract token usage from the result
            input_tokens = 0
            output_tokens = 0
            try:
                metrics = getattr(result, "metrics", None) or {}
                if hasattr(metrics, "get"):
                    input_tokens = metrics.get("inputTokens", 0) or metrics.get("input_tokens", 0)
                    output_tokens = metrics.get("outputTokens", 0) or metrics.get("output_tokens", 0)
                # Try alternate location
                if not input_tokens:
                    usage = getattr(result, "usage", None)
                    if usage:
                        input_tokens = getattr(usage, "input_tokens", 0) or getattr(usage, "inputTokens", 0)
                        output_tokens = getattr(usage, "output_tokens", 0) or getattr(usage, "outputTokens", 0)
                # Estimate from text if no metrics available
                if not input_tokens:
                    input_tokens = len(prompt) // 4  # rough estimate
                    output_tokens = len(text) // 4
            except Exception:
                input_tokens = len(prompt) // 4
                output_tokens = len(text) // 4

            # Update session stats
            if session_id in session_stats:
                s = session_stats[session_id]
                s["total_input_tokens"] += input_tokens
                s["total_output_tokens"] += output_tokens
                s["total_tokens"] = s["total_input_tokens"] + s["total_output_tokens"]
                s["request_count"] += 1

            usage_data = {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_session_input": session_stats.get(session_id, {}).get("total_input_tokens", 0),
                "total_session_output": session_stats.get(session_id, {}).get("total_output_tokens", 0),
                "total_session_tokens": session_stats.get(session_id, {}).get("total_tokens", 0),
                "request_count": session_stats.get(session_id, {}).get("request_count", 0),
                "compactions": session_stats.get(session_id, {}).get("compactions", 0),
                "context_usage_pct": round(
                    session_stats.get(session_id, {}).get("total_input_tokens", 0) / CONTEXT_WINDOW_LIMIT * 100, 1
                ),
            }

            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"event": "text", "data": json.dumps({"content": text})},
            )
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"event": "usage", "data": json.dumps(usage_data)},
            )
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"event": "done", "data": json.dumps({"status": "complete"})},
            )

            if original_callback is not None:
                agent.callback_handler = original_callback
        except Exception as e:
            tb = traceback.format_exc()
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"event": "error", "data": json.dumps({"error": str(e), "traceback": tb})},
            )
        finally:
            loop.call_soon_threadsafe(done_event.set)

    asyncio.ensure_future(loop.run_in_executor(None, run_agent))

    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=0.5)
            yield item
            if item.get("event") in ("done", "error"):
                break
        except asyncio.TimeoutError:
            if done_event.is_set() and queue.empty():
                break
            yield {"event": "ping", "data": "{}"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/workspace")
async def get_workspace():
    from tools import WORKSPACE_ROOT
    return JSONResponse({"workspace": str(WORKSPACE_ROOT)})


@app.get("/knowledge-bases")
async def get_knowledge_bases():
    from kb import list_knowledge_bases
    try:
        kbs = list_knowledge_bases()
        return JSONResponse({"knowledge_bases": kbs})
    except Exception as e:
        return JSONResponse({"knowledge_bases": [], "error": str(e)}, status_code=500)


@app.get("/stats/{session_id}")
async def get_stats(session_id: str):
    """Get token usage stats for a session."""
    stats = session_stats.get(session_id, {})
    return JSONResponse(stats)


# --- Config endpoints ---

@app.get("/config")
async def get_config():
    """Return the current config.yaml as JSON."""
    import yaml
    from pathlib import Path
    config_path = Path(__file__).parent / "config.yaml"
    try:
        with open(config_path) as f:
            data = yaml.safe_load(f)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.put("/config")
async def update_config(request: Request):
    """Update config.yaml with the provided JSON body. Requires backend restart to take effect."""
    import yaml
    from pathlib import Path
    config_path = Path(__file__).parent / "config.yaml"
    try:
        body = await request.json()
        with open(config_path, "w") as f:
            yaml.dump(body, f, default_flow_style=False, sort_keys=False)
        return JSONResponse({"status": "saved", "message": "Config saved. Restart backend to apply changes."})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/chat/{session_id}")
async def chat(session_id: str, request: Request):
    body = await request.json()
    prompt = body.get("message", "")
    kb_id = body.get("kb_id", "")
    kb_name = body.get("kb_name", "")

    if session_id not in sessions:
        return JSONResponse({"error": "Session not found"}, status_code=404)

    if kb_id:
        prompt = f"[Active Knowledge Base: id={kb_id}, name={kb_name}] {prompt}"

    agent = sessions[session_id]

    async def event_generator():
        async for event in stream_agent_response(agent, prompt, session_id):
            yield event

    return EventSourceResponse(event_generator())


if __name__ == "__main__":
    import uvicorn
    import config as cfg

    uvicorn.run(
        app,
        host=cfg.get("server.host", "0.0.0.0"),
        port=cfg.get("server.port", 8080),
    )
