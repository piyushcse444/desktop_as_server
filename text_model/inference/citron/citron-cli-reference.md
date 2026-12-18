# Citron CLI reference for Qwen4‑35B‑A3B

For the Ubuntu desktop `ai-desktop`, Radeon RX 7900 XTX 24 GB, and the existing two-shard SC117 abliterated `UD-IQ4_XS` GGUF. This guide covers the public flags declared by upstream `bin/citron`. Your checkout’s `--help` reflects the exact options available locally. The 180K profile below is an example configuration and has not been benchmarked on your desktop. [Citron launcher](https://github.com/kazuho/citron/blob/main/bin/citron)

## Start the server

If llama.cpp already has Qwen loaded on the same GPU, unload that model before starting this profile. If Hermes is actively using the llama.cpp endpoint, wait for that task to finish before switching engines.

```bash
cd ~/model_learning/engines/citron || exit 1
set -o pipefail

model="$HOME/model_learning/models/gguf/qwen4/uncensored/sc117/UD-IQ4_XS/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf"
webrick_lib="$PWD/.tools/webrick-1.9.2/lib"

ruby -I "$webrick_lib" bin/citron \
  --listen ai-desktop.local:8003 \
  --model "$model" \
  --context-size 180000 \
  --reasoning low \
  2>&1 | tee "$HOME/citron-manual.log"
```

`ruby -I` adds the previously extracted WEBrick library to Ruby’s load path. `2>&1 | tee` shows and saves the server output. Both belong to the launch command outside Citron’s flags. The second GGUF shard should sit beside the first with the matching `00002-of-00002.gguf` filename. [Citron setup and API](https://github.com/kazuho/citron#using-citron)

| Client setting | Value for this command |
|---|---|
| Browser chat | [Citron chat UI](http://ai-desktop.local:8003/) |
| Hermes base URL | `http://ai-desktop.local:8003/v1` |
| Hermes API mode | Chat Completions |
| Model ID | `Qwen4-35B-A3B` |
| Hermes reasoning | Low |
| Hermes context | `180000` |

Citron’s server accepts unauthenticated requests. For access over the SSH connection, use `--listen 8003` on Ubuntu and forward it from Windows with `ssh -N -L 8003:127.0.0.1:8003 piyush@ai-desktop.local`. In that setup, the Hermes base URL is `http://127.0.0.1:8003/v1`. [Citron network binding](https://github.com/kazuho/citron#using-citron)

## Context window

`--context-size N` sets the total capacity in tokens. Input includes the rendered chat template, history, tool definitions and tool results. Output also uses the same window. The upstream default is **262,144 tokens**, even when the GGUF metadata advertises a larger native window. `--max-output-tokens` caps output per request. Hermes’s Context value is a client-side budget, so keep it at or below the actual server context. [Launcher defaults](https://github.com/kazuho/citron/blob/main/bin/citron#L1-L88)

| Profile | Server context | How to use it |
|---|---:|---|
| Smoke test or same-model benchmark | `32768` | Use a short prompt first, then the same ~16K-token prompt on Citron and llama.cpp. |
| Long Hermes chats | `180000` | Matches your older llama.cpp setting. A 165K-token input leaves about 15K positions for output before reaching the window limit. |
| Upstream default | `262144` | Applies when you omit the flag. Test this with your exact GGUF, GPU memory and expected prompt size. |

## Model and runtime flags

| Flag | Meaning | Default |
|---|---|---|
| `--help` | Print usage and exit. | |
| `--model PATH` | Target GGUF. Use the first shard for a split model. | Required |
| `--context-size N` | Total context capacity. The value must be positive. | `262144` |
| `--gpu INDEX` | Select a nonnegative Vulkan device index. Check detection before hard-coding it on a machine with an iGPU. | Prefer an RX 7900 XTX, then another RDNA3 Radeon |
| `--draft FILE` | Optional `Q8_0` DFlash2 drafter GGUF. It uses additional memory and can speed up decoding when the target accepts its proposals. | Off |
| `--looped FILE` | Use a three-pass Qwen4 adapter in `.safetensors` format. | Off |
| `--langfix` | Apply LangFix v4 to answer tokens to reduce unintended language switching. | Off |

[Launcher options](https://github.com/kazuho/citron/blob/main/bin/citron) · [DFlash2 and adapters](https://github.com/kazuho/citron#dflash2-drafter)

## Server flags

| Flag | Meaning | Default |
|---|---|---|
| `--listen [ENDPOINT]` | Serve HTTP. Accepts `PORT`, `HOST:PORT` or `[IPv6]:PORT`. Port range is `1–65535`. A numeric port binds to `127.0.0.1`. | Stdin mode if omitted. `127.0.0.1:8080` if used without a value. |
| `--model-id NAME` | Model name exposed by the API. Use `--model-id qwen` if you want the old llama.cpp alias in Hermes. | GGUF `general.name` |
| `--mmproj FILE` | Load a vision-projector GGUF for chat image input. Citron’s documented path encodes images on the CPU. The file must exist. | Off |
| `--cache-sessions N` | Number of cached prompt sessions, including the active session. The value must be positive. | `4` |
| `--cache-storage ram\|file` | Where to store cached prompt sessions. | `ram` |
| `--cache-size MIB` | Prompt-cache budget in MiB. The value must be nonnegative. | `8192` |

The prompt cache reuses prior inference state. The PLE lookup table is a model tensor in your GGUF files. `--cache-storage ram` and `--cache-size` control prompt-session caching. They provide no PLE placement control. [Launcher server flags](https://github.com/kazuho/citron/blob/main/bin/citron) · [PLE and cached conversation benchmarks](https://github.com/kazuho/citron/blob/main/benchmark.md)

## Generation flags

These flags also supply request defaults in server mode. An explicit supported request value can override its corresponding default. Citron’s `--reasoning low` pairs with Hermes’s **Low** setting. A request containing an unsupported value such as `medium` can return `HTTP 400: unknown reasoning effort`. [Citron runtime options](https://github.com/kazuho/citron#using-citron)

| Flag | Meaning | Default |
|---|---|---|
| `--max-output-tokens N` | Maximum generated tokens. The value must be positive. | Space remaining in context |
| `--seed N` | Random seed for sampling. | Random per HTTP request. In stdin mode `1`, or `42` with a drafter. |
| `--reasoning LEVEL` | Thinking effort. Use `off`, `low`, `high` or `xhigh`. | `high` |
| `--temperature N` | Higher values allow more variation. Use `0` for greedy sampling. | `1.0`, or `0.7` with reasoning off |
| `--reasoning-temperature N` | Temperature used during thinking. | Same as `--temperature` |
| `--top-p P` | Sample from a set limited by cumulative probability. | `0.95`, or `0.80` with reasoning off |
| `--top-k K` | Limit sampling to the strongest `K` candidates. Range `1–64`. | `20` |
| `--min-p P` | Minimum candidate probability relative to the leading candidate. | `0` |
| `--presence-penalty N` | Reduce the likelihood of recent tokens based on their presence. | `0`, or `1.5` with reasoning off |
| `--repetition-penalty N` | Adjust the likelihood of repeating recent tokens. | `1` |
| `--repetition-penaly N` | Compatibility spelling accepted for `--repetition-penalty`. Prefer the correctly spelled flag. | `1` |

[Sampling defaults in the CLI](https://github.com/kazuho/citron/blob/main/bin/citron)

## Stdin-only flags

Run without `--listen` to use these options. The upstream launcher rejects them in HTTP server mode. `--draft FILE` itself is available in both modes. [Launcher mode validation](https://github.com/kazuho/citron/blob/main/bin/citron)

| Flag | Meaning | Default |
|---|---|---|
| `--prefill-batch N` | Prompt-processing batch width. | Automatic |
| `--dflash2-confidence P` | Confidence threshold used by the drafter. | `0.35` |
| `--dflash2-width N` | Draft block width including the anchor token. Use `2`, `4` or `8`. | `8` |
| `--dflash2-adaptive` / `--no-dflash2-adaptive` | Enable or disable adaptive verification. | On for greedy decoding, off for sampling |
| `--raw-prompt` | Read stdin as a raw prompt. Already formatted chat prompts are preserved by default. | Off |

Example from the Citron directory, with `model` set as above:

```bash
printf '%s\n' 'Explain HTTP caching in one sentence.' |
  ruby bin/citron --model "$model" --context-size 32768 \
    --reasoning off --temperature 0 --max-output-tokens 128
```

## Verify the running server

```bash
curl -fsS --max-time 10 http://ai-desktop.local:8003/v1/models

curl --fail-with-body --max-time 120 \
  http://ai-desktop.local:8003/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen4-35B-A3B","messages":[{"role":"user","content":"Write one sentence about Pune."}],"reasoning_effort":"low","max_tokens":128}'
```

The first request verifies model discovery. The second verifies generation. If you set `--model-id qwen`, use `qwen` in the request body. For a speed comparison, use the same model, fresh prompt, context window and output cap on both engines. Compare prefill and generation separately. Time to first streamed token requires a streaming test. [Citron benchmark methodology](https://github.com/kazuho/citron/blob/main/benchmark.md)

## Verify your installed flags

```bash
cd ~/model_learning/engines/citron || exit 1
git rev-parse --short HEAD
ruby -I "$PWD/.tools/webrick-1.9.2/lib" bin/citron --help
```

Use this output to check any differences between your installed revision and the upstream reference above. [Citron source](https://github.com/kazuho/citron)
