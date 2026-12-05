"""Command-scoped read-only host session, with injected wrapper equivalence.
No external events, subscriptions, or model-write authority in Phase 01.
"""
import threading
from tectra_roof.ui.application import host_snapshot

class ReadSession(object):
    def __init__(self,uiapp,authorized=False,equivalent=None):
        if authorized is not True: raise ValueError('External command context required')
        self._uiapp=uiapp; self._thread=threading.current_thread().ident; self._active=True
        self._canonical=None; self._equivalent=equivalent or (lambda a,b:a is b)
    def _check(self):
        if not self._active or threading.current_thread().ident!=self._thread: raise RuntimeError('Read session expired or wrong thread')
    def document(self):
        self._check()
        try:
            uidoc=self._uiapp.ActiveUIDocument if self._uiapp is not None else None
            doc=uidoc.Document if uidoc is not None else None
            if doc is None or not doc.IsValidObject: self._canonical=None; return None
            if self._canonical is not None and self._canonical.IsValidObject and self._equivalent(self._canonical,doc): return self._canonical
            self._canonical=doc; return doc
        except Exception:
            self._canonical=None; return None
    def snapshot(self):
        self._check(); doc=self.document()
        result=host_snapshot(self._uiapp,True,include_title=True)
        if doc is None:
            result.pop('document_title',None)
            if result['document_kind'] not in ('none','invalid'): result.update(document_kind='invalid',project='Document unavailable')
        return result
    def close(self):
        self._canonical=None; self._uiapp=None; self._active=False
    def permits_model_write(self): return False
