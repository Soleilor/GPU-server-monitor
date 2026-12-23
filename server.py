#!/usr/bin/env python3
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NODES = {}
LOCK = threading.Lock()
NODE_TTL = 10
HTML = '''<!doctype html><meta charset="utf-8"><title>服务器监控</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#111827;margin:24px;color:#e5e7eb}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px}.card{background:#1f2937;border:1px solid #374151;border-radius:8px;padding:16px;box-shadow:0 2px 8px #0004}.ok{color:#22c55e}.bad{color:#ef4444}.bar{height:8px;background:#374151;border-radius:3px;overflow:hidden;margin-top:4px}.fill{height:100%;background:#22c55e;transition:width .4s,background .4s}.row{margin:10px 0}.gpu{border-top:1px solid #374151;padding:8px 0 2px;margin-top:6px;font-size:13px}.gpu b{color:#f9fafb}.gpu-head{display:flex;justify-content:space-between;gap:12px;align-items:center}.gpu-stat{flex:1;min-width:0}.gpu-label{display:flex;justify-content:space-between;color:#d1d5db;font-size:12px}.gpu-meta{color:#9ca3af;font-size:11px;margin-top:4px}.disk-section{border-top:1px solid #374151;padding-top:10px;margin-top:12px}.disk-grid{display:flex;gap:10px;overflow-x:auto;padding:2px 0 5px}.disk-card{flex:0 0 92px;text-align:center;background:#111827;border:1px solid #374151;border-radius:6px;padding:8px 6px;font-size:11px}.disk-icon{width:34px;height:24px;margin:0 auto 6px;border:2px solid #9ca3af;border-radius:3px;position:relative;box-sizing:border-box}.disk-icon:after{content:'';position:absolute;left:5px;right:5px;bottom:4px;border-bottom:2px solid #9ca3af}.disk-name{font-weight:600;color:#f9fafb;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.disk-meta{color:#9ca3af;margin-top:3px;white-space:nowrap}.disk-card .bar{height:5px;margin-top:6px}small{color:#9ca3af}
</style>
<h1>服务器资源监控</h1><p><small>每 5 秒刷新一次，更新时间：<span id="time">-</span></small></p><div id="grid" class="grid"></div>
<script>
function color(v){return v>=85?'#ef4444':v>=60?'#f59e0b':'#22c55e'}
function bar(v){v=Math.min(100,Math.max(0,v));return '<div class="bar"><div class="fill" style="width:'+v+'%;background:'+color(v)+'"></div></div>'}
function pct(v){return Number(v||0).toFixed(1)+'%'}
function size(kb){let n=Number(kb||0)/1048576;return n>=1024?(n/1024).toFixed(1)+' TB':n.toFixed(1)+' GB'}
async function refresh(){let d=await fetch('/api/status').then(r=>r.json());document.getElementById('time').textContent=new Date().toLocaleTimeString();document.getElementById('grid').innerHTML=Object.values(d).filter(s=>s&&s.id&&s.name).sort((a,b)=>a.name.localeCompare(b.name)).map(s=>{let age=(Date.now()/1000-s.ts);let disks=(s.disks||[]).map(x=>'<div class="disk-card"><div class="disk-icon"></div><div class="disk-name">'+x.mount+'</div><div class="disk-meta">'+pct(x.pct)+' · '+size(x.used_kb)+' / '+size(x.total_kb)+'</div>'+bar(x.pct)+'</div>').join('');let gpu=(s.gpus||[]).map(g=>{let mp=g.mem_used/g.mem_total*100;return '<div class="gpu"><div class="gpu-head"><b>GPU '+g.index+'</b><span>'+g.name+'</span><span style="color:'+color(g.util)+'">'+pct(g.util)+'</span><span>'+g.temp+'°C</span></div><div class="gpu-head"><div class="gpu-stat"><div class="gpu-label"><span>利用率</span><span>'+pct(g.util)+'</span></div>'+bar(g.util)+'</div><div class="gpu-stat"><div class="gpu-label"><span>显存</span><span>'+pct(mp)+' · '+g.mem_used+'/'+g.mem_total+' MB</span></div>'+bar(mp)+'</div></div></div>'}).join('');let topology=s.physical_cores&&s.threads?'<div class="gpu-meta">CPU：'+s.physical_cores+' 个物理核心 / '+s.threads+' 个线程</div>':'';return '<div class="card"><h2>'+s.name+' <span class="'+(age<8?'ok':'bad')+'">●</span></h2><div class="row">CPU '+pct(s.cpu)+' '+bar(s.cpu)+topology+'</div><div class="row">内存 '+s.mem_used.toFixed(1)+' / '+s.mem_total.toFixed(1)+' GB ('+pct(s.mem_pct)+') '+bar(s.mem_pct)+'</div>'+(disks?'<div class="disk-section"><div class="disk-grid">'+disks+'</div></div>':'')+(gpu || '<div class="gpu-meta">未检测到 GPU 数据</div>')+'<small>最后上报 '+age.toFixed(1)+' 秒前</small></div>'}).join('')}refresh();setInterval(refresh,5000)
</script>'''

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/status':
            now = time.time()
            with LOCK:
                for key, item in list(NODES.items()):
                    if not key or not item.get('id') or now-item.get('ts', 0) > NODE_TTL: del NODES[key]
                data = json.dumps(NODES).encode()
            self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(data)
        else:
            b=HTML.encode(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if self.path != '/api/report': self.send_error(404); return
        try: item=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))))
        except Exception: self.send_error(400); return
        if not isinstance(item,dict) or not item.get('id') or not item.get('name'): self.send_error(400,'id and name are required'); return
        item.pop('cores', None)
        item['ts']=time.time()
        with LOCK:
            previous=NODES.get(item['id'])
            if previous and not item.get('gpus') and previous.get('gpus'): item['gpus']=previous['gpus']
            if previous and not item.get('disks') and previous.get('disks'): item['disks']=previous['disks']
            if previous:
                for field in ('physical_cores','threads'):
                    if not item.get(field) and previous.get(field): item[field]=previous[field]
            NODES[item['id']]=item
        self.send_response(204); self.end_headers()
    def log_message(self,*a): pass
ThreadingHTTPServer(('0.0.0.0',8000),H).serve_forever()
