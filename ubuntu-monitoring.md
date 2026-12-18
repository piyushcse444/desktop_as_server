# Ubuntu 24.04 monitoring over SSH

Ryzen 7 9700X · 32 GB RAM · 1 TB NVMe · RX 7900 XTX 24 GB

Run on Ubuntu. Press **Ctrl+C** to stop live updates.

## SSD

```bash
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS
df -h / "$HOME"
df -h
```

Read partition sizes in lsblk to see space assigned to Ubuntu and Windows. In df, check Size, Used, Avail and Use%. Count identical filesystems only once.

For unallocated space outside partitions, confirm the disk name above and look for Free Space rows.

```bash
sudo parted /dev/nvme0n1 print free
```

## RAM

```bash
free -h
watch -n 1 free -h
```

The Mem row shows total, used and free RAM. **Available** includes reclaimable memory and is the better estimate for loading another model without swapping.

## CPU

```bash
top
```

Read **id** for idle percentage. With 82% idle, 18% is non-idle. Check **wa** for I/O wait. Press **1** for logical CPUs and **q** to quit.

## AMD GPU and VRAM without ROCm

Identify both GPUs by PCI address.

```bash
lspci -D | grep -Ei 'VGA|Display|3D controller'
```

Paste the whole block for live readings. Match the PCI address to the RX 7900 XTX. The integrated GPU uses system memory.

```bash
watch -n 1 '
for gpu in /sys/class/drm/card[0-9]*/device; do
    [ -r "$gpu/mem_info_vram_total" ] || continue
    [ -r "$gpu/mem_info_vram_used" ] || continue
    total=$(cat "$gpu/mem_info_vram_total")
    used=$(cat "$gpu/mem_info_vram_used")
    echo "GPU $(basename "$(readlink -f "$gpu")")"
    echo "Total VRAM $((total/1048576)) MiB"
    echo "Used VRAM  $((used/1048576)) MiB"
    echo "Free VRAM  $(((total-used)/1048576)) MiB"
    if [ -r "$gpu/gpu_busy_percent" ]; then
        echo "GPU busy   $(cat "$gpu/gpu_busy_percent")%"
    else
        echo "GPU busy   unavailable"
    fi
    echo
done'
```

A loaded model may occupy VRAM even when the GPU is idle between requests.

## Optional ROCm commands

If rocm-smi is installed, run these individually.

```bash
rocm-smi --showuse
rocm-smi --showmeminfo vram
rocm-smi --showtemp --showpower
watch -n 1 rocm-smi
```

## Live dashboards

Install once on Ubuntu.

```bash
sudo apt update
sudo apt install btop nvtop htop
```

| SSH session | Command | Monitor |
|---|---|---|
| First | `btop` | CPU, RAM, disks and network |
| Second | `nvtop` | GPU utilization, VRAM and processes |
| Optional | `htop` | CPU and memory by process |

Press **q** to exit each dashboard.
