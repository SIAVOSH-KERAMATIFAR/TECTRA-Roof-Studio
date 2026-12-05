"""Revit transaction policy, tested using injected mocks only.
One process/engine registry keyed by live Document object identity. Host must supply
an API context predicate; canonical wrapper identity across engines is Phase 01.
"""
import threading, uuid
from tectra_roof.core.transactions import OperationState, TransactionPendingError, TransactionRecoveryError

class DocumentCoordinator(object):
    """Strong reference while unresolved; empty coordinators removed deterministically."""
    _lock=threading.RLock()
    _documents={}
    @classmethod
    def stack(cls,document,create=False):
        key=id(document)
        if key not in cls._documents:
            if not create: return []
            cls._documents[key]=(document,[])
        return cls._documents[key][1]
    @classmethod
    def prune(cls,document):
        key=id(document)
        if key in cls._documents and not cls._documents[key][1]: del cls._documents[key]

class RevitAdapter(object):
    def __init__(self,document,db,context_check=None):
        self.document,self.db=document,db; self.context_check=context_check; self._history=[]
    @property
    def _active(self): return DocumentCoordinator.stack(self.document)
    def _authorize(self):
        if self.context_check is None or self.context_check() is not True: raise RuntimeError('Explicit valid API context required')
        if not getattr(self.document,'IsValidObject',True): raise RuntimeError('Invalid document')
    def version(self):
        self._authorize(); return str(self.document.Application.VersionNumber)
    def transaction(self): return RevitTransaction(self.document,self.db,adapter=self)
    def group(self): return RevitTransaction(self.document,self.db,group=True,adapter=self)
    def operation_history(self): return [r.snapshot() for r in self._history]
    def recovery_status(self):
        with DocumentCoordinator._lock:
            return [r.state.snapshot() for r in self._active]
    def retire_closed_document(self,confirm_closed):
        """Host-confirmed document closure only; never invoke transaction APIs on a closed document.
        Records are retired as abandoned, not declared rolled back. Host wiring is deferred.
        """
        if self.context_check is None or self.context_check() is not True: raise RuntimeError('Explicit valid API context required')
        if getattr(self.document,'IsValidObject',True) or not callable(confirm_closed) or confirm_closed() is not True:
            raise RuntimeError('Document closure not confirmed')
        with DocumentCoordinator._lock:
            active=self._active
            for operation in active:
                operation._check_thread()
            for operation in reversed(active):
                if operation.state.outcome=='running': operation.state.outcome='abandoned'
                operation.state.recovery='document_closed_unverified'; operation.state.host_status='Unknown'
                # No Dispose or rollback on invalid document. Release only our references.
                operation.tx=None
            count=len(active); del active[:]; DocumentCoordinator.prune(self.document)
            return count
    def release_resolved(self):
        """Explicit host callback after failure processing, not a timer or background write.
        Never assimilate a failed group; unknown/failed recovery stays quarantined.
        """
        self._authorize()
        with DocumentCoordinator._lock:
            while self._active:
                top=self._active[-1]
                top._check_thread()
                if top.state.recovery not in ('deferred','abandoned'): break
                try:
                    status=top._observe(self)
                    if status=='Started':
                        # Only an aborted operation is eligible, never a healthy active group.
                        if top.state.awaiting_terminal: break
                        if top.state.outcome=='running':
                            if not top._aborted: break
                            top.state.fail(RuntimeError('Child operation failed'))
                        top.rollback(self)
                    elif status not in ('Committed','RolledBack','Uninitialized'): break
                    top.close(self)
                except Exception as error:
                    top.record_recovery_failure(error); break
                if self._active and self._active[-1] is top: break
            return len(self._active)

class RevitTransaction(object):
    def __init__(self,doc,db,group=False,adapter=None):
        self.doc,self.db=doc,db; self.tx=None; self.group=group; self.adapter=adapter
        self.state=OperationState(uuid.uuid4().hex); self.parent=None; self._thread=None; self._used=False; self._aborted=False
    def _check_thread(self):
        if self._thread is not None and self._thread!=threading.current_thread().ident: raise RuntimeError('Operation belongs to a different API thread')
    def _authorize(self,host=None):
        host=host or self.adapter
        if host is None or host.document is not self.doc: raise RuntimeError('Document adapter required')
        host._authorize(); self._check_thread()
    def _status(self,name): return getattr(self.db.TransactionStatus,name)
    def _observe(self,host=None):
        self._authorize(host)
        raw=self.tx.GetStatus()
        for name in ('Uninitialized','Started','Committed','RolledBack','Pending','Error'):
            if hasattr(self.db.TransactionStatus,name) and raw==self._status(name):
                self.state.host_status=name
                if name=='Pending': self.state.awaiting_terminal=True
                return name
        self.state.host_status='Unknown'; return 'Unknown'
    def _mark_parent(self):
        if self.parent is not None:
            self.parent._aborted=True; self.parent.state.child_failed=True
            self.parent.state.recovery='deferred'
    def record_failure(self,error):
        if self.tx is None and not self._used: return
        self.state.fail(error); self._mark_parent()
        if self.tx is not None: self.state.recovery='deferred'
    def record_recovery_failure(self,error):
        self.state.recovery_error=type(error).__name__
        if self.tx is not None: self.state.recovery='abandoned'; self._mark_parent()
    @property
    def needs_rollback(self):
        if self.tx is None: return False
        try: return self._observe()=='Started' and not self.state.awaiting_terminal
        except Exception: return False
    def begin(self,name):
        with DocumentCoordinator._lock:
            self._authorize()
            if self._used: raise RuntimeError('Backend already used')
            if getattr(self.doc,'IsReadOnly',False) or self.doc.IsModifiable: raise RuntimeError('Invalid or nested transaction context')
            active=DocumentCoordinator.stack(self.doc)
            if active:
                parent=active[-1]
                if self.group or not parent.group or parent.adapter is not self.adapter or parent._aborted or parent.state.outcome!='running' or parent.state.recovery!='none' or parent._observe()!='Started':
                    raise RuntimeError('Document has unresolved or unsupported nested operation')
                self.parent=parent; self.state.parent_id=parent.state.operation_id
            self._thread=threading.current_thread().ident
            self.tx=(self.db.TransactionGroup if self.group else self.db.Transaction)(self.doc,name)
            self._used=True; DocumentCoordinator.stack(self.doc,True).append(self); self.adapter._history.append(self.state)
            status=self.tx.Start(); observed=self._observe()
            if status==self._status('Pending') or observed=='Pending':
                self.state.awaiting_terminal=True; raise TransactionPendingError('Start pending')
            if status!=self._status('Started') or observed!='Started': raise RuntimeError('Transaction did not start')
            try:
                if self.group and hasattr(self.tx,'IsFailureHandlingForcedModal'): self.tx.IsFailureHandlingForcedModal=True
                if not self.group and hasattr(self.tx,'GetFailureHandlingOptions'):
                    opts=self.tx.GetFailureHandlingOptions(); opts.SetForcedModalHandling(True); self.tx.SetFailureHandlingOptions(opts)
            except Exception:
                # execute() handles rollback and preserves original error.
                raise
    def _check_child(self):
        active=DocumentCoordinator.stack(self.doc)
        if not active or active[-1] is not self: raise TransactionPendingError('Child operation not resolved')
    def abandon(self):
        """Explicitly abandon an admitted operation; defer all host actions to recovery."""
        with DocumentCoordinator._lock:
            if self.tx is None: return
            self._check_thread()
            if self.state.outcome=='running': self.state.outcome='abandoned'
            self.state.recovery='deferred'; self._aborted=True; self._mark_parent()
    def commit(self):
        with DocumentCoordinator._lock:
            self._authorize(); self._check_child()
            if self._aborted or self.state.outcome!='running': raise RuntimeError('Failed group cannot be assimilated')
            if self._observe()!='Started': raise RuntimeError('Commit requires started status')
            if self.group and self.doc.IsModifiable: raise RuntimeError('Group cannot close with modifiable document')
            result=self.tx.Assimilate() if self.group else self.tx.Commit(); observed=self._observe()
            if result==self._status('Pending') or observed=='Pending':
                self.state.awaiting_terminal=True; raise TransactionPendingError('Commit pending; no further model writes permitted')
            if result!=self._status('Committed') or observed!='Committed': raise RuntimeError('Commit not confirmed')
            self.state.outcome='success'
    def rollback(self,host=None):
        with DocumentCoordinator._lock:
            if self.tx is None: return
            self._authorize(host); self._check_child(); status=self._observe(host)
            if status=='RolledBack': return
            if status=='Pending' or self.state.awaiting_terminal: raise TransactionPendingError('Rollback deferred during pending failure resolution')
            if status!='Started': raise RuntimeError('Cannot safely roll back current status')
            if self.group and self.doc.IsModifiable: raise RuntimeError('Group cannot roll back with modifiable document')
            result=self.tx.RollBack(); observed=self._observe(host)
            if result==self._status('Pending') or observed=='Pending':
                self.state.awaiting_terminal=True; raise TransactionPendingError('Rollback pending')
            if result!=self._status('RolledBack') or observed!='RolledBack': raise RuntimeError('Rollback not confirmed')
    def close(self,host=None):
        with DocumentCoordinator._lock:
            if self.tx is None: return
            self._authorize(host)
            active=DocumentCoordinator.stack(self.doc)
            if not active or active[-1] is not self:
                self.state.recovery='deferred'; return
            status=self._observe(host)
            if status not in ('Uninitialized','Committed','RolledBack') or (self.state.awaiting_terminal and status not in ('Committed','RolledBack')):
                if self.state.outcome=='running': self.state.outcome='abandoned'; self._mark_parent()
                self.state.recovery='deferred' if status in ('Pending','Started') else 'abandoned'; return
            self.tx.Dispose(); self.tx=None
            active.pop(); DocumentCoordinator.prune(self.doc)
            self.state.recovery='resolved' if self.state.recovery!='none' else 'none'
            if self.state.outcome!='success' and self.parent is not None:
                self._mark_parent()
                if self.parent.state.recovery!='none': self.parent.state.recovery='deferred'
