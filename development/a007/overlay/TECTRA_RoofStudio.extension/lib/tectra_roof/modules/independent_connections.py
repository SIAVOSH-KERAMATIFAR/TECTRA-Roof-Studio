"""Independent C15/C16 owned source contracts. No structural capacity claim."""
import re
from tectra_roof.contracts.project import identifier
from tectra_roof.modules.independent_beams import ROLES

PRIMARY_ROLES=tuple(x for x in ROLES if x!='transfer_beam')
FIELDS=set(('uid','system_id','component_id','module_id','role','fingerprint'))
def validate_sources(template,rows):
    if template not in ('C15','C16','C17'): raise ValueError('Unsupported independent connection template')
    if not isinstance(rows,(list,tuple)) or len(rows)!=2: raise ValueError('Select exactly two owned members')
    out=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!=FIELDS: raise ValueError('Invalid connection source record')
        for field in FIELDS: identifier(row[field])
        if not re.match(r'^[a-f0-9]{64}\Z',row['fingerprint']): raise ValueError('Missing verified source fingerprint')
        role=row['role']
        if (role=='column' and row['module_id']!='M10') or (role!='column' and (role not in ROLES or row['module_id']!='M06')):
            raise ValueError('Source is not an owned independent beam or column')
        out.append(dict(row))
    if out[0]['uid']==out[1]['uid'] or (out[0]['system_id'],out[0]['component_id'])==(out[1]['system_id'],out[1]['component_id']):
        raise ValueError('Duplicate connection source')
    roles=[r['role'] for r in out]
    if template in ('C15','C17'):
        if roles.count('column')!=1 or not any(r in PRIMARY_ROLES for r in roles): raise ValueError(template+' requires a primary beam and column')
        out.sort(key=lambda r:r['role']!='column')
    else:
        if roles.count('transfer_beam')!=1 or not any(r in PRIMARY_ROLES+('column',) for r in roles): raise ValueError('C16 requires a transfer beam and explicit supporting member')
        out.sort(key=lambda r:r['role']=='transfer_beam')
    return out

def referenced_system(record,system_id,uids):
    """Malformed cross-system metadata must not permit destructive updates."""
    if 'connection_sources' not in record:
        if record.get('connection_template') is not None or (record.get('plan') or {}).get('mode')=='independent_connection':
            raise ValueError('Independent connection source inventory missing')
        return False
    rows=validate_sources(record.get('connection_template'),record['connection_sources'])
    return any(r['system_id']==system_id or r['uid'] in uids for r in rows)

def verify_sources_unchanged(expected,actual,template):
    if validate_sources(template,expected)!=validate_sources(template,actual):
        raise ValueError('Native connection changed source geometry, parameters or ownership')
    return True


def validate_connection_record(record,configuration):
    """The storage dependency record must match the owned M11 component."""
    if configuration.get('role')!='independent_connection' or (record.get('plan') or {}).get('mode')!='independent_connection':
        raise ValueError('Invalid independent connection role or mode')
    template=record.get('connection_template')
    if template!=configuration.get('template'):
        raise ValueError('Independent connection template mismatch')
    return verify_sources_unchanged(record.get('connection_sources'),configuration.get('sources'),template)
