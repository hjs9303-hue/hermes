# OOM Debugging & Prevention — Hermes Stack

Diagnosis, systemd memory limits, swap tuning, and prevention for OOM kills.

## Symptom Recognition
```
systemd[1]: Killing process 12345 (python) with signal SIGKILL.
systemd[1]: hermes-dashboard.service: Main process exited, code=killed, status=9/KILL
```

In journalctl: `code=killed, status=9/KILL` = SIGKILL from OOM killer.

## Root Cause Analysis

### Check if OOM killed
```bash
# System log
grep -i kill /var/log/syslog | tail -20
# OR
grep -i oom /var/log/kern.log | tail -20

# dmesg (if accessible)
dmesg -T | grep -i -e kill -e oom -e memory
```

### Check process memory
```bash
# Top memory consumers
ps aux --sort=-%mem | head -20

# Specific service
systemctl status hermes-dashboard.service
# Shows: Memory: 238.1M (high: 800M, max: 1G, swap max: 512M)
```

### System memory state
```bash
free -h
# Shows available swap, memory pressure
```

## Common Culprits in Hermes Stack

| Process | Typical Memory | Problem |
|---------|---------------|---------|
| `youtube_pipeline.py batch` | 1.5-2.5GB | Unbounded video processing |
| `youtube_pipeline.py bridge` | 1.0-2.0GB | LLM batch processing |
| `dashboard/server.py` | 200-500MB | WebSocket + API caching |
| `validation_loop_runner.py` | 100-300MB | DB connections + price data |

## Prevention: Systemd Memory Limits

### Apply to ALL long-running services
```ini
[Service]
MemoryMax=1G        # Hard limit (OOM kill at this point)
MemoryHigh=800M     # Soft throttle (memory reclaim starts)
MemorySwapMax=512M  # Swap cap
```

### Recommended Limits by Service

| Service | MemoryMax | MemoryHigh | MemorySwapMax | Rationale |
|---------|-----------|------------|---------------|-----------|
| hermes-dashboard | 1G | 800M | 512M | WebSocket + API + static files |
| youtube-batch | 2G | 1.5G | 1G | Video processing spikes |
| youtube-bridge | 2G | 1.5G | 1G | LLM batch + video metadata |
| validation-runner | 1G | 800M | 512M | DB + price data |
| antigravity bots | 512M | 400M | 256M | Lightweight CLI |

### How Limits Work
- **MemoryMax**: Hard limit → OOM kill if exceeded (but controlled, logged)
- **MemoryHigh**: Throttle point → kernel reclaims pages aggressively
- **MemorySwapMax**: Swap cap → prevents swap thrashing

## Swap Tuning

### Check current swap
```bash
swapon --show
free -h
```

### Recommended: 1.5-2x RAM for servers with burst workloads
```bash
# 14GB RAM → 15-20GB swap
sudo fallocate -l 16G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile

# Persist
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### Swappiness (lower = less swap, more RAM pressure)
```bash
# Current
cat /proc/sys/vm/swappiness
# Default 60, lower to 10-30 for server workloads
echo 20 | sudo tee /proc/sys/vm/swappiness
echo 'vm.swappiness=20' | sudo tee -a /etc/sysctl.conf
```

## Monitoring & Alerts

### Check memory pressure
```bash
# Memory pressure indicator
cat /proc/pressure/memory

# Output example:
# some avg10=0.00 avg60=0.00 avg300=0.00 total=12345
# full avg10=0.00 avg60=0.00 avg300=0.00 total=0
# > 0% = memory pressure
```

### systemd Memory Accounting
```bash
# Per-service memory
systemctl status hermes-dashboard.service
# Shows: Memory: 238.1M (high: 800M, max: 1G, swap max: 512M)

# All services
systemd-cgtop
```

## Quick Fix Checklist

When OOM kill detected:
1. [ ] Identify killed service (`journalctl -u <service>`)
2. [ ] Check current memory usage (`free -h`, `ps aux --sort=-%mem`)
3. [ ] Add/verify systemd memory limits (`MemoryMax`, `MemoryHigh`, `MemorySwapMax`)
4. [ ] Increase swap if needed (`fallocate`, `swapon`)
5. [ ] Lower swappiness (`vm.swappiness=20`)
6. [ ] Restart service (`sudo systemctl restart <service>`)
7. [ ] Verify limits active (`systemctl status <service>` shows limits)
8. [ ] Monitor for 24h (`journalctl -u <service> -f`)

## Service-Specific Fixes

### Dashboard OOM
- Limit WebSocket clients (max 100)
- Reduce API cache TTL
- Enable `MemoryMax=1G`

### YouTube Pipeline OOM
- Reduce batch `--limit` (20 → 10)
- Process videos sequentially, not parallel
- Enable `MemoryMax=2G`

### Validation Runner OOM
- Close DB connections explicitly
- Limit price history fetch
- Enable `MemoryMax=1G`

## Debugging Commands
```bash
# Live memory watch
watch -n 2 'free -h && echo "---" && ps aux --sort=-%mem | head -10'

# Memory map of process
cat /proc/<PID>/smaps | grep -E "^(Size|Rss|Pss|Shared)" | head -20

# systemd memory cgroup
cat /sys/fs/cgroup/system.slice/hermes-dashboard.service/memory.current
cat /sys/fs/cgroup/system.slice/hermes-dashboard.service/memory.max
```