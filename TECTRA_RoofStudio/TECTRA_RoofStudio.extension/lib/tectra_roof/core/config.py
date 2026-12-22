import json, copy
from tectra_roof.core.version import SCHEMA_VERSION
from tectra_roof.contracts.geometry import finite
try: string_types=(basestring,)
except NameError: string_types=(str,)
_REQUIRED=set(('schema_version','name','frame_spacing_m','purlin_spacing_m','reference_clear_heights_m','mezzanine_ffl_m','truss_depth_ratio','profiles','covering','cover_thickness_mm','insulation','insulation_thickness_mm','drawing_scales','engineering_verified'))
def text(v): return isinstance(v,string_types) and bool(v.strip())
def num(v,lo,hi):
    n=finite(v)
    if not lo<=n<=hi: raise ValueError('Numeric value outside contract range')
    return n
def sequence(v):
    if not isinstance(v,(list,tuple)) or not v: raise ValueError('Nonempty sequence required')
    return v
def interval(v,lo,hi):
    v=sequence(v)
    if len(v)!=2 or num(v[0],lo,hi)>num(v[1],lo,hi): raise ValueError('Invalid ordered range')
def validate_general(data):
    if not isinstance(data,dict) or type(data.get('schema_version')) is not int or data['schema_version']!=SCHEMA_VERSION: raise ValueError('Unsupported configuration schema')
    try: json.dumps(data,allow_nan=False)
    except (TypeError,ValueError): raise ValueError('Configuration must be JSON safe')
    return copy.deepcopy(data)
def validate_config(data):
    d=validate_general(data)
    if not _REQUIRED.issubset(d) or set(d)-_REQUIRED-set(('notes',)): raise ValueError('Missing or unknown preset fields')
    for k in ('name','covering','insulation'):
        if not text(d[k]): raise ValueError('Invalid '+k)
    if 'notes' in d and not isinstance(d['notes'],string_types): raise ValueError('Invalid notes')
    for k in ('frame_spacing_m','purlin_spacing_m','mezzanine_ffl_m'): num(d[k],.001,10000.)
    for z in sequence(d['reference_clear_heights_m']): num(z,.001,10000.)
    interval(d['truss_depth_ratio'],.000001,1.)
    num(d['cover_thickness_mm'],.001,1000.)
    interval(d['insulation_thickness_mm'],.001,10000.)
    profiles=sequence(d['profiles'])
    if not all(text(x) for x in profiles) or len(set(profiles))!=len(profiles): raise ValueError('Invalid structural profiles')
    scales=sequence(d['drawing_scales'])
    if any(type(x) is not int or not 1<=x<=10000 for x in scales) or len(set(scales))!=len(scales): raise ValueError('Invalid drawing scales')
    if d['engineering_verified'] is not False: raise ValueError('Preset must remain unverified')
    return d
def load_config(path):
    with open(path) as f: return validate_config(json.load(f))
def migrate_config(data,migrations=None):
    if not isinstance(data,dict) or type(data.get('schema_version')) is not int: raise ValueError('Schema required')
    d=copy.deepcopy(data); migrations=migrations or {}
    while d['schema_version']<SCHEMA_VERSION:
        old=d['schema_version']
        if old not in migrations: raise ValueError('No supported migration')
        d=migrations[old](copy.deepcopy(d))
        if not isinstance(d,dict) or type(d.get('schema_version')) is not int or d['schema_version']!=old+1: raise ValueError('Invalid migration output')
    return validate_config(d)
class LayeredConfig(object):
    def __init__(self,global_config,project=None,modules=None):
        self._global=validate_config(global_config); self._project=copy.deepcopy({} if project is None else project); self._modules=copy.deepcopy({} if modules is None else modules)
        if not isinstance(self._modules,dict): raise ValueError('Module mappings required')
        self.resolve()
        for m in self._modules:
            if not text(m): raise ValueError('Invalid module ID')
            self.resolve(m)
    def resolve(self,module=None):
        d=copy.deepcopy(self._global)
        for layer in (self._project,self._modules.get(module,{})):
            if not isinstance(layer,dict) or 'schema_version' in layer: raise ValueError('Invalid configuration override')
            d.update(copy.deepcopy(layer))
        return validate_config(d)
