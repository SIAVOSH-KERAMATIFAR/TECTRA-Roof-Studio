import json, time, io, os, threading, re
from contextlib import contextmanager
from tectra_roof.contracts.project import identifier
from tectra_roof.core.version import version_tuple
_LOCK=threading.RLock()
_CLOCK=getattr(time,'monotonic',time.time)
_SECRET=re.compile(r'(?i)\b(password|passwd|token|secret|api[_ -]?key|authorization)\s*[:=]\s*[^\r\n,;]+')
class EventLog(object):
    """Local JSONL, process-wide lock, size-based retention. No telemetry."""
    def __init__(self,path,max_bytes=1048576,backups=3):
        if type(max_bytes) is not int or max_bytes<1 or type(backups) is not int or backups<1: raise ValueError('Invalid retention')
        self.path=os.path.abspath(path); self.max_bytes=max_bytes; self.backups=backups
    def write(self,level,module,version,operation,message,elapsed_ms=None,exception=None):
        if level not in ('DEBUG','INFO','WARNING','ERROR'): raise ValueError('Invalid log level')
        for v in (module,operation): identifier(v)
        version_tuple(version); identifier(message)
        event=dict(timestamp=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),level=level,module=module,module_version=version,operation=operation,message=_SECRET.sub(r'\1=[REDACTED]',message))
        if elapsed_ms is not None: event['elapsed_ms']=max(0,elapsed_ms)
        if exception is not None: event['exception_type']=type(exception).__name__
        line=json.dumps(event,ensure_ascii=True,allow_nan=False)
        with _LOCK:
            if os.path.exists(self.path) and os.path.getsize(self.path)+len(line)+1>self.max_bytes:
                for n in range(self.backups,0,-1):
                    src=self.path if n==1 else self.path+'.'+str(n-1); dst=self.path+'.'+str(n)
                    if os.path.exists(dst): os.remove(dst)
                    if os.path.exists(src): os.rename(src,dst)
            with io.open(self.path,'a',encoding='utf-8') as f: f.write(u'%s\n'%line)
    @contextmanager
    def measure(self,module,version,operation):
        start=_CLOCK()
        try: yield
        except Exception as e:
            try: self.write('ERROR',module,version,operation,'Operation failed',(_CLOCK()-start)*1000,e)
            except Exception: pass # preserve original operation exception
            raise
        else: self.write('INFO',module,version,operation,'Operation completed',(_CLOCK()-start)*1000)
