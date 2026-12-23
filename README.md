# GPU Server Monitor

A lightweight, dependency-free server resource monitor written in Python 3 standard library.

The server exposes a live web dashboard on port `8000`; each client reports CPU, memory, local disk usage and NVIDIA GPU metrics every 5 seconds. Nodes whose last report is older than 10 seconds are automatically removed from the dashboard.

## Features

- Live web dashboard, auto-refresh every 5 seconds (CPU / memory / disks / per-GPU utilization, VRAM, temperature)
- CPU physical core / thread topology from `/proc/cpuinfo`
- Disk usage per local mount point (network filesystems are skipped to avoid hangs)
- Optional GPU collection via `nvidia-smi` (works without it too)
- No third-party Python packages required
- Crash recovery via `cron` + `flock`

## Files

| File | Description |
|---|---|
| `server.py` | HTTP server + embedded dashboard, `GET /api/status`, `POST /api/report` |
| `agent.py` | Client collector, reports every 5 seconds |
| `crontab.example` | Example cron entries for server and client |
| `.gitignore` | Ignores Python caches, logs, OS files |

## Quick start

### Server

```bash
mkdir -p /opt/server-monitor
cp server.py agent.py /opt/server-monitor/
python3 -u /opt/server-monitor/server.py
```

Open `http://<server-ip>:8000` in a browser. The dashboard shows a green dot for nodes reporting within 8 seconds and a red dot for stale nodes.

### Client

```bash
mkdir -p /opt/server-monitor
cp agent.py /opt/server-monitor/
MONITOR_SERVER=http://<server-ip>:8000 MONITOR_ID=node-01 \
  python3 -u /opt/server-monitor/agent.py
```

Or add to `crontab -e` so it runs automatically (see `crontab.example`):

```cron
* * * * * MONITOR_SERVER=http://<server-ip>:8000 MONITOR_ID=node-01 /usr/bin/flock -n /tmp/server-monitor-agent.lock /usr/bin/python3 -u /opt/server-monitor/agent.py >>/opt/server-monitor/agent.log 2>&1
```

### Configuration

Both scripts are configured through environment variables:

| Variable | Used by | Default | Description |
|---|---|---|---|
| `MONITOR_SERVER` | `agent.py` | `http://127.0.0.1:8000` | Server URL to POST reports to |
| `MONITOR_ID` | `agent.py` | `socket.gethostname()` | Node name displayed on the dashboard; set explicitly when hostnames collide |

Server listen address and port are defined at the bottom of `server.py` (`0.0.0.0:8000`).

## API

- `GET /` — dashboard HTML
- `GET /api/status` — JSON object keyed by node ID; entries contain `id`, `name`, `ts`, `cpu`, `physical_cores`, `threads`, `mem_used`, `mem_total`, `mem_pct`, `disks[]`, `gpus[]`
- `POST /api/report` — client report JSON (`id` and `name` required), responds `204`

Metric notes:
- `cpu`: `load1 / CPU threads * 100`, capped at 100%
- `mem_used` / `mem_total`: GB, from `/proc/meminfo` (`MemTotal - MemAvailable`)
- `disks`: local mount points with used/total KB and usage percentage
- `gpus`: per-GPU `index`, `name`, `util` (%), `mem_used` / `mem_total` (MB), `temp` (°C) from `nvidia-smi`

## Troubleshooting

**A node disappears from the dashboard:**

1. Check connectivity from the client: `curl -s http://<server-ip>:8000/api/status`, and test a report with `curl -X POST -H 'Content-Type: application/json' -d '{"id":"test","name":"test"}' http://<server-ip>:8000/api/report` (expect `204`).
2. Check the collector process: `ps -eo pid,stat,cmd | grep 'agent[.]py'`.
3. Check for a stuck NFS / network mount: `cat /proc/<pid>/wchan`. If it shows `rpc_wait_bit_killable` with state `D`, the process is blocked in `statvfs` on a network filesystem. This version skips `nfs`, `cifs`, `smb`, `fuse`, `nfsd`, `autofs`, `rpc_pipefs` and devices containing `:`, so restarting the agent resolves it.
4. Verify the cron entry with `crontab -l` (a full root disk can prevent crontab from saving).
5. Restart safely (avoid `pkill -f` matching your own SSH command line):

```bash
pkill -9 -u <user> -f 'server-monitor/agent[.]py'
nohup setsid /usr/bin/flock -n /tmp/server-monitor-agent.lock /usr/bin/python3 -u /opt/server-monitor/agent.py >>/opt/server-monitor/agent.log 2>&1 </dev/null &
```

## License

MIT
