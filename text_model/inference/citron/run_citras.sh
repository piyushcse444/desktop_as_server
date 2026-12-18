cd ~/model_learning/engines/citron

model_dir="$HOME/model_learning/models/gguf/qwen4/uncensored/sc117/UD-IQ4_XS"
draft_file="$HOME/model_learning/models/gguf/qwen4/drafters/Qwen4-35B-A3B-DFlash2-Q8_0.gguf"

ruby -I "$PWD/.tools/webrick-1.9.2/lib" bin/citron \
  --listen ai-desktop.local:8003 \
  --model "$model_dir/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf" \
  --model-id "Qwen4-35B-A3B" \
  --context-size 250000 \
  --mmproj "$model_dir/mmproj-BF16.gguf" \
  --draft "$draft_file" \
  --cache-sessions 4 \
  --cache-storage ram \
  --cache-size 8192 \
  --reasoning high \
  --temperature 1.0 \
  --reasoning-temperature 1.0 \
  --top-p 0.95 \
  --top-k 20 \
  --min-p 0 \
  --presence-penalty 0 \
  --repetition-penalty 1.0 \
  2>&1 | tee "$HOME/citron-manual.log"