import math
class ValidationResult(object):
    def __init__(self): self.errors=[]; self.warnings=[]
    @property
    def valid(self): return not self.errors
    def require(self,condition,message):
        if not condition: self.errors.append(message)
    def raise_if_invalid(self):
        if self.errors: raise ValueError('; '.join(self.errors))
def positive(value):
    try:
        v=float(value)
        return not isinstance(value,bool) and v>0 and not math.isinf(v) and not math.isnan(v)
    except (ValueError,TypeError,OverflowError): return False
