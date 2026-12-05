# Read-only modal external-command entry point.
__cleanengine__ = True
import os, io, json
from System.IO import File, FileMode, FileAccess, FileShare
lock = None
message = None
try:
    local = os.path.join(os.environ['LOCALAPPDATA'],'TECTRA','RoofStudio')
    if not os.path.isdir(local): os.makedirs(local)
    try:
        lock = File.Open(os.path.join(local,'deployment.lock'),FileMode.OpenOrCreate,FileAccess.ReadWrite,getattr(FileShare,'None'))
    except Exception:
        raise RuntimeError('TECTRA deployment or another TECTRA command is active. Finish it before retrying.')
    extension = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    with io.open(os.path.join(extension,'tectra-install.json'),'r',encoding='utf-8-sig') as f:
        marker = json.load(f)
    from tectra_roof.ui.application import PRODUCT_VERSION
    if marker.get('version') != '0.2.6' or PRODUCT_VERSION != '0.2.6':
        raise RuntimeError('TECTRA version mismatch. Reload pyRevit before using the command.')
    from tectra_roof.ui.errors import run
    message=run('diagnostics', __revit__)
except Exception as startup_error:
    # The bootstrap itself may be unavailable in a damaged installation.
    import os, io, json, traceback, sys, time, uuid
    message=str(startup_error) if str(startup_error) in ('TECTRA deployment or another TECTRA command is active. Finish it before retrying.','TECTRA version mismatch. Reload pyRevit before using the command.') else 'TECTRA startup failed; recovery report unavailable.'
    try:
        local=os.path.join(os.environ['LOCALAPPDATA'],'TECTRA','RoofStudio')
        if not os.path.isdir(local): os.makedirs(local)
        path=os.path.join(local,'TECTRA-bootstrap.json')
        data={'command':'diagnostics','application_version':'0.2.6','core_version':'0.1.3','operation':uuid.uuid4().hex,'module':'UI','timestamp':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'exception_type':sys.exc_info()[0].__name__,'message':'Startup exception text withheld for privacy','stack':[{'file':os.path.basename(f[0]),'line':f[1],'function':f[2]} for f in traceback.extract_tb(sys.exc_info()[2])]}
        with io.open(path,'w',encoding='utf-8') as stream: stream.write(u'%s'%json.dumps(data,ensure_ascii=True))
        message=message+' Local recovery report: '+path
    except Exception: pass
finally:
    if lock is not None: lock.Dispose()
if message:
    try:
        from pyrevit import forms
        forms.alert(message,title='TECTRA Roof Studio')
    except Exception:
        from Autodesk.Revit.UI import TaskDialog
        TaskDialog.Show('TECTRA Roof Studio',message)
