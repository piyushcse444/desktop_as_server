# 18 — Uninstallation

## Scope

Remove everything this project added, without touching pre-existing
components (main LLM :8001, ComfyUI :8188, Hermes itself, built-in memory).

## Step 1 — Disable the Hermes integration

```bash
hermes config set context.engine ""
hermes config set memory.provider ""
# or restore the pre-project config backup:
cp "$LOCALAPPDATA/hermes/profiles/embadding-model/config.yaml.bak-embadding-20261217-094517" ^
   "$LOCALAPPDATA/hermes/profiles/embadding-model/config.yaml"
```
Remove the plugin directories:
```powershell
Remove-Item "$LOCALAPPDATA\hermes\profiles\embadding-model\plugins\hermes_memory_context" -Recurse -Force
Remove-Item "$LOCALAPPDATA\hermes\profiles\embadding-model\plugins\hermes_local_memory" -Recurse -Force
```
Hermes immediately falls back to built-in compression + built-in memory.

## Step 2 — Stop + disable the services (desktop)

```bash
ssh ai-desktop 'systemctl --user disable --now ai-memory-service ai-embedding ai-postgres'
ssh ai-desktop 'rm ~/.config/systemd/user/ai-{memory-service,embedding,postgres}.service && systemctl --user daemon-reload'
```
(The main LLM terminal session is untouched.)

## Step 3 — Remove project files (desktop)

```bash
ssh ai-desktop 'rm -rf ~/model_learning/embedding_service ~/model_learning/postgres'
ssh ai-desktop 'rm -f ~/model_learning/models/gguf/embedding/Qwen3-Embedding-0.6B-Q8_0.gguf'  # 639 MB, optional
```

## Step 4 — Remove Windows-side additions (optional)

- `D:\desktop_as_server\Embadding_model` — the project dir itself (keep a
  backup first if you want the source/docs).
- AI-System-Monitor changes: restore the backup to revert the
  "Memory & embedding" card:
  ```powershell
  Copy-Item "$USERPROFILE\AI-System-Monitor-backup-20261217\*" "$USERPROFILE\AI-System-Monitor\" -Force
  ```
  (or keep the card — it degrades to "offline" cleanly when the services
  are gone).
- SSH tunnel processes: close any `ssh -N -L 8002…8003` windows.
- `%LOCALAPPDATA%\hermes\profiles\embadding-model\config.yaml` keys are
  already cleared in step 1.

## Step 5 — Verify clean removal

```bash
ssh ai-desktop 'ss -tlnp | grep -E ":(8002|8003|5432)\s" || echo "all project ports free"'
ssh ai-desktop 'curl -s --max-time 3 http://127.0.0.1:8001/health >/dev/null && echo "main LLM still up"'
```
Hermes chat should work exactly as before (built-in memory only):
```bash
hermes chat -q "Reply with exactly one word: OK"
```

## Rollback notes

- The database dump (`backups\ai_memory_*.sql.gz`) is sufficient to restore
  all memory data into a fresh install (doc 13).
- The model file is re-downloadable (SHA256 pinned in doc 03).
- Nothing in this project modified the main LLM, ComfyUI, GPU drivers, or
  Hermes source code — uninstallation touches only the items above.