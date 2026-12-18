# Embadding Model — Personal AI Long-Term Memory & Context Management

Local, production-quality embedding + persistent memory + context management
infrastructure for the Hermes AI assistant.

## Architecture (one line)

llama.cpp Vulkan embedding server (Ubuntu :8002, iGPU) -> memory service
(PostgreSQL + pgvector, Ubuntu :8003) -> Hermes context-engine + memory-provider
plugins (Windows laptop) enforcing a latest-150K-token history policy.

## Status

See PROJECT_STATUS.md for the live phase status.

## Directory map

| Path | Purpose |
|---|---|
| docs/ | 18-topic technical documentation |
| config/ | context-policy.yaml + config examples (templates) |
| scripts/windows/ | PowerShell management scripts (laptop side) |
| scripts/ubuntu/ | bash management scripts (server side) |
| src/ | source code: embedding client, memory service, context engine, Hermes plugins |
| database/ | versioned SQL migrations + useful queries |
| tests/ | unit / integration / performance tests |
| benchmarks/ | benchmark raw results |
| reports/ | discovery report, test reports, final delivery report |

Ubuntu runtime locations (not mirrored here except source/config templates):

| Path | Purpose |
|---|---|
| ~/model_learning/embedding_service/ | runtime services (memory service, configs, venv) |
| ~/model_learning/models/gguf/embedding/ | embedding model weights (Q8_0 GGUF) |
| ~/model_learning/engines/llama.cpp/ | existing llama.cpp Vulkan build (shared, NOT modified) |

## Quick start

See docs/03-embedding-installation.md and scripts/windows/start_services.ps1.
