"""In-memory ownership; serialization is not RVT persistence."""
import json, copy
from tectra_roof.core.version import version_tuple
try: string_types=(basestring,)
except NameError: string_types=(str,)
def identifier(v):
    if not isinstance(v,string_types) or not v.strip(): raise ValueError('Nonempty ID required')
    return v
def dependencies(values):
    if not isinstance(values,(list,tuple)): raise ValueError('Dependency list required')
    out=tuple(identifier(v) for v in values)
    if len(set(out))!=len(out): raise ValueError('Duplicate dependency')
    return out
class Component(object):
    _fields=('system_id','component_id','module_id','module_version','operation_id','dependencies','manual_modified','configuration')
    __slots__=('_data',)
    def __init__(self,system_id,component_id,module_id,module_version,operation_id,dependencies,manual_modified,configuration=None):
        try: object.__getattribute__(self,'_data')
        except AttributeError: pass
        else: raise AttributeError('Component already initialized')
        for v in (system_id,component_id,module_id,operation_id): identifier(v)
        version_tuple(module_version)
        if type(manual_modified) is not bool: raise ValueError('Boolean manual flag required')
        if configuration is None: configuration={}
        if not isinstance(configuration,dict): raise ValueError('Configuration mapping required')
        try: encoded=json.dumps(configuration,allow_nan=False,sort_keys=True)
        except (ValueError,TypeError): raise ValueError('JSON-safe configuration required')
        deps=globals()['dependencies'](dependencies)
        if component_id in deps: raise ValueError('Self dependency')
        object.__setattr__(self,'_data',(system_id,component_id,module_id,module_version,operation_id,deps,manual_modified,encoded))
    def __setattr__(self,k,v): raise AttributeError('Immutable component')
    def __delattr__(self,k): raise AttributeError('Immutable component')
    def __getattr__(self,k):
        if k not in self._fields: raise AttributeError(k)
        v=self._data[self._fields.index(k)]
        return json.loads(v) if k=='configuration' else v
    def to_dict(self): return dict((k,getattr(self,k)) for k in self._fields)
    @classmethod
    def from_dict(cls,data):
        if not isinstance(data,dict) or set(data)!=set(cls._fields): raise ValueError('Invalid component record')
        return cls(**data)
class Persistence(object):
    def load(self,system_id): raise NotImplementedError
    def save(self,system_id,data): raise NotImplementedError
class ProjectRegistry(object):
    def __init__(self,system_id): self._system_id=identifier(system_id); self._components={}
    system_id=property(lambda self:self._system_id)
    components=property(lambda self:dict((k,Component.from_dict(c.to_dict())) for k,c in self._components.items()))
    def add(self,c):
        if not isinstance(c,Component) or c.system_id!=self.system_id or c.component_id in self._components: raise ValueError('Foreign or duplicate component')
        if any(d not in self._components for d in c.dependencies): raise ValueError('Missing component dependency')
        self._components[c.component_id]=Component.from_dict(c.to_dict())
    def affected(self,key):
        if key not in self._components: raise ValueError('Unknown component')
        found=set(); frontier=[key]
        while frontier:
            current=frontier.pop()
            for k,c in self._components.items():
                if current in c.dependencies and k not in found: found.add(k); frontier.append(k)
        return sorted(found)
    def owned_by(self,module_id): return tuple(Component.from_dict(c.to_dict()) for k,c in sorted(self._components.items()) if c.module_id==module_id)
    def can_delete(self,key,module_id):
        c=self._components.get(key)
        return bool(c and c.module_id==module_id and not c.manual_modified and not self.affected(key))
    def delete(self,key,module_id):
        if not self.can_delete(key,module_id): raise ValueError('Deletion forbidden')
        del self._components[key]
    def _replace(self,key,**changes):
        if key not in self._components: raise ValueError('Unknown component')
        d=self._components[key].to_dict(); d.update(changes); c=Component.from_dict(d); self._components[key]=c
    def _check_owner(self,key,module_id):
        c=self._components.get(key)
        if not c or c.module_id!=module_id or c.manual_modified: raise ValueError('Modification forbidden')
    def update_dependencies(self,key,module_id,values):
        self._check_owner(key,module_id); deps=dependencies(values)
        if any(d not in self._components or d==key or d in self.affected(key) for d in deps): raise ValueError('Invalid dependency or cycle')
        self._replace(key,dependencies=deps)
    def update_configuration(self,key,module_id,configuration):
        self._check_owner(key,module_id); self._replace(key,configuration=configuration)
    def mark_manual(self,key): self._replace(key,manual_modified=True)
    def to_dict(self): return {'schema_version':1,'system_id':self.system_id,'components':[c.to_dict() for k,c in sorted(self._components.items())]}
    @classmethod
    def from_dict(cls,data):
        if not isinstance(data,dict) or set(data)!=set(('schema_version','system_id','components')) or type(data['schema_version']) is not int or data['schema_version']!=1 or not isinstance(data['components'],list): raise ValueError('Invalid ownership schema')
        r=cls(data['system_id']); waiting=[Component.from_dict(d) for d in data['components']]
        if len(set(c.component_id for c in waiting))!=len(waiting): raise ValueError('Duplicate component')
        while waiting:
            ready=[c for c in waiting if all(d in r._components for d in c.dependencies)]
            if not ready: raise ValueError('Missing dependency or cycle')
            for c in ready: r.add(c); waiting.remove(c)
        return r
    def save(self,storage): storage.save(self.system_id,self.to_dict())
    @classmethod
    def load(cls,storage,system_id):
        r=cls.from_dict(storage.load(system_id))
        if r.system_id!=system_id: raise ValueError('Foreign storage record')
        return r
