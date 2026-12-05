import json, copy
from tectra_roof.core.version import compatible, CORE_VERSION, version_tuple
from tectra_roof.contracts.project import identifier, dependencies
class Module(object):
    def initialize(self,services): raise NotImplementedError
    def shutdown(self): pass
class Services(object):
    """Registry administrator view. Module callbacks receive only scoped views."""
    def __init__(self): self._values={}; self._owners={}
    def register(self,key,value):
        identifier(key)
        if key in self._values: raise ValueError('Duplicate service')
        self._values[key]=value; self._owners[key]=None
    def resolve(self,key): return self._values[key]
    def owner(self,key): return self._owners[key]  # None denotes shared core
    def _publish(self,owner,stage):
        if set(stage).intersection(self._values): raise ValueError('Duplicate service')
        self._values.update(stage); self._owners.update(dict((k,owner) for k in stage))
    def _remove(self,owner):
        for k in list(self._owners):
            if self._owners[k]==owner: del self._owners[k]; del self._values[k]
class ModuleServices(object):
    """Public module service contract: own services, shared core, direct ready dependencies."""
    def __init__(self,registry,key):
        self._registry=registry; self._key=key; self._stage={}; self._phase='initializing'
    def register(self,key,value):
        if self._phase!='initializing': raise RuntimeError('Registration only during initialization')
        identifier(key)
        if key in self._stage or key in self._registry.services._values: raise ValueError('Duplicate service')
        self._stage[key]=value
    def resolve(self,key):
        if self._phase not in ('initializing','ready','shutting_down'): raise RuntimeError('Service scope revoked')
        if key in self._stage: return self._stage[key]
        services=self._registry.services; owner=services.owner(key)
        if owner is None or owner==self._key: return services.resolve(key)
        if owner not in self._registry._modules[self._key]['dependencies'] or not self._registry.available(owner):
            raise KeyError('Undeclared or unavailable service dependency: '+key)
        return services.resolve(key)
    def _revoke(self): self._stage.clear(); self._phase='revoked'
class Registry(object):
    def __init__(self, manifests):
        self._modules={}; self._state={}; self._instances={}; self._scopes={}; self._busy=False; self.services=Services()
        for item in manifests:
            if not isinstance(item,dict) or not set(('id','version','min_core','status','dependencies')).issubset(item): raise ValueError('Invalid module manifest')
            key=identifier(item['id'])
            if key in self._modules: raise ValueError('Duplicate module ID: '+key)
            version_tuple(item['version'])
            if not compatible(CORE_VERSION,item['min_core']): raise ValueError('Incompatible module: '+key)
            if item['status'] not in ('planned','implemented'): raise ValueError('Invalid lifecycle state')
            for k in ('name','phase'):
                if k in item: identifier(item[k])
            m=copy.deepcopy(item); m['dependencies']=dependencies(item['dependencies']); self._modules[key]=m
            self._state[key]='planned' if m['status']=='planned' else 'not_initialized'
        self.order()
    modules=property(lambda self:copy.deepcopy(self._modules))
    @classmethod
    def load(cls,path):
        with open(path) as f: return cls(json.load(f))
    def order(self):
        ordered=[]; visiting=set(); done=set()
        def visit(key):
            if key in visiting: raise ValueError('Dependency cycle: '+key)
            if key in done: return
            if key not in self._modules: raise ValueError('Missing dependency: '+key)
            visiting.add(key)
            for dep in sorted(self._modules[key]['dependencies']): visit(dep)
            visiting.remove(key); done.add(key); ordered.append(key)
        for key in sorted(self._modules): visit(key)
        return ordered
    def available(self,key): return self._state[key]=='ready'
    def availability(self): return dict(self._state)
    def initialize(self,implementations):
        if self._busy or self._instances: raise RuntimeError('Registry active; shut down first')
        if any(v=='cleanup_failed' for v in self._state.values()): raise RuntimeError('External cleanup requires intervention before retry')
        if set(implementations)-set(self._modules): raise ValueError('Unknown implementation')
        self._busy=True
        try:
            for key in self.order():
                m=self._modules[key]
                if m['status']=='planned': continue
                if not all(self.available(d) for d in m['dependencies']): self._state[key]='blocked'; continue
                instance=implementations.get(key)
                if not isinstance(instance,Module): self._state[key]='missing_implementation'; continue
                scope=ModuleServices(self,key); self._state[key]='initializing'
                try:
                    instance.initialize(scope)
                    self.services._publish(key,scope._stage)
                except Exception:
                    self._state[key]='failed'; scope._phase='shutting_down'
                    try: instance.shutdown()
                    except Exception: self._state[key]='cleanup_failed'
                    finally: scope._revoke(); self.services._remove(key)
                    continue
                scope._stage.clear(); scope._phase='ready'; self._scopes[key]=scope
                self._instances[key]=instance; self._state[key]='ready'
            return self.availability()
        finally: self._busy=False
    def shutdown(self):
        if self._busy: raise RuntimeError('Registry lifecycle operation active')
        self._busy=True
        try:
            for key in reversed(self.order()):
                if key not in self._instances: continue
                scope=self._scopes.pop(key); scope._phase='shutting_down'; self._state[key]='shutting_down'
                try: self._instances[key].shutdown(); self._state[key]='not_initialized'
                except Exception: self._state[key]='cleanup_failed'
                finally:
                    scope._revoke(); self.services._remove(key); del self._instances[key]
            return self.availability()
        finally: self._busy=False
