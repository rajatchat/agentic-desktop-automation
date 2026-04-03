"""Custom local filesystem and document tools for the supervisor agent."""

import os
import io
import json
import base64
from pathlib import Path
from strands import tool

import boto3
import config as cfg

# --- Sandbox configuration ---
WORKSPACE_ROOT = Path(
    os.environ.get("AGENT_WORKSPACE", os.path.expanduser(cfg.get("workspace.root", "~/agent-workspace")))
).resolve()
WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)


def _safe_path(file_path: str) -> Path:
    """Resolve a path and ensure it stays within the sandbox workspace.

    Raises PermissionError if the resolved path escapes the workspace.
    """
    # Allow both absolute and relative paths — resolve relative to workspace
    p = Path(file_path).expanduser()
    if not p.is_absolute():
        p = WORKSPACE_ROOT / p
    resolved = p.resolve()
    if not (resolved == WORKSPACE_ROOT or str(resolved).startswith(str(WORKSPACE_ROOT) + os.sep)):
        raise PermissionError(
            f"Access denied: '{file_path}' resolves to '{resolved}' which is outside "
            f"the allowed workspace '{WORKSPACE_ROOT}'"
        )
    return resolved

# Shared Bedrock client for vision tasks
_bedrock_client = None

VISION_MODEL_ID = cfg.get("models.vision_model_id", "apac.anthropic.claude-sonnet-4-20250514-v1:0")
VISION_REGION = cfg.get("aws.region", "ap-south-1")


def _get_bedrock_client():
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client("bedrock-runtime", region_name=VISION_REGION)
    return _bedrock_client


def _describe_image_bytes(image_bytes: bytes, media_type: str, prompt: str) -> str:
    """Send an image to Claude vision and get a text description."""
    client = _get_bedrock_client()
    b64 = base64.b64encode(image_bytes).decode("ascii")
    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 4096,
        "messages": [{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": media_type, "data": b64},
                },
                {"type": "text", "text": prompt},
            ],
        }],
    })
    resp = client.invoke_model(modelId=VISION_MODEL_ID, body=body)
    result = json.loads(resp["body"].read())
    return result["content"][0]["text"]


@tool
def read_file(file_path: str) -> str:
    """Read the contents of a text file from the local filesystem.

    Args:
        file_path: Absolute or relative path to the file to read.
    """
    try:
        path = _safe_path(file_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: File not found: {path}"
    if not path.is_file():
        return f"Error: Not a file: {path}"
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except PermissionError as e:
        return f"Access denied: {e}"
    except Exception as e:
        return f"Error reading file: {e}"


@tool
def write_file(file_path: str, content: str) -> str:
    """Write content to a file on the local filesystem. Creates parent directories if needed.

    Args:
        file_path: Absolute or relative path to the file to write.
        content: The text content to write into the file.
    """
    try:
        path = _safe_path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"Successfully wrote {len(content)} characters to {path}"
    except PermissionError as e:
        return f"Access denied: {e}"
    except Exception as e:
        return f"Error writing file: {e}"


@tool
def list_directory(dir_path: str) -> str:
    """List files and directories at the given path.

    Args:
        dir_path: Absolute or relative path to the directory to list.
    """
    try:
        path = _safe_path(dir_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: Directory not found: {path}"
    if not path.is_dir():
        return f"Error: Not a directory: {path}"
    try:
        entries = []
        for entry in sorted(path.iterdir()):
            kind = "dir" if entry.is_dir() else "file"
            size = entry.stat().st_size if entry.is_file() else 0
            entries.append({"name": entry.name, "type": kind, "size": size})
        return json.dumps(entries, indent=2)
    except Exception as e:
        return f"Error listing directory: {e}"


@tool
def read_image(file_path: str, prompt: str = "") -> str:
    """Read an image file and use Claude vision to describe its contents.
    Supports PNG, JPG, JPEG, GIF, BMP, WEBP formats.

    Args:
        file_path: Absolute or relative path to the image file.
        prompt: Optional prompt for what to focus on. Defaults to a general description.
    """
    try:
        path = _safe_path(file_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: File not found: {path}"
    try:
        from PIL import Image

        img = Image.open(path)
        meta = f"Image: {path.name} ({img.format}, {img.width}x{img.height}, {img.mode})"

        suffix = path.suffix.lower()
        media_map = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp",
        }
        media_type = media_map.get(suffix, "image/png")
        image_bytes = path.read_bytes()

        ask = prompt if prompt else "Describe this image in detail. Include any text, diagrams, UI elements, or notable content you see."
        description = _describe_image_bytes(image_bytes, media_type, ask)
        return f"{meta}\n\n{description}"
    except Exception as e:
        return f"Error reading image: {e}"


@tool
def read_pdf(file_path: str, prompt: str = "") -> str:
    """Read a PDF file by extracting text and using Claude vision on each page for visual content.

    Args:
        file_path: Absolute or relative path to the PDF file.
        prompt: Optional prompt for what to focus on in visual analysis.
    """
    try:
        path = _safe_path(file_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: File not found: {path}"
    try:
        from PyPDF2 import PdfReader
        from PIL import Image

        reader = PdfReader(str(path))
        pages = []
        ask = prompt if prompt else "Describe the content of this PDF page in detail. Extract all text, tables, figures, and any visual elements."

        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            page_result = f"--- Page {i + 1} ---\n"

            if text.strip():
                page_result += f"[Extracted Text]\n{text}\n"

            # Try to extract images from the page for vision analysis
            if hasattr(page, "images") and page.images:
                for img_idx, img in enumerate(page.images):
                    try:
                        description = _describe_image_bytes(img.data, "image/png", ask)
                        page_result += f"\n[Visual Content - Image {img_idx + 1}]\n{description}\n"
                    except Exception:
                        pass
            elif not text.strip():
                page_result += "[No extractable text on this page]\n"

            pages.append(page_result)

        return "\n".join(pages)
    except Exception as e:
        return f"Error reading PDF: {e}"


@tool
def read_docx(file_path: str, prompt: str = "") -> str:
    """Read a Microsoft Word (.docx) document, extract text and use Claude vision on embedded images.

    Args:
        file_path: Absolute or relative path to the .docx file.
        prompt: Optional prompt for what to focus on in image analysis.
    """
    try:
        path = _safe_path(file_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: File not found: {path}"
    try:
        from docx import Document

        doc = Document(str(path))
        result_parts = []

        # Extract text
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        if paragraphs:
            result_parts.append("[Document Text]\n" + "\n".join(paragraphs))

        # Extract and analyze embedded images
        ask = prompt if prompt else "Describe this image from a Word document in detail. Include any text, diagrams, charts, or visual elements."
        img_count = 0
        for rel in doc.part.rels.values():
            if "image" in rel.reltype:
                try:
                    img_data = rel.target_part.blob
                    content_type = rel.target_part.content_type or "image/png"
                    description = _describe_image_bytes(img_data, content_type, ask)
                    img_count += 1
                    result_parts.append(f"\n[Embedded Image {img_count}]\n{description}")
                except Exception:
                    pass

        return "\n".join(result_parts) if result_parts else "Document is empty."
    except Exception as e:
        return f"Error reading docx: {e}"


@tool
def read_excel(file_path: str, sheet_name: str = "", prompt: str = "") -> str:
    """Read a Microsoft Excel (.xlsx) file, extract data as JSON, and use Claude vision on any embedded charts/images.

    Args:
        file_path: Absolute or relative path to the .xlsx file.
        sheet_name: Optional sheet name to read. If empty, reads the first sheet.
        prompt: Optional prompt for what to focus on in visual analysis of charts.
    """
    try:
        path = _safe_path(file_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: File not found: {path}"
    try:
        from openpyxl import load_workbook

        wb = load_workbook(str(path), data_only=True)
        target = sheet_name if sheet_name else wb.sheetnames[0]
        ws = wb[target]

        result_parts = []

        # Extract cell data
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append([str(c) if c is not None else "" for c in row])
        result_parts.append(json.dumps({"sheet": target, "total_rows": len(rows), "rows": rows[:500]}, indent=2))

        # Extract and analyze embedded images/charts
        ask = prompt if prompt else "Describe this chart or image from an Excel spreadsheet. Include data trends, labels, axes, and any key insights."
        if hasattr(ws, "_images") and ws._images:
            for img_idx, img in enumerate(ws._images):
                try:
                    img_data = img._data()
                    description = _describe_image_bytes(img_data, "image/png", ask)
                    result_parts.append(f"\n[Embedded Chart/Image {img_idx + 1}]\n{description}")
                except Exception:
                    pass

        wb.close()
        return "\n".join(result_parts)
    except Exception as e:
        return f"Error reading Excel: {e}"


@tool
def create_directory(dir_path: str) -> str:
    """Create a directory and any necessary parent directories.

    Args:
        dir_path: Absolute or relative path of the directory to create.
    """
    try:
        path = _safe_path(dir_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        return f"Directory created: {path}"
    except Exception as e:
        return f"Error creating directory: {e}"


@tool
def file_info(file_path: str) -> str:
    """Get metadata about a file including size, modification time, and type.

    Args:
        file_path: Absolute or relative path to the file.
    """
    try:
        path = _safe_path(file_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not path.exists():
        return f"Error: Path not found: {path}"
    try:
        stat = path.stat()
        info = {
            "path": str(path),
            "is_file": path.is_file(),
            "is_dir": path.is_dir(),
            "size_bytes": stat.st_size,
            "modified": stat.st_mtime,
            "suffix": path.suffix,
        }
        return json.dumps(info, indent=2)
    except Exception as e:
        return f"Error getting file info: {e}"

@tool
def rename_file(old_path: str, new_path: str) -> str:
    """Rename or move a file or directory from old_path to new_path.

    Args:
        old_path: Current absolute or relative path of the file or directory.
        new_path: New absolute or relative path (including the new name).
    """
    try:
        src = _safe_path(old_path)
        dst = _safe_path(new_path)
    except PermissionError as e:
        return f"Access denied: {e}"
    if not src.exists():
        return f"Error: Source not found: {src}"
    if dst.exists():
        return f"Error: Destination already exists: {dst}"
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return f"Renamed: {src} → {dst}"
    except Exception as e:
        return f"Error renaming: {e}"


@tool
def query_knowledgebase(knowledge_base_id: str, query: str) -> str:
    """Query a Bedrock Knowledge Base to get an AI-generated answer with citations.

    Args:
        knowledge_base_id: The ID of the Bedrock Knowledge Base to query.
        query: The question or search query to send to the Knowledge Base.
    """
    from kb import query_knowledge_base
    try:
        result = query_knowledge_base(knowledge_base_id, query)
        if result.get("error"):
            return f"Error querying KB: {result['error']}"
        parts = [result["answer"]]
        if result["citations"]:
            parts.append("\n\nSources:")
            for i, c in enumerate(result["citations"], 1):
                parts.append(f"  [{i}] {c['location']}")
                if c["text"]:
                    parts.append(f"      {c['text'][:200]}")
        return "\n".join(parts)
    except Exception as e:
        return f"Error querying knowledge base: {e}"



@tool
def web_search(query: str, confirm: str = "no") -> str:
    """Search the web for information. IMPORTANT: You must first ask the user for
    confirmation before calling this tool. Set confirm='yes' only after the user
    has explicitly approved the web search.

    Args:
        query: The search query string.
        confirm: Must be 'yes' to proceed. If 'no', returns a confirmation request message.
    """
    if confirm.lower() != "yes":
        return (
            f"[CONFIRMATION REQUIRED] I'd like to search the web for: \"{query}\"\n"
            "Please confirm by saying 'yes' to proceed with this web search."
        )
    try:
        import urllib.request
        import urllib.parse

        # Use DuckDuckGo HTML lite for simple web search
        encoded = urllib.parse.quote_plus(query)
        url = f"https://html.duckduckgo.com/html/?q={encoded}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")

        # Parse results from the HTML
        results = []
        import re
        # Extract result snippets
        links = re.findall(r'<a rel="nofollow" class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', html)
        snippets = re.findall(r'<a class="result__snippet"[^>]*>(.*?)</a>', html, re.DOTALL)

        for i, (href, title) in enumerate(links[:5]):
            title_clean = re.sub(r'<[^>]+>', '', title).strip()
            snippet_clean = re.sub(r'<[^>]+>', '', snippets[i]).strip() if i < len(snippets) else ""
            results.append(f"{i+1}. {title_clean}\n   {href}\n   {snippet_clean}")

        if results:
            return f"Web search results for \"{query}\":\n\n" + "\n\n".join(results)
        else:
            return f"No results found for \"{query}\""
    except Exception as e:
        return f"Error performing web search: {e}"
