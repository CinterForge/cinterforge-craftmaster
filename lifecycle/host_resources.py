"""Lightweight, read-only host measurements for the existing management service.

Memory is host physical memory; per-server values are resident process-tree
estimates, not JVM heap sizes. No extra dependency or process is installed.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time


def _command(*args):
    return subprocess.check_output(args, text=True, timeout=2, stderr=subprocess.DEVNULL)


def _linux_memory():
    values = {k: int(v)*1024 for k,v in re.findall(r'^(\w+):\s+(\d+)\s+kB', Path('/proc/meminfo').read_text(), re.M)}
    return values['MemTotal'], values['MemAvailable']


def _mac_memory():
    total = int(_command('sysctl','-n','hw.memsize'))
    raw = _command('vm_stat')
    size = int(re.search(r'page size of (\d+) bytes',raw)[1])
    pages = {k:int(v) for k,v in re.findall(r'^(Pages [^:]+):\s+(\d+)\.',raw,re.M)}
    return total, size*sum(pages[k] for k in ('Pages free','Pages inactive','Pages speculative'))


def _windows_memory():
    class Memory(ctypes.Structure):
        _fields_ = [('length',ctypes.c_ulong),('load',ctypes.c_ulong)] + [(k,ctypes.c_ulonglong) for k in ('total','available','page_total','page_available','virtual_total','virtual_available','extended_available')]
    status=Memory(); status.length=ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError('GlobalMemoryStatusEx failed')
    return status.total,status.available


def _memory():
    if sys.platform.startswith('linux'): return _linux_memory()
    if sys.platform=='darwin': return _mac_memory()
    if sys.platform=='win32': return _windows_memory()
    raise OSError('Unsupported operating system')


def _cpu_ticks():
    """Return cumulative busy and total ticks, never a load-average proxy."""
    if sys.platform.startswith('linux'):
        fields=Path('/proc/stat').read_text().splitlines()[0].split()
        if fields[0]!='cpu': raise ValueError('Missing aggregate CPU counters')
        # Guest ticks are already included in user/nice.
        ticks=list(map(int,fields[1:9])); total=sum(ticks)
        return total-ticks[3]-ticks[4],total
    if sys.platform=='darwin':
        lib=ctypes.CDLL('/usr/lib/libSystem.B.dylib')
        lib.mach_host_self.restype=ctypes.c_uint
        lib.host_statistics.argtypes=[ctypes.c_uint,ctypes.c_int,ctypes.POINTER(ctypes.c_uint),ctypes.POINTER(ctypes.c_uint)]
        ticks=(ctypes.c_uint*4)(); count=ctypes.c_uint(4)
        if lib.host_statistics(lib.mach_host_self(),3,ticks,ctypes.byref(count)) or count.value!=4:
            raise OSError('host_statistics failed')
        return ticks[0]+ticks[1]+ticks[3],sum(ticks)
    if sys.platform=='win32':
        idle,kernel,user=(ctypes.c_ulonglong() for _ in range(3))
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle),ctypes.byref(kernel),ctypes.byref(user)):
            raise OSError('GetSystemTimes failed')
        total=kernel.value+user.value
        return total-idle.value,total
    raise OSError('Unsupported operating system')


def _processes():
    """One process snapshot (pid, parent pid, RSS bytes) for both editions."""
    if sys.platform=='win32':
        # Toolhelp snapshot avoids spawning PowerShell/WMI every five seconds.
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        psapi=ctypes.WinDLL('psapi',use_last_error=True)
        class Entry(ctypes.Structure):
            _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),('heap',ctypes.c_size_t),('module',w.DWORD),('threads',w.DWORD),('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),('exe',w.WCHAR*260)]
        class Counters(ctypes.Structure):
            _fields_=[('size',w.DWORD),('faults',w.DWORD)]+[(n,ctypes.c_size_t) for n in ('peak','rss','quota_peak','quota','nonpaged_peak','nonpaged','pagefile','peak_pagefile')]
        kernel.CreateToolhelp32Snapshot.argtypes=[w.DWORD,w.DWORD];kernel.CreateToolhelp32Snapshot.restype=w.HANDLE
        kernel.Process32FirstW.argtypes=[w.HANDLE,ctypes.POINTER(Entry)];kernel.Process32FirstW.restype=w.BOOL
        kernel.Process32NextW.argtypes=kernel.Process32FirstW.argtypes;kernel.Process32NextW.restype=w.BOOL
        kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
        kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
        psapi.GetProcessMemoryInfo.argtypes=[w.HANDLE,ctypes.POINTER(Counters),w.DWORD];psapi.GetProcessMemoryInfo.restype=w.BOOL
        snap=kernel.CreateToolhelp32Snapshot(2,0)
        if snap in (None,ctypes.c_void_p(-1).value): raise OSError('Process snapshot failed')
        result={}
        try:
            entry=Entry();entry.size=ctypes.sizeof(entry)
            valid=kernel.Process32FirstW(snap,ctypes.byref(entry))
            while valid:
                rss=None
                handle=kernel.OpenProcess(0x1000,False,entry.pid)
                if handle:
                    try:
                        counters=Counters();counters.size=ctypes.sizeof(counters)
                        if psapi.GetProcessMemoryInfo(handle,ctypes.byref(counters),counters.size):rss=counters.rss
                    finally:kernel.CloseHandle(handle)
                result[entry.pid]=(entry.parent,rss)
                valid=kernel.Process32NextW(snap,ctypes.byref(entry))
        finally:kernel.CloseHandle(snap)
        return result
    result={}
    for line in _command('ps','-axo','pid=,ppid=,rss=').splitlines():
        try:
            pid,parent,rss=map(int,line.split());result[pid]=(parent,rss*1024)
        except ValueError:continue
    return result


def _tree_bytes(rows, root):
    if root not in rows:return None
    seen={root}; pending=[root]; total=0
    children={}
    for pid,(parent,_) in rows.items():children.setdefault(parent,[]).append(pid)
    while pending:
        pid=pending.pop(); rss=rows[pid][1]
        if rss is None:return None
        total+=rss
        for child in children.get(pid,[]):
            if child not in seen:seen.add(child);pending.append(child)
    return total


def _attempt(fn):
    try:return fn()
    except (OSError,ValueError,KeyError,IndexError,AttributeError,TypeError,subprocess.SubprocessError):return None


class HostResources:
    def __init__(self, world_volume, pids, *, interval=5):
        self.world_volume=world_volume;self.pids=pids;self.interval=interval
        self.lock=threading.Lock();self.last=None;self.sampled=None;self.previous_cpu=None

    def snapshot(self):
        with self.lock:
            now=time.monotonic()
            if self.last is not None and now-self.sampled<self.interval:return self.last
            memory=_attempt(_memory)
            if memory and memory[0]>0:
                total,available=memory;available=max(0,min(total,available))
                memory={'total':total,'available':available,'used':total-available,'estimated':sys.platform=='darwin'}
            else:memory=None
            ticks=_attempt(_cpu_ticks); percent=None
            if ticks and self.previous_cpu:
                busy=ticks[0]-self.previous_cpu[0]; total=ticks[1]-self.previous_cpu[1]
                if total>0 and 0<=busy<=total:percent=round(100*busy/total,1)
            self.previous_cpu=ticks
            disk=_attempt(lambda:shutil.disk_usage(self.world_volume() if callable(self.world_volume) else self.world_volume))
            storage={'total':disk.total,'used':disk.used,'available':disk.free} if disk and disk.total>0 else None
            pids=_attempt(self.pids) or {}; processes=_attempt(_processes) if any(isinstance(p,int) and p>1 for p in pids.values()) else None
            servers={}
            for edition in ('java','bedrock'):
                pid=pids.get(edition)
                # 0 = stopped; None = unable to determine or VM memory unavailable.
                servers[edition]={'state':'stopped' if pid==0 else 'unavailable' if not isinstance(pid,int) or pid<=1 else 'running',
                                  'resident':0 if pid==0 else _tree_bytes(processes,pid) if processes and isinstance(pid,int) and pid>1 else None}
            self.last={'sampled_at':time.time(),'memory':memory,'cpu':{'percent':percent,'cores':os.cpu_count()},'storage':storage,'servers':servers}
            self.sampled=time.monotonic()
            return self.last


# A small self-contained addition to the actual report, including older verified
# release HTML. Existing world cards, controls and shared report JS are untouched.
_PANEL=b'''<style>
#host-resources{margin:8px 0 12px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,175px),1fr));gap:9px 16px;font-size:.78rem;color:#bcd0e2}
.admin-panel #host-resources{margin:22px 0 0;padding-top:16px;border-top:1px solid #344c65;grid-template-columns:1fr;gap:13px}
.resource-strip #host-resources{margin:7px 0 9px;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px 20px}.resource-strip #host-resources .resource-title{font-size:.75rem}.resource-strip #host-resources .resource-track{margin:3px 0 1px}@media(max-width:760px){.resource-strip #host-resources{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px 12px}}
#host-resources .resource-title{grid-column:1/-1;display:flex;justify-content:space-between;gap:8px;align-items:center;color:#edf4fb}
#host-resources .resource-line{display:flex;justify-content:space-between;gap:8px;color:#edf4fb;font-variant-numeric:tabular-nums}
#host-resources .resource-line strong{font-weight:600}#host-resources small{display:block;margin-top:2px;font-size:.75rem}
#host-resources .resource-track{height:5px;background:#354b60;border-radius:4px;margin:5px 0 2px;overflow:hidden}
#host-resources .resource-fill{height:100%;width:0;background:#65ba91}#host-resources .resource-fill.warn{background:#eab66d}#host-resources .resource-fill.high{background:#ed8383}
#host-resources[data-stale] .resource-fill{background:#8293a3}
.resource-strip #host-resources{margin:3px 0;gap:4px 16px;align-items:center}.resource-strip #host-resources .resource-title{display:none}.resource-strip #host-resources small{display:none}.resource-strip #host-resources .resource-track{height:3px;margin:2px 0 0}.resource-strip #host-resources .resource-line{font-size:.72rem;white-space:nowrap}.resource-strip #host-resources .resource-line+ .resource-line{margin-top:1px!important}
.admin-panel .resource-strip #host-resources{margin:4px 0;padding:0;border:0;grid-template-columns:1fr;gap:3px}.admin-panel .resource-strip #host-resources .resource-line{font-size:.68rem;gap:3px;white-space:normal}.admin-panel .resource-strip #host-resources .resource-track{height:2px;margin:1px 0}
</style><section id="host-resources" aria-label="Server resources">
<div class="resource-title"><strong>Server resources</strong><small id="resource-state">Connecting...</small></div>
<div><div class="resource-line"><strong>RAM</strong><span id="resource-ram">--</span></div><div class="resource-track"><div id="resource-ram-bar" class="resource-fill"></div></div><small id="resource-ram-detail">Available: --</small></div>
<div><div class="resource-line"><strong>CPU</strong><span id="resource-cpu">--</span></div><div class="resource-track"><div id="resource-cpu-bar" class="resource-fill"></div></div><small id="resource-cpu-detail">Logical cores: --</small></div>
<div><div class="resource-line"><strong>World storage</strong><span id="resource-disk">--</span></div><div class="resource-track"><div id="resource-disk-bar" class="resource-fill"></div></div><small id="resource-disk-detail">Available: --</small></div>
<div title="Approximate resident memory of each server process tree; shared pages may be counted more than once"><div class="resource-line"><strong>Java RAM</strong><span id="resource-java">--</span></div><div class="resource-line" style="margin-top:7px"><strong>Bedrock RAM</strong><span id="resource-bedrock">--</span></div><small>Process memory estimate</small></div>
</section>'''
_SCRIPT=b'''<script>(()=>{'use strict';const $=id=>document.getElementById('resource-'+id),panel=document.getElementById('host-resources');
const finite=n=>typeof n==='number'&&Number.isFinite(n)&&n>=0;
const size=n=>!finite(n)?'Unavailable':n>=1073741824?(n/1073741824).toFixed(1)+' GiB':(n/1048576).toFixed(0)+' MiB';
function bar(id,p){const el=$(id+'-bar');el.style.width=(finite(p)?Math.min(100,p):0)+'%';el.classList.toggle('warn',finite(p)&&p>=75&&p<90);el.classList.toggle('high',finite(p)&&p>=90);}
function capacity(id,value){$(id).textContent=value?size(value.used)+' / '+size(value.total):'Unavailable';$(id+'-detail').textContent='Available: '+(value?size(value.available):'Unavailable')+(value?.estimated?' (estimate)':'');bar(id,value&&value.total>0?100*value.used/value.total:null);$(id).parentElement.parentElement.title=$(id+'-detail').textContent;}
let pending=false;async function refresh(){if(pending)return;pending=true;const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);
try{const res=await fetch('/api/craftmaster/resources',{cache:'no-store',credentials:'same-origin',signal:controller.signal});if(!res.ok)throw Error('HTTP '+res.status);const data=await res.json();if(!finite(data.sampled_at))throw Error('Invalid sample');capacity('ram',data.memory);capacity('disk',data.storage);const cpu=data.cpu||{};$('cpu').textContent=finite(cpu.percent)?cpu.percent.toFixed(1)+'%':'Measuring / unavailable';$('cpu-detail').textContent='Logical cores: '+(finite(cpu.cores)?cpu.cores:'Unavailable');bar('cpu',cpu.percent);$('cpu').parentElement.parentElement.title=$('cpu-detail').textContent;
for(const edition of ['java','bedrock']){const item=data.servers?.[edition];$(edition).textContent=item?.state==='stopped'?'Stopped':size(item?.resident);}
panel.removeAttribute('data-stale');$('state').textContent='Live - '+new Date(data.sampled_at*1000).toLocaleTimeString();panel.title=$('state').textContent;}
catch(e){panel.setAttribute('data-stale','');$('state').textContent='Resource data unavailable - retrying';panel.title=$('state').textContent;}finally{clearTimeout(timer);pending=false;}}
void refresh();setInterval(refresh,5000);})();</script>'''


def add_panel(html):
    if b'id="host-resources"' in html:return html
    if b'</body>' not in html:return html
    if b'<!-- host-resources -->' in html:
        return html.replace(b'<!-- host-resources -->',_PANEL,1).replace(b'</body>',_SCRIPT+b'</body>',1)
    if b'<div class="summary">' not in html:return html
    return html.replace(b'<div class="summary">',_PANEL+b'<div class="summary">',1).replace(b'</body>',_SCRIPT+b'</body>',1)
