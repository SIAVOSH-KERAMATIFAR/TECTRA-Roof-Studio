"""Pure geometry contracts. Lengths in metres; angles in radians."""
import math
TOLERANCE_M=1e-6
ANGULAR_TOLERANCE=1e-9
try: number_types=(int,long,float)
except NameError: number_types=(int,float)
def finite(value):
    if isinstance(value,bool) or not isinstance(value,number_types): raise ValueError('Numeric value required')
    try: v=float(value)
    except (OverflowError,ValueError): raise ValueError('Non-finite value')
    if math.isnan(v) or math.isinf(v): raise ValueError('Non-finite value')
    return v
class Point(object):
    __slots__=('_xyz',)
    def __init__(self,x,y,z):
        if hasattr(self,'_xyz'): raise AttributeError('Immutable coordinate')
        object.__setattr__(self,'_xyz',tuple(finite(v) for v in (x,y,z)))
    def __setattr__(self,k,v): raise AttributeError('Immutable coordinate')
    def __delattr__(self,k): raise AttributeError('Immutable coordinate')
    x=property(lambda self:self._xyz[0]); y=property(lambda self:self._xyz[1]); z=property(lambda self:self._xyz[2])
    def xyz(self): return self._xyz
class Vector(Point):
    __slots__=()
    def magnitude(self): return finite(math.hypot(math.hypot(self.x,self.y),self.z))
    def normalized(self):
        n=self.magnitude()
        if n<=ANGULAR_TOLERANCE: raise ValueError('Zero vector')
        return Vector(*(v/n for v in self.xyz()))
    def dot(self,b):
        if not isinstance(b,Vector): raise ValueError('Vector required')
        return finite(sum(x*y for x,y in zip(self.xyz(),b.xyz())))
    def cross(self,b):
        if not isinstance(b,Vector): raise ValueError('Vector required')
        return Vector(self.y*b.z-self.z*b.y,self.z*b.x-self.x*b.z,self.x*b.y-self.y*b.x)
def point(p):
    if type(p) is not Point: raise ValueError('Point required')
    return p
def difference(a,b): return Vector(*(x-y for x,y in zip(point(a).xyz(),point(b).xyz())))
class ImmutableContract(object):
    __slots__=()
    def __setattr__(self,key,value):
        if hasattr(self,key): raise AttributeError('Immutable geometry contract')
        object.__setattr__(self,key,value)
    def __delattr__(self,key): raise AttributeError('Immutable geometry contract')
class Frame(ImmutableContract):
    __slots__=('origin','x','y','z')
    def __init__(self,origin,x_axis,y_axis):
        self.origin=point(origin)
        if type(x_axis) is not Vector or type(y_axis) is not Vector: raise ValueError('Axes must be vectors')
        x=x_axis.normalized(); y=y_axis.normalized()
        if abs(x.dot(y))>ANGULAR_TOLERANCE: raise ValueError('Axes must be orthogonal')
        self.x=x; self.z=x.cross(y).normalized(); self.y=self.z.cross(x).normalized()
    def to_global(self,p):
        a,b,c=point(p).xyz(); return Point(*(o+a*x+b*y+c*z for o,x,y,z in zip(self.origin.xyz(),self.x.xyz(),self.y.xyz(),self.z.xyz())))
    def to_local(self,p):
        v=difference(p,self.origin); return Point(v.dot(self.x),v.dot(self.y),v.dot(self.z))
class Curve(ImmutableContract):
    __slots__=()
    def length(self): raise NotImplementedError
    def at(self,t): raise NotImplementedError
class Segment(Curve):
    __slots__=('start','end')
    def __init__(self,start,end):
        self.start,self.end=point(start),point(end)
        if self.length()<=TOLERANCE_M: raise ValueError('Degenerate segment')
    def length(self): return difference(self.end,self.start).magnitude()
    def at(self,t):
        t=finite(t)
        if not 0<=t<=1: raise ValueError('Parameter outside curve')
        return Point(*(a+(b-a)*t for a,b in zip(self.start.xyz(),self.end.xyz())))
Line=Segment
class Arc(Curve):
    __slots__=('frame','radius','sweep','start','end')
    def __init__(self,center,x_axis,y_axis,radius,sweep):
        self.frame=Frame(center,x_axis,y_axis); self.radius=finite(radius); self.sweep=finite(sweep)
        if self.radius<=TOLERANCE_M or not ANGULAR_TOLERANCE<abs(self.sweep)<2*math.pi-ANGULAR_TOLERANCE or self.length()<=TOLERANCE_M: raise ValueError('Degenerate arc')
        self.start=self.at(0); self.end=self.at(1)
    def at(self,t):
        t=finite(t)
        if not 0<=t<=1: raise ValueError('Parameter outside curve')
        return self.frame.to_global(Point(self.radius*math.cos(t*self.sweep),self.radius*math.sin(t*self.sweep),0))
    def length(self): return finite(self.radius*abs(self.sweep))
class Boundary(ImmutableContract):
    """Ordered closed loop; full planar/intersection analysis deferred to Phase 02."""
    __slots__=('segments',)
    def __init__(self,segments):
        self.segments=tuple(segments)
        if len(self.segments)<2 or any(type(c) not in (Segment,Arc) for c in self.segments): raise ValueError('Invalid curves')
        for a,b in zip(self.segments,self.segments[1:]+self.segments[:1]):
            if difference(a.end,b.start).magnitude()>TOLERANCE_M: raise ValueError('Open boundary')
        if all(isinstance(c,Segment) for c in self.segments):
            if len(self.segments)<3: raise ValueError('Degenerate boundary')
            base=self.segments[0]; direction=difference(base.end,base.start).normalized()
            if all(direction.cross(difference(c.start,base.start)).magnitude()<=TOLERANCE_M for c in self.segments): raise ValueError('Collinear boundary')
class ElevationConstraint(ImmutableContract):
    __slots__=('minimum','maximum')
    def __init__(self,minimum,maximum):
        self.minimum,self.maximum=finite(minimum),finite(maximum)
        if self.minimum>self.maximum: raise ValueError('Inverted elevation interval')
    def contains(self,z): return self.minimum-TOLERANCE_M<=finite(z)<=self.maximum+TOLERANCE_M
class Surface(ImmutableContract):
    __slots__=('boundary','elevations','constraint')
    def __init__(self,boundary,elevations,constraint=None):
        if type(boundary) is not Boundary: raise ValueError('Boundary required')
        self.boundary=boundary; self.elevations=tuple(finite(z) for z in elevations)
        if len(self.elevations)!=len(boundary.segments): raise ValueError('One elevation per curve start required')
        if constraint is not None and (type(constraint) is not ElevationConstraint or not all(constraint.contains(z) for z in self.elevations)): raise ValueError('Invalid elevation constraint')
        self.constraint=constraint
_UNITS={'m':1.,'cm':.01,'mm':.001,'ft':.3048,'in':.0254}
def convert_units(value,source,target):
    if source not in _UNITS or target not in _UNITS: raise ValueError('Unsupported length unit')
    return finite(finite(value)*_UNITS[source]/_UNITS[target])
def metres_to_feet(value): return convert_units(value,'m','ft')
def feet_to_metres(value): return convert_units(value,'ft','m')
