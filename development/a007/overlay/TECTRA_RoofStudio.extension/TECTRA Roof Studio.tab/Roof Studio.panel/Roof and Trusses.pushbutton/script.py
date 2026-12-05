"""Integrated A007 modal command. Refuses historical/incomplete installed payloads."""
__cleanengine__ = True
import os
from System.IO import File, Directory, FileMode, FileAccess, FileShare, FileAttributes
from pyrevit import forms
lock=None
local=None
message=None
def plain(path):
    path=os.path.abspath(path)
    while True:
        if File.Exists(path) or Directory.Exists(path):
            if File.GetAttributes(path) & FileAttributes.ReparsePoint: raise RuntimeError('Linked deployment path refused')
        parent=os.path.dirname(path)
        if not parent or parent==path: break
        path=parent
try:
    local=os.path.join(os.environ['LOCALAPPDATA'],'TECTRA','RoofStudio')
    plain(local); Directory.CreateDirectory(local)
    path=os.path.join(local,'deployment.lock'); plain(path)
    lock=File.Open(path,FileMode.OpenOrCreate,FileAccess.ReadWrite,getattr(FileShare,'None'))
    extension=os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from tectra_roof.ui.application import PRODUCT_VERSION
    if PRODUCT_VERSION!='0.3.0': raise RuntimeError('TECTRA version mismatch; candidate command requires 0.3.0')
    from tectra_roof.core.candidate_authorization import assert_installed_candidate
    assert_installed_candidate(extension,PRODUCT_VERSION,local)
    from tectra_roof.ui.architectural_command import launch as run
    message=run(__revit__,local)
except ValueError as error:
    message=str(error)
except Exception as error:
    try:
        from tectra_roof.ui.errors import record
        op=record('a007.architectural_command',error,local)
        message='TECTRA could not complete generation. Review local diagnostic operation '+op+'. Do not retry an unresolved model operation.'
    except Exception: message='TECTRA stopped safely or needs recovery review. No successful generation is claimed.'
finally:
    if lock is not None: lock.Dispose()
if message: forms.alert(message,title='TECTRA Roof Studio')
