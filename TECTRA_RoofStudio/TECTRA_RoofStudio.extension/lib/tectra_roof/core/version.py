import re
try: string_types=(basestring,)
except NameError: string_types=(str,)
CORE_VERSION = '0.1.3'
SCHEMA_VERSION = 1
TARGET_REVIT = '2027'
def version_tuple(value):
    if not isinstance(value, string_types) or not re.match(r'^\d+\.\d+\.\d+\Z',value): raise ValueError('Expected numeric semantic version')
    return tuple(int(x) for x in value.split('.'))
def compatible(actual, minimum):
    a,b=version_tuple(actual),version_tuple(minimum)
    return a[0]==b[0] and a>=b and (a[0]!=0 or a[1]==b[1])
