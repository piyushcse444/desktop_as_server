# ChatR Labs Qwen Image 2.1 • BF16 and FP8 in ComfyUI

Step 90000 · Ubuntu 24.04 · RX 7900 XTX 24 GB · 32 GB RAM · ROCm 7.2

Use your [existing ComfyUI installation](https://chatgpt.com/library?file_id=libfile_7a46e6d2ee708191b7a6d2b8da321ba9&account_id=personal). Run the Bash blocks on your Ubuntu desktop over SSH. No PyTorch reinstall is needed.

## 1. Choose your download

| Choice | Diffusion | Qwen3-VL 8B | VAE | Approx. disk space |
|---|---|---|---|---:|
| bf16 | BF16 | BF16 | BF16 | 32.38 GB |
| mixed | BF16 | FP8 scaled | BF16 | 25.48 GB |
| fp8 | FP8 | FP8 scaled | BF16 | 18.40 GB |
| all | Both | Both | One shared BF16 | 50.10 GB |

**Start with mixed** to retain the original diffusion weights while saving 6.9 GB on the encoder. Choose fp8 for the smallest download or bf16 for a full-precision comparison between these options. Choose all to switch between configurations without further downloads. Leave extra disk space for temporary files and outputs.

File sizes are decimal GB. They do not predict peak VRAM. ComfyUI can load components at different times. FP8 refers to stored weights and does not guarantee faster computation on this GPU.

## 2. Set the choice and check disk space

Edit the first line to use `mixed`, `bf16`, `fp8` or `all`. Keep the same SSH session for sections 2 and 3.

```bash
choice=mixed
cd "$HOME/image_model/ComfyUI"
source .venv/bin/activate
df -h .
hf version
```

## 3. Download and verify

Paste the entire block. It runs in a subshell so a failed download stops the block without closing SSH. It skips existing files, checks the safetensors headers and prints sizes. This is not a checksum test. If interrupted, repeat sections 2 and 3. If verification fails on an existing file, move that file aside before retrying.

```bash
(
set -eu
cd "$HOME/image_model/ComfyUI"
case "$choice" in bf16|mixed|fp8|all) ;; *) echo "Invalid choice"; exit 1 ;; esac
mkdir -p models/{diffusion_models,text_encoders,vae}
repo=chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized
fetch() {
  local source_repo="$1" remote="$2" target="models/$3"
  if [[ ! -e "$target" ]]; then
    hf download "$source_repo" "$remote" --local-dir .qwen-download
    mv -n ".qwen-download/$remote" "$target"
  fi
  python - "$target" <<'PY'
from pathlib import Path
import sys
from safetensors import safe_open
p = Path(sys.argv[1])
with safe_open(str(p), framework="pt", device="cpu") as f:
    print(f"{p.stat().st_size / 1e9:.3f} GB  {len(f.keys())} tensors  {p}")
PY
}
if [[ "$choice" != fp8 ]]; then
  fetch "$repo" qwen-image-2.1-step90000-BF16/diffusion_pytorch_model.safetensors \
    diffusion_models/chatrlabs_qwen_image21_step90000_bf16.safetensors
fi
if [[ "$choice" == fp8 || "$choice" == all ]]; then
  file=qwen-image-2.1-step90000-FP8-comfy.safetensors
  fetch "$repo" "$file" "diffusion_models/$file"
fi
if [[ "$choice" == bf16 || "$choice" == all ]]; then
  file=text_encoders/qwen3vl_8b_bf16.safetensors
  fetch Comfy-Org/Qwen3-VL "$file" "$file"
fi
if [[ "$choice" != bf16 ]]; then
  file=text_encoders/qwen3vl_8b_fp8_scaled.safetensors
  fetch Comfy-Org/Qwen3-VL "$file" "$file"
fi
file=vae/qwen_image_2.1_vae_bf16.safetensors
fetch Comfy-Org/Qwen-Image-2.1 "$file" "$file"
)
```

## 4. Start ComfyUI and select the weights

If ComfyUI is running, refresh its model list. Otherwise run the existing launcher for GPU 0.

```bash
~/image_model/run_comfy.sh
```

Keep your SSH tunnel open and visit [ComfyUI on Windows](http://127.0.0.1:8188/). Open your Qwen Image 2.1 workflow. Pick one file for each loader. The choice variable controls downloads only.

| Node | Used in | Filename |
|---|---|---|
| Load Diffusion Model | bf16, mixed | `chatrlabs_qwen_image21_step90000_bf16.safetensors` |
| Load Diffusion Model | fp8 | `qwen-image-2.1-step90000-FP8-comfy.safetensors` |
| Load CLIP | bf16 | `qwen3vl_8b_bf16.safetensors` |
| Load CLIP | mixed, fp8 | `qwen3vl_8b_fp8_scaled.safetensors` |
| Load VAE | All | `qwen_image_2.1_vae_bf16.safetensors` |

Keep **weight_dtype** at **default** and use **qwen_image** as the CLIP type from your workflow. Start with batch size 1. For a fair comparison keep the prompt, seed, resolution, steps and sampler fixed. Compare the second run of each configuration to reduce the impact of initial loading. Check `~/image_model/ComfyUI/output` for saved images.

## If memory runs low

The BF16 weights together exceed your 23.98 GiB VRAM. Mixed precision also leaves little room for intermediate tensors if all weights are resident. Allow ComfyUI to move components between VRAM and system RAM. The integrated GPU's reported memory comes from the same 32 GB system RAM. Avoid forcing all weights onto the GPU. If you see a GPU out-of-memory error, stop the existing server and try this temporary launch without editing your normal launcher.

```bash
cd ~/image_model/ComfyUI
source .venv/bin/activate
HIP_VISIBLE_DEVICES=0 python main.py --enable-manager --lowvram \
  --listen 127.0.0.1 --port 8188
```

Monitor system memory with `free -h` in another SSH window. If Ubuntu kills the process, check system RAM and swap use before retrying. Lowering image resolution can reduce intermediate memory use. If FP8 causes a dtype error, switch the affected loader back to its BF16 file and retry.

## Model sources

[ChatR Labs BF16 and ComfyUI FP8](https://huggingface.co/chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized/tree/main) · [Comfy-Org encoders](https://huggingface.co/Comfy-Org/Qwen3-VL/tree/main/text_encoders) · [Shared VAE](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/blob/main/vae/qwen_image_2.1_vae_bf16.safetensors)
