"""Durable fail-closed model-operation sentinel, held under the deployment lock."""
import os
import json
import uuid

NAME='a007-model-operation.json'
class OperationGuard(object):
    def __init__(self,folder):
        if not os.path.isabs(folder) or not os.path.isdir(folder): raise ValueError('Valid private local directory required')
        self.path=os.path.join(folder,NAME); self.nonce=None
    def check(self):
        if os.path.lexists(self.path): raise RuntimeError('Unresolved TECTRA model operation; independent recovery review required')
    def begin(self):
        self.check()
        nonce=uuid.uuid4().hex; raw=json.dumps({'schema':1,'operation':nonce,'status':'unresolved'},sort_keys=True).encode('ascii')
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0),0o600)
        try:
            if os.write(fd,raw)!=len(raw): raise IOError('Model-operation marker write incomplete')
            os.fsync(fd)
        finally: os.close(fd)
        self.nonce=nonce
    def finish(self,terminal):
        if terminal is not True: return
        if not self.nonce or os.path.islink(self.path): raise RuntimeError('Model-operation marker identity unavailable')
        with open(self.path,'rb') as f: raw=f.read(4097)
        if len(raw)>4096 or json.loads(raw.decode('ascii'))!={'schema':1,'operation':self.nonce,'status':'unresolved'}:
            raise RuntimeError('Model-operation marker changed; retain for review')
        os.remove(self.path); self.nonce=None

def safe_rollback_observed(adapter):
    if adapter.recovery_status(): return False
    history=adapter.operation_history()
    return all(r['host_status'] in ('RolledBack','Uninitialized') and r['recovery'] in ('none','resolved')
               and r['outcome']!='success' for r in history)
