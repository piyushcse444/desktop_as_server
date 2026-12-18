# llama.cpp inference server — command and parameter guide

A practical reference for running standard GGUF language models on Ubuntu with an AMD GPU.

## 1. Environment

| Component | Configuration |
|---|---|
| OS | Ubuntu 24.04 |
| CPU | AMD Ryzen 7 9700X |
| GPU | AMD Radeon RX 7900 XTX, 24 GB VRAM |
| System memory | 32 GB DDR5 |
| Backend | Vulkan (Mesa RADV) |
| Inference engine | llama.cpp, build 13358 (commit `08c00f2be`) |
| Dedicated GPU identifier | `Vulkan0` |
| Engine directory | `~/model_learning/engines/llama.cpp` |

The GPU and server binary have already been detected successfully. Model inference itself has not yet been tested on this machine.

## 2. What is an inference server?

Inference is the process of using trained model weights to generate an answer. No training is involved.

`llama-server` loads a model, manages memory and executes inference when a client sends a request. It exposes an HTTP API and a browser chat interface, so clients need not load their own copy of the model.

```text
Laptop browser / coding client
         |
         | HTTP through SSH tunnel
         v
Ubuntu: llama-server (port 8080)
         |
         +-- GPU: model computation and GPU-resident data
         +-- RAM: host-side data and filesystem cache
         +-- SSD: GGUF model files
```

## 3. Start the inference server

The following example uses the standard Unsloth Qwen4-35B-A3B GGUF model. It may download files on the first run.

```bash
cd ~/model_learning/engines/llama.cpp

./build/bin/llama-server \
  -hf unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS \
  --device Vulkan0 \
  -ngl 99 \
  -c 8192 \
  -np 1 \
  --load-mode mmap \
  --lazy-mode on \
  -ot per_layer_token_embd=CPU \
  --no-mmproj \
  --host 127.0.0.1 \
  --port 8080
```

In Bash, the backslash at the end of a line continues the command on the next line. Do not put spaces after it.

The server runs in the foreground. Keep its terminal open while using it; press `Ctrl+C` in that terminal to stop it.

## 4. Explanation of every parameter

| Argument | Meaning and effect |
|---|---|
| `./build/bin/llama-server` | Executes the compiled server binary from the llama.cpp directory. |
| `-hf unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS` | Selects a Hugging Face repository and a quantization. The server can fetch the necessary model files and reuse its cache. |
| `--device Vulkan0` | Restricts model offloading to the detected RX 7900 XTX rather than the integrated GPU. |
| `-ngl 99` | Requests up to 99 model layers on the GPU. If the model has fewer layers, this requests all of them, subject to memory and tensor-placement constraints. It does not mean 99% GPU usage. |
| `-c 8192` | Sets a context budget of 8,192 tokens, covering input, conversation history and generated output in this single-slot configuration. |
| `-np 1` | Configures one server inference slot. Additional simultaneous requests may need to wait. |
| `--load-mode mmap` | Maps model files into the process address space, letting the operating system manage file-backed pages. |
| `--lazy-mode on` | Enables deferred disk reads for supported tensors, instead of requiring all of their contents to stay resident. |
| `-ot per_layer_token_embd=CPU` | Places tensors matching the per-layer token embedding pattern on the host side rather than in GPU memory. This is a model-specific setting. |
| `--no-mmproj` | Disables use of a multimodal projector; this setup is for text, not image input. |
| `--host 127.0.0.1` | Binds the HTTP service to the desktop's loopback interface only. Remote devices cannot directly connect to it. |
| `--port 8080` | Selects the TCP port used by the HTTP service. |

### Model format and quantization

GGUF is a file format containing model weights and metadata needed by compatible inference engines. `UD-IQ4_XS` identifies a particular quantization, which uses compressed numerical representations to reduce memory requirements. It is not a guarantee that every tensor uses exactly four bits.

### Context and memory

A token is a unit of text, not necessarily a complete word. An 8K context is not an 8K-word limit or a promise of 8K newly generated tokens. The prompt and output share the available budget.

The KV cache stores intermediate attention information so that prior tokens need not be processed from scratch for every generated token. Larger contexts generally increase KV memory requirements. Weights, KV cache and working buffers all compete for VRAM.

### Memory mapping versus lazy loading

- Memory mapping provides file-backed virtual memory. Frequently accessed pages can be cached in RAM by Linux.
- Lazy loading postpones reads of eligible tensors until needed. It is not a universal method for streaming every GPU weight from disk.
- For this standard Qwen4 model, the embedding table is a reason for using host-side placement together with lazy loading. Unsloth recommends this quantization for 24 GB GPUs.

The exact resident memory depends on the model, implementation, context and workload. Do not assume the file size equals the required GPU memory.

## 5. Basic server command for another standard local GGUF model

Use `-m` instead of `-hf` when the standard model is already stored locally:

```bash
cd ~/model_learning/engines/llama.cpp

./build/bin/llama-server \
  -m /path/to/standard-model.gguf \
  --device Vulkan0 \
  -ngl auto \
  -c 8192 \
  -np 1 \
  --host 127.0.0.1 \
  --port 8080
```

Replace the placeholder with an existing file path. For ordinary split GGUF models supported by the loader, use the first shard and keep all matching shards together. Model-specific tensor overrides and lazy-loading settings are not necessary for every architecture. Consult the model's documentation.

## 6. Verify the server

Open a second terminal on the Ubuntu desktop (a second SSH session is fine):

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/v1/models
```

The health endpoint should indicate readiness once loading finishes. The model-list endpoint returns model identifiers.

Test a basic chat request. Replace `MODEL_ID` with the identifier returned by `/v1/models`.

```bash
curl http://127.0.0.1:8080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "MODEL_ID",
    "messages": [
      {"role": "user", "content": "Explain Java dependency injection in three sentences."}
    ],
    "max_tokens": 512
  }'
```

The API uses an OpenAI-compatible request structure, although compatibility with every OpenAI feature is not guaranteed.

## 7. Connect from your Windows laptop

In Windows PowerShell, start an SSH local port forward using the already working desktop hostname:

```powershell
ssh -N -L 8080:127.0.0.1:8080 piyush@ai-desktop
```

Keep the SSH tunnel open. Then visit `http://127.0.0.1:8080` in your laptop browser.

For an API client, the base URL is `http://127.0.0.1:8080/v1`. Use the identifier returned by `/v1/models`. If the client insists on an API key and server authentication has not been configured, a placeholder may suffice.

This SSH arrangement avoids exposing the inference service to the whole network. Do not bind an unauthenticated API to a public interface. Keep agent tool permissions restricted and review commands before granting access to sensitive files or executing changes.

## 8. Monitor resources and troubleshoot

On the desktop:

```bash
./build/bin/llama-server --list-devices
./build/bin/llama-server --help
free -h
ss -ltnp | grep ':8080'
```

Your installed binary's `--help` output is authoritative for the arguments it supports. Documentation for the upstream master branch may be newer than your build.

| Symptom | What to check |
|---|---|
| Unknown argument | Compare the option with the binary's `--help`; check the installed build. |
| Model file not found | Check repository, network connection or local file path as appropriate. |
| GPU allocation error | Inspect available GPU memory; start with a smaller context or allow the engine to select fitting GPU layers. |
| Connection refused | Check that the server has loaded and is listening; verify that the SSH tunnel is open when using the laptop. |
| Port already in use | Stop the conflicting service if appropriate or select another port on both the server and tunnel. |
| Slow response | Review server timing logs and determine whether model computation is GPU-resident or partly CPU-bound. |

## 9. Other common inference parameters

These are general concepts; check support in the installed build and model recommendations before changing defaults.

| Parameter | Purpose |
|---|---|
| `--temp` | Sampling temperature: influences variability in token selection. |
| `--top-p` | Limits sampling to a cumulative probability mass. |
| `--top-k` | Limits the number of candidate tokens. |
| `-n` | Limits generated tokens according to the engine's prediction settings. API requests may specify `max_tokens`. |
| `-t` | Controls CPU inference threads. |
| `-b` | Logical prompt-processing batch size; distinct from server concurrency. |
| `-ub` | Physical micro-batch size used during computation. |
| `--cache-type-k`, `--cache-type-v` | Select data types for the key and value cache. Support depends on the backend and model. |

Change one setting at a time when comparing results. Keep the prompt and sampling conditions constant when testing speed and quality.

## References

- [llama.cpp server documentation](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) — command-line flags and HTTP API.
- [llama.cpp build documentation](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md) — GPU backends and compilation.
- [Unsloth Qwen4 local inference guide](https://unsloth.ai/docs/models/qwen4) — model-specific memory guidance.
- [Standard Unsloth Qwen4 GGUF repository](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) — example model files.

**Scope:** The supplied command uses standard Unsloth weights. It does not select any other downloaded model variant. The guide explains the command and general inference concepts; it is not a measured performance report for the desktop.
