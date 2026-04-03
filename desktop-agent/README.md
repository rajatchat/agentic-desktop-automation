# Desktop Agent

A macOS desktop application powered by a Strands AI supervisor agent with SSE streaming. Uses Bedrock Claude Sonnet with interleaved thinking for planning and executing local filesystem tasks, with Bedrock Knowledge Base integration.

## Architecture

```
┌──────────────────────┐    SSE/HTTP     ┌───────────────────────────┐
│  macOS Desktop App   │ ◄────────────► │  FastAPI Backend (8080)   │
│  (pywebview + HTML)  │                 │                           │
└──────────────────────┘                 │  Strands Supervisor Agent │
                                          │  ├─ BedrockModel (Claude) │
                                          │  ├─ Extended Thinking     │
                                          │  ├─ Local FS Tools        │
                                          │  ├─ Knowledge Base Query  │
                                          │  └─ Web Search            │
                                          └───────────────────────────┘
```

## Prerequisites

- Python 3.11+
- macOS 13+
- AWS credentials configured with Bedrock access

## Quick Start

```bash
# 1. Setup (one-time)
cd desktop-agent
make setup

# 2. Configure AWS credentials
export AWS_ACCESS_KEY_ID=your_key
export AWS_SECRET_ACCESS_KEY=your_secret
export AWS_DEFAULT_REGION=ap-south-1

# 3. Edit config (optional)
#    All model IDs, region, and settings are in:
#    backend/config.yaml

# 4. Start the backend (terminal 1)
make run-backend

# 5. Launch the desktop app (terminal 2)
make run-desktop

# Or open in browser instead
make run-web
```

## Configuration

All settings are in `backend/config.yaml`:

```yaml
aws:
  region: ap-south-1              # AWS region for Bedrock

models:
  reasoning_model_id: apac.anthropic.claude-sonnet-4-20250514-v1:0
  vision_model_id: apac.anthropic.claude-sonnet-4-20250514-v1:0
  kb_model_arn: arn:aws:bedrock:ap-south-1:ACCOUNT_ID:inference-profile/...

agent:
  max_tokens: 32768               # Max output tokens per response
  thinking_budget_tokens: 10000   # Extended thinking budget
  read_timeout: 120               # Bedrock API read timeout (seconds)

workspace:
  root: ~/agent-workspace         # Sandboxed filesystem root

server:
  host: "0.0.0.0"
  port: 8080
```

### Region / Model ID Mapping

| Region prefix | AWS Region(s) |
|---------------|---------------|
| `us.`         | us-east-1, us-west-2 |
| `eu.`         | eu-west-1, eu-central-1 |
| `apac.`       | ap-south-1, ap-northeast-1 |

## Features

- Sandboxed filesystem access (configurable workspace root)
- Claude vision for images, PDFs, Word docs, Excel files
- Bedrock Knowledge Base integration with dropdown selector
- Web search with user confirmation
- Real-time token usage tracking
- Automatic context window compaction
- SSE streaming with progress animation

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/sessions` | Create agent session |
| DELETE | `/sessions/{id}` | Delete session |
| POST | `/chat/{id}` | Send message → SSE stream |
| GET | `/knowledge-bases` | List Bedrock KBs |
| GET | `/stats/{id}` | Token usage stats |
| GET | `/workspace` | Current workspace path |
| GET | `/health` | Health check |

## Building Installers

The `installer/` directory contains an Electron wrapper for building native installers.

### Prerequisites

- Node.js 18+ and npm
- For Windows builds on macOS: Wine (`brew install --cask wine-stable`)

### Build

```bash
# macOS (.dmg)
make build-mac

# Windows (.exe via NSIS)
make build-win

# Both
make build-all
```

Installers output to `installer/dist/`. The app bundles the Python backend — it starts the server automatically on launch and stops it on quit. Users need Python 3.11+ installed on their system with the venv available.
