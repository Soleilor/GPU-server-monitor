#!/usr/bin/env python3
import json, os, socket, subprocess, time, urllib.request
SERVER=os.environ.get('MONITOR_SERVER','http://127.0.0.1:8000')
ID=os.environ.get('MONITOR_ID',socket.gethostname())
# 网络文件系统在服务端不可达时会让 statvfs 无限阻塞，导致整个上报循环卡死
SKIP_FS_PREFIX=('nfs','cifs','smb','fuse','nfsd','autofs','rpc_pipefs')
def cpu_topology():
 threads=os.cpu_count() or 1
 cores=set(); physical=None; core=None
 try:
  with open('/proc/cpuinfo') as f:
   for line in list(f)+['\n']:
    if line.startswith('physical id'):
     physical=line.split(':',1)[1].strip()
    elif line.startswith('core id'):
     core=line.split(':',1)[1].strip()
    elif not line.strip():
     if physical is not None and core is not None: cores.add((physical,core))
     physical=None; core=None
 except OSError: pass
 return {'physical_cores':len(cores) or threads,'threads':threads}
CPU_TOPOLOGY=cpu_topology()
def gpu():
 try:
  out=subprocess.check_output(['nvidia-smi','--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu','--format=csv,noheader,nounits'],universal_newlines=True,timeout=3)
  rows=[]
  for line in out.splitlines():
   parts=[p.strip() for p in line.split(',')]
   if len(parts) != 6: continue
   try:
    rows.append({'index':int(parts[0]),'name':parts[1],'util':float(parts[2]),
                 'mem_used':int(float(parts[3])),'mem_total':int(float(parts[4])),
                 'temp':float(parts[5])})
   except (ValueError, TypeError):
    continue
  return rows
 except Exception:return []
def data():
 load=os.getloadavg()[0]; cpus=os.cpu_count() or 1
 with open('/proc/meminfo') as f: m={x.split(':')[0]:int(x.split()[1]) for x in f}
 total=m['MemTotal']/1048576; avail=m['MemAvailable']/1048576; used=total-avail
 disks=[]
 try:
  seen=set()
  with open('/proc/mounts') as f:
   for line in f:
    parts=line.split()
    if len(parts)<3: continue
    mount,fs=parts[1].replace('\\040',' '),parts[2]
    if mount in seen or fs in {'proc','sysfs','devtmpfs','devpts','tmpfs','cgroup','cgroup2','overlay','squashfs','pstore','debugfs','tracefs','configfs','fusectl','securityfs','efivarfs'}: continue
    if fs.startswith(SKIP_FS_PREFIX) or ':' in parts[0]: continue
    try:
     st=os.statvfs(mount); total_kb=st.f_blocks*st.f_frsize//1024; free_kb=st.f_bavail*st.f_frsize//1024
     if total_kb<=0: continue
     used_kb=total_kb-free_kb; seen.add(mount)
     disks.append({'mount':mount,'used_kb':used_kb,'total_kb':total_kb,'pct':round(used_kb*100/total_kb,1)})
    except OSError: pass
 except OSError: pass
 disks.sort(key=lambda x:(x['mount']!='/',x['mount']))
 return {'id':ID,'name':ID,'cpu':min(100,load/cpus*100),'physical_cores':CPU_TOPOLOGY['physical_cores'],'threads':CPU_TOPOLOGY['threads'],'mem_used':used,'mem_total':total,'mem_pct':used/total*100,'disks':disks,'gpus':gpu()}
while True:
 try:
  req=urllib.request.Request(SERVER+'/api/report',json.dumps(data()).encode(),{'Content-Type':'application/json'}); urllib.request.urlopen(req,timeout=5).read()
 except Exception: pass
 time.sleep(5)
