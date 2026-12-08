"""Transaction execution contract; host-specific status policy is in the adapter."""
class TransactionRecoveryError(RuntimeError): pass
class TransactionPendingError(RuntimeError): pass

class OperationState(object):
    """Original outcome and eventual host resolution are independent."""
    def __init__(self,operation_id,parent_id=None):
        self.operation_id=operation_id; self.parent_id=parent_id
        self.outcome='running'; self.host_status='Uninitialized'
        self.recovery='none'; self.error=None; self.recovery_error=None; self.awaiting_terminal=False; self.child_failed=False
    def fail(self,error):
        if self.outcome=='running':
            self.outcome='pending' if isinstance(error,TransactionPendingError) else 'failed'
            self.error=type(error).__name__
    def snapshot(self): return dict(self.__dict__)

def execute(backend,name,operation):
    """Execute once; keep primary failure even when cleanup must be deferred."""
    begun=False
    try:
        backend.begin(name); begun=True
        result=operation(); backend.commit()
    except BaseException as original:
        if hasattr(backend,'record_failure'): backend.record_failure(original)
        recovery=None
        if not isinstance(original,TransactionPendingError) and (begun or getattr(backend,'needs_rollback',False)):
            try: backend.rollback()
            except BaseException as error: recovery=error
        if hasattr(backend,'close'):
            try: backend.close()
            except BaseException as error:
                if recovery is None: recovery=error
        if recovery is not None:
            if hasattr(backend,'record_recovery_failure'): backend.record_recovery_failure(recovery)
            if isinstance(original,TransactionPendingError): raise
            if isinstance(recovery,TransactionPendingError):
                raise TransactionPendingError('Original %s; rollback pending'%type(original).__name__)
            raise TransactionRecoveryError('Operation failed (%s); recovery failed (%s)'%(type(original).__name__,type(recovery).__name__))
        raise
    if hasattr(backend,'close'):
        try: backend.close()
        except BaseException as error:
            if hasattr(backend,'record_failure'): backend.record_failure(error)
            if hasattr(backend,'record_recovery_failure'): backend.record_recovery_failure(error)
            raise TransactionRecoveryError('Committed operation cleanup failed (%s)'%type(error).__name__)
    return result
