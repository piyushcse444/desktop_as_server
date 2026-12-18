# AGENTS.md — Embadding Model project

Rules for any agent resuming this project:

1. PROJECT_STATUS.md is the resume point. Read it first; it records the current
   phase, what is done, what is blocked, and the exact next action.
2. Never stop the main LLM server (port 8001, run_llama.sh, Vulkan0/7900 XTX)
   or ComfyUI (8188) with broad process kills. Use the project's own scripts.
3. Secrets (DB password, API keys) live in Ubuntu-side credential files
   (chmod 600) and Windows .env files — never in docs/, config examples, or
   this directory's tracked files.
4. The exact directory spelling "Embadding_model" is intentional; do not rename.
5. Do not modify the installed Hermes source tree
   (C:\Users\Piyush Kumar\AppData\Local\hermes\hermes-agent) — extend via
   plugins/context engines/memory providers only.
6. Back up config.yaml before changing it; use `hermes config set` where possible.
7. Update PROJECT_STATUS.md after every completed phase.
