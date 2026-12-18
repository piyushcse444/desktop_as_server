# ComfyUI on Ubuntu 24.04 • Radeon RX 7900 XTX

Run these Bash commands on your Ubuntu desktop over SSH. Only the tunnel command runs on your Windows laptop. **Already installed?** Skip to section 4 to create the launcher once. On later runs, use `~/image_model/run_comfy.sh`. It leaves llama.cpp and Strata in their own environments. Stop any active LLM server using the 24 GB GPU before the first image test.

## 1. Check GPU access and install ComfyUI

```bash
sudo apt update
sudo apt install -y git python3-venv python3-pip curl lsof
ls -l /dev/kfd /dev/dri/renderD*
id -nG
df -h "$HOME"
```

If your user lacks the render or video group, run the following, then log out and reconnect over SSH before continuing.

```bash
sudo usermod -aG render,video "$USER"
```

If /dev/kfd is missing, check the [AMD Linux driver prerequisites](https://rocm.docs.amd.com/projects/install-on-linux/en/latest/). Vulkan working in llama.cpp alone does not confirm ROCm access.

```bash
mkdir -p ~/image_model
cd ~/image_model
git clone https://github.com/Comfy-Org/ComfyUI.git
cd ~/image_model/ComfyUI
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm7.2
python -m pip install -r requirements.txt
```

If you already have a checkout, skip the clone. Reuse .venv if it already contains ROCm PyTorch. Avoid mixing NVIDIA and AMD packages in the same environment.

## 2. Enable Manager and verify the GPU

Use the [ComfyUI installation guide](https://github.com/Comfy-Org/ComfyUI/blob/master/docs/installation.md) method for integrated Manager. Skip the separate Manager clone.

```bash
cd ~/image_model/ComfyUI
source .venv/bin/activate
python -m pip install -r manager_requirements.txt
python -m pip install -U huggingface_hub
python -m pip check
python - <<'PY'
import torch
print("PyTorch", torch.__version__, "HIP", torch.version.hip)
assert torch.version.hip and torch.cuda.is_available(), "ROCm GPU unavailable"
for i in range(torch.cuda.device_count()):
    print(i, torch.cuda.get_device_name(i))
gpu = next(i for i in range(torch.cuda.device_count())
           if "7900 XTX" in torch.cuda.get_device_name(i).upper())
x = torch.ones((64, 64), device=f"cuda:{gpu}")
print("GPU test", (x @ x)[0, 0].item(), "expected 64")
PY
```

PyTorch uses the torch.cuda API for AMD HIP too. Record the index beside the RX 7900 XTX. Your Ryzen 7 9700X also has integrated graphics. If the test fails, check group membership, driver compatibility and the installed PyTorch build before launching.

## 3. Prepare the model folders

```bash
cd ~/image_model/ComfyUI
mkdir -p models/{diffusion_models,text_encoders,vae,loras,checkpoints}
hf version
```

| Workflow component | Location |
|---|---|
| Diffusion model | models/diffusion_models/ |
| Text encoders | models/text_encoders/ |
| VAE | models/vae/ |
| LoRA | models/loras/ |
| Combined checkpoint | models/checkpoints/ |

For ChatR Labs Qwen Image 2.1, use your separate model guide for the matching files. The commands above only create folders. For a GGUF workflow, check which loader nodes the workflow requires and install those through Manager. Your Qwen4 chat GGUF cannot serve as the image diffusion model.

## 4. Start ComfyUI and connect from Windows

### Ubuntu desktop • create the launcher once

Your working setup reports GPU 0 as the RX 7900 XTX (23.98 GiB) and GPU 1 as the Ryzen integrated GPU. If reinstalling, verify the index in section 2. The block below creates or replaces only `~/image_model/run_comfy.sh`. It leaves your models and Python packages untouched.

```bash
cat > ~/image_model/run_comfy.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/image_model/ComfyUI"
source .venv/bin/activate
export HIP_VISIBLE_DEVICES=0
exec python main.py --enable-manager --listen 127.0.0.1 --port 8188
BASH
chmod +x ~/image_model/run_comfy.sh
```

### Ubuntu desktop • start ComfyUI

If ComfyUI is already running, use the existing session or stop it with Ctrl+C before starting another copy. From any directory, run as piyush without sudo.

```bash
~/image_model/run_comfy.sh
```

The launcher activates the virtual environment and starts Manager automatically. Check the startup log for the RX 7900 XTX. Keep the SSH session open. Press Ctrl+C to stop. If your laptop tunnel is still connected, reuse it.

### Windows laptop • second PowerShell window

Replace YOUR_SSH_ALIAS with the same Host name you use in your Windows SSH config. Alternatively use piyush@DESKTOP_IP with the desktop's current hotspot IP.

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8188:127.0.0.1:8188 YOUR_SSH_ALIAS
```

Keep this window open even if it stays blank. Open [ComfyUI](http://127.0.0.1:8188) on Windows. Both machines need a working SSH route. No router changes are needed on your shared hotspot.

In PuTTY, use Connection > SSH > Tunnels. Set source port 8188 and destination 127.0.0.1:8188. Select Local, click Add and connect. Use one tunnel method at a time.

### Troubleshooting

In another Ubuntu shell, check the server and identify the listener.

```bash
curl -fsS http://127.0.0.1:8188/system_stats
sudo lsof -nP -iTCP:8188 -sTCP:LISTEN
```

If your own ComfyUI is already running, reuse it or stop it in its original terminal. If only the Windows port is busy, change the first 8188 in the tunnel to 8189 and browse to http://127.0.0.1:8189. Keep the Ubuntu port at 8188.

## 5. Optional Huihui prompt enhancer

Run on Ubuntu in a separate SSH session. Skip the installer if Ollama is already installed. The [official Linux installer](https://docs.ollama.com/linux) installs a system service. Review the downloaded script before running it.

```bash
curl -fsSL https://ollama.com/install.sh -o ~/image_model/install-ollama.sh
less ~/image_model/install-ollama.sh
```

Press q to exit the viewer. Then run the installer and test the [9B model](https://ollama.com/huihui_ai/qwen3.5-abliterated:9b).

```bash
sh ~/image_model/install-ollama.sh
sudo systemctl enable --now ollama
curl -fsS http://127.0.0.1:11434/api/tags
ollama pull huihui_ai/qwen3.5-abliterated:9b
ollama run huihui_ai/qwen3.5-abliterated:9b "Expand into a short image prompt describing light and composition. A rainy Mumbai street at dusk."
ollama ps
```

1. In Manager, search for [ComfyUI-Ollama-Describer](https://github.com/alisson-anjos/ComfyUI-Ollama-Describer). Verify the publisher, install it and restart ComfyUI.
2. Add Ollama Text Describer. Set custom_model to **huihui_ai/qwen3.5-abliterated:9b** and api_host to **http://127.0.0.1:11434**.
3. Connect the generated string to your workflow's positive prompt text input. Convert the text widget to an input if necessary. Both services run on Ubuntu, so the laptop only needs the 8188 tunnel.

If VRAM runs low, generate the enhanced prompt separately, copy it into the workflow, bypass the Ollama node and unload the model before rendering.

```bash
ollama stop huihui_ai/qwen3.5-abliterated:9b
```

Start with one image per batch. Check ~/image_model/ComfyUI/output for images written by the default Save Image node.
