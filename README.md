# GPU 服务器资源监控

一个零第三方依赖的 Python 3 服务器监控工具：服务端在 `8000` 端口提供实时 Web 页面，各客户端每 5 秒上报一次 CPU、内存、本地磁盘和 NVIDIA GPU 状态；服务端只保留 10 秒内的上报，超时节点自动从页面消失。

## 文件说明

| 文件 | 用途 |
|---|---|
| `server.py` | 服务端：HTTP 服务 + 内置 Web 页面 + `/api/status`、`/api/report` |
| `agent.py` | 客户端：采集本机指标并每 5 秒上报 |
| `.gitignore` | 忽略缓存、日志和系统文件 |
| `LICENSE` | MIT 许可证 |

---

## 快速开始

下面假设监控服务器 IP 为 `192.168.1.10`，请先把它改成你自己的地址。以下均在 Linux 上执行，只需要 Python 3。

### 第 1 步：部署服务端（选一台常开机器）

```bash
# 在监控服务器上
mkdir -p /opt/server-monitor
cd /opt/server-monitor
# 把 server.py（以及 agent.py，如果这台机器也要被监控）放到该目录

python3 -u server.py
```

此时打开 `http://192.168.1.10:8000` 应该能看到「服务器资源监控」页面（暂时还没有节点）。服务端监听 `0.0.0.0:8000`，如需改端口，修改 `server.py` 最后一行的 `ThreadingHTTPServer(('0.0.0.0', 8000), H)`。

### 第 2 步：部署客户端（每台需要监控的机器）

```bash
# 在每一台被监控的机器上
mkdir -p /opt/server-monitor
cd /opt/server-monitor
# 把 agent.py 放到该目录

# 先前台跑一次验证（-u 关闭缓冲，Ctrl+C 退出）
MONITOR_SERVER=http://192.168.1.10:8000 MONITOR_ID=node-01 python3 -u agent.py
```

回到监控页面，几秒内应出现名为 `node-01` 的卡片，绿点表示正常。

- `MONITOR_SERVER`：服务端地址，默认 `http://127.0.0.1:8000`，**客户端必须显式指定**
- `MONITOR_ID`：节点显示名，默认取主机名 `socket.gethostname()`；主机名重复或想自定义名称时设置它

有 NVIDIA GPU 且驱动正常时会自动显示每张卡的利用率、显存、温度（依赖 `nvidia-smi`）；没有 GPU 的机器显示「未检测到 GPU 数据」，不影响其他指标。

### 第 3 步：配置后台运行与自动重启

推荐用 `cron` + `flock`（`flock` 保证同一节点不会跑出多个采集进程）。执行 `crontab -e`，加入：

```cron
# 服务端机器上（同时监控本机时再加采集端那一行）
* * * * * /usr/bin/flock -n /tmp/server-monitor-server.lock /usr/bin/python3 -u /opt/server-monitor/server.py >>/opt/server-monitor/server.log 2>&1
* * * * * /usr/bin/flock -n /tmp/server-monitor-agent.lock /usr/bin/python3 -u /opt/server-monitor/agent.py >>/opt/server-monitor/agent.log 2>&1

# 客户端机器上（MONITOR_ID 改成这台机器的名字）
* * * * * MONITOR_SERVER=http://192.168.1.10:8000 MONITOR_ID=node-01 /usr/bin/flock -n /tmp/server-monitor-agent.lock /usr/bin/python3 -u /opt/server-monitor/agent.py >>/opt/server-monitor/agent.log 2>&1
```

也可以用 systemd 管理（任选其一，不要和 cron 同时用，以免重复启动）。新建 `/etc/systemd/system/server-monitor-agent.service`：

```ini
[Unit]
Description=GPU Server Monitor Agent
After=network-online.target

[Service]
Type=simple
Environment=MONITOR_SERVER=http://192.168.1.10:8000
Environment=MONITOR_ID=node-01
ExecStart=/usr/bin/python3 -u /opt/server-monitor/agent.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now server-monitor-agent
systemctl status server-monitor-agent
```

---

## 接口与数据字段

| 接口 | 说明 |
|---|---|
| `GET /` | 监控页面（每 5 秒自动刷新） |
| `GET /api/status` | 返回当前在线节点的 JSON，键为节点 ID；超过 10 秒未上报的节点会被清除 |
| `POST /api/report` | 客户端上报接口，JSON 必须含 `id` 和 `name`，成功返回 `204` |

上报字段：
- `cpu`：`load1 / CPU 线程数 × 100`，上限 100%
- `physical_cores` / `threads`：CPU 物理核心数与线程数
- `mem_used` / `mem_total` / `mem_pct`：内存使用量、总量（GB）与百分比，取自 `/proc/meminfo`
- `disks[]`：每个本地挂载点的 `mount`、`used_kb`、`total_kb`、`pct`
- `gpus[]`：每张 GPU 的 `index`、`name`、`util`、`mem_used`、`mem_total`（MB）、`temp`（°C）

页面上的圆点：绿色 = 8 秒内收到上报，红色 = 超时未上报。

---

## 验证与排障

**1. 检查服务端是否正常**

```bash
curl -s http://192.168.1.10:8000/api/status
```

**2. 检查客户端能否连通并上报**

```bash
curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"id":"test","name":"test"}' \
  http://192.168.1.10:8000/api/report
# 返回 204 表示接口可用
```

**3. 节点在页面上消失**

按顺序排查：

1. 防火墙/安全组是否放行客户端到服务端 `8000` 端口的出站 HTTP。
2. 采集进程是否存在：`ps -eo pid,stat,cmd | grep 'agent[.]py'`
3. 是否卡在 NFS / 网络挂载：`cat /proc/<pid>/wchan`。若显示 `rpc_wait_bit_killable` 且状态为 `D`，说明进程阻塞在网络文件系统的 `statvfs` 上。本版本已跳过 `nfs`、`cifs`、`smb`、`fuse`、`nfsd`、`autofs`、`rpc_pipefs` 及设备名含 `:` 的挂载，重启采集端即可恢复。
4. 定时任务是否生效：`crontab -l | grep server-monitor`（根分区写满时 crontab 会报 `No space left on device` 而保存失败）。
5. 重启采集端（注意：`pkill -f` 的模式不要匹配到自己的 SSH 命令行，所以用 `[.]py` 这种写法）：

```bash
pkill -9 -f 'server-monitor/agent[.]py'
nohup setsid /usr/bin/flock -n /tmp/server-monitor-agent.lock \
  /usr/bin/python3 -u /opt/server-monitor/agent.py \
  >>/opt/server-monitor/agent.log 2>&1 </dev/null &
```

## 安全提示

服务端没有内置认证，HTTP 明文传输，建议只部署在可信内网；若要暴露到公网，请放在反向代理后面并加上 HTTPS 与访问控制。

## 许可证

MIT
