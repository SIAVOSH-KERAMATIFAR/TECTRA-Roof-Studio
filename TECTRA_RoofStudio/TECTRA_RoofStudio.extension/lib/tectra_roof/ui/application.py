"""Read-only Phase 01 application contracts; no Autodesk imports."""
import os, json, io, tempfile, copy, hashlib
from tectra_roof.core.config import validate_general, load_config
from tectra_roof.core.registry import Registry
from tectra_roof.core.version import CORE_VERSION
from tectra_roof.ui.router import Router
PRODUCT_VERSION='0.2.6'
DEFAULTS={'schema_version':1,'units':'m','theme':'dark','preset':'famagusta','diagnostics':'standard'}
NAV=[('dashboard','Dashboard'),('roof','Roof Designer'),('layout','Structural Layout'),('truss','Truss Designer'),('beams','Primary Beams'),('purlins','Purlins and Bracing'),('columns','Column Designer'),('connections','Connection Designer'),('assembly','Roof Assembly'),('clerestory','Clerestory Designer'),('details','Construction Details'),('documentation','Documentation'),('system','System Manager'),('settings','Settings'),('diagnostics','Diagnostics')]
def settings_validate(value):
    value=validate_general(value)
    if set(value)!=set(DEFAULTS): raise ValueError('Unknown or missing settings fields')
    for key,allowed in [('units',('m','cm','mm')),('theme',('dark',)),('preset',('famagusta',)),('diagnostics',('standard','minimal'))]:
        if value[key] not in allowed: raise ValueError('Invalid '+key)
    return value
class SettingsStore(object):
    def __init__(self,path): self.path=path
    def load(self):
        if not os.path.exists(self.path): return copy.deepcopy(DEFAULTS)
        with io.open(self.path,'r',encoding='utf-8') as f: return settings_validate(json.load(f))
    def save(self,value):
        value=settings_validate(value); folder=os.path.dirname(os.path.abspath(self.path))
        if not os.path.isdir(folder): os.makedirs(folder)
        fd,tmp=tempfile.mkstemp(prefix='settings-',suffix='.tmp',dir=folder)
        try:
            os.close(fd)
            with io.open(tmp,'w',encoding='utf-8') as f:
                payload=json.dumps(value,ensure_ascii=True,indent=2)
                if not isinstance(payload,type(u'')): payload=payload.decode('ascii')
                f.write(payload); f.flush()
            if hasattr(os,'replace'): os.replace(tmp,self.path)
            elif os.path.exists(self.path):
                from System.IO import File
                File.Replace(tmp,self.path,tmp+'.previous')
            else: os.rename(tmp,self.path)
        finally:
            if os.path.exists(tmp): os.remove(tmp)
        return copy.deepcopy(value)
    def reset(self): return self.save(copy.deepcopy(DEFAULTS))
def host_snapshot(uiapp,authorized=False,include_title=False):
    if authorized is not True: raise ValueError('External command context required')
    result={'context':'external_command','project':'No active document','document_kind':'none','revit_version':'unavailable','revit_build':'unavailable'}
    if uiapp is None: return result
    try:
        app=uiapp.Application; result.update(revit_version=str(app.VersionNumber),revit_build=str(app.VersionBuild))
        uidoc=uiapp.ActiveUIDocument
        if uidoc is not None:
            doc=uidoc.Document
            if doc is not None and doc.IsValidObject:
                kind='family' if doc.IsFamilyDocument else 'project'; result.update(document_kind=kind,project='Active '+kind+' document')
                if include_title: result['document_title']=getattr(doc,'Title','Untitled')
            elif doc is not None: result.update(document_kind='invalid',project='Invalid or closed document')
    except Exception: result['warning']='Host information incomplete; no model access attempted.'
    return result
class Studio(object):
    def __init__(self,extension,store,host):
        if host.get('context')!='external_command': raise ValueError('Unsupported context')
        self.extension=extension; self.store=store; self.host=copy.deepcopy(host)
        self.registry=Registry.load(os.path.join(extension,'resources','modules.json'))
        self.preset=load_config(os.path.join(extension,'resources','presets','famagusta.json'))
        self._observed=set(); self.router=Router()
        for key,label in NAV:
            self.router.register(key,self._handler(key,label))
    def _handler(self,key,label):
        def run(context):
            if key=='settings': return {'state':'implemented','settings':self.store.load()}
            if key in ('system','diagnostics'): return self.report()
            if key=='dashboard': return {'state':'implemented','version':PRODUCT_VERSION,'host':copy.deepcopy(self.host),'planned':sum(1 for x in self.registry.availability().values() if x=='planned'),'preset':self.preset['name']}
            return {'state':'planned','title':label,'message':'Planned feature. No design generation is available in Phase 01.'}
        return run
    def route(self,key): return self.router.run(key,None)
    def observe_workspace(self,key):
        if key not in ('dashboard','system','settings','diagnostics'): raise ValueError('Invalid observed workspace')
        self._observed.add(key)
    def report(self):
        modules=[]; states=self.registry.availability()
        for key in self.registry.order():
            m=self.registry.modules[key]; m['availability']=states[key]; m['compatibility']='core compatible; host not tested'; modules.append(m)
        warnings=['Revit runtime compatibility not independently verified.','No model operations are enabled.']
        preferences=copy.deepcopy(DEFAULTS)
        try: preferences=self.store.load(); configuration='valid'
        except Exception: configuration='invalid; original settings retained'; warnings.append('Settings require correction or reset.')
        from tectra_roof.ui.inspection import inspect
        from tectra_roof.ui.errors import recent, installation_history, compatibility_evidence
        installation,details=inspect(self.extension,PRODUCT_VERSION)
        resources=dict((name,d['status']=='verified') for name,d in details.items())
        if installation['status']!='verified': warnings.append('Installation or resource validation failed.')
        # Export only defined environment fields; never project title or full paths.
        host=dict((k,self.host[k]) for k in ('context','document_kind','revit_version','revit_build','python_engine','dotnet','pyrevit_version') if k in self.host)
        if configuration.startswith('invalid'):
            from tectra_roof.ui.errors import record
            try: self.store.load()
            except Exception as error:
                try: record('settings.validate',error,os.path.dirname(os.path.abspath(self.store.path)))
                except Exception: warnings.append('Local error log unavailable.')
        errors=recent(os.path.dirname(os.path.abspath(self.store.path)))
        installation['recent_operations']=installation_history(os.path.dirname(os.path.abspath(self.store.path)))
        if self.host.get('warning'): warnings.append('Host information incomplete; no model access attempted.')
        if preferences['diagnostics']=='minimal': errors=[]
        evidence=compatibility_evidence(os.path.dirname(os.path.abspath(self.store.path)))
        if evidence['status']=='installed':
            try:
                with open(os.path.join(self.extension,'tectra-install.json'),'rb') as f: digest=hashlib.sha256(f.read()).hexdigest()
                if installation['status']!='verified' or digest!=evidence.get('installed_marker_sha256'): evidence['status']='installed evidence does not match inspected payload'
            except Exception: evidence['status']='installed evidence does not match inspected payload'
        return {'compatibility':{'installer_evidence':evidence,'host_observations':dict((key,'workspace loaded in command session' if key in self._observed else 'not observed') for key in ('dashboard','system','settings','diagnostics'))},'installation':installation,'diagnostic_preference':preferences['diagnostics'],'application_version':PRODUCT_VERSION,'core_version':CORE_VERSION,'host':host,'modules':modules,'configuration':configuration,'resources':resources,'resource_details':details,'recent_errors':errors,'commands':['dashboard','system','settings','diagnostics'],'runtime_verification':'NOT TESTED - REVIT RUNTIME UNAVAILABLE','model_writes':False,'warnings':warnings}
