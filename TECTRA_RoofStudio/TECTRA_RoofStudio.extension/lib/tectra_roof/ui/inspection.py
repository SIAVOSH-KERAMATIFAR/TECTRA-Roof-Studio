"""Read-only installed payload checks. Integrity against inventory, not authentication."""
import os, io, json, hashlib, re, ast, struct, zlib
from xml.etree import ElementTree as ET
from tectra_roof.core.config import load_config
from tectra_roof.core.registry import Registry
PRODUCT='tectra-roof-studio'
IDENTITY='TECTRA_RoofStudio.extension'
BASE=('resources/modules.json','resources/presets/famagusta.json','resources/ui/Studio.xaml','resources/ui/Theme.xaml')
BUTTONS=('Open Roof Studio','System Manager','Run Diagnostics','Settings')
REQUIRED=BASE+tuple('TECTRA Roof Studio.tab/Roof Studio.panel/'+name+'.pushbutton/'+file for name in BUTTONS for file in ('script.py','bundle.yaml','icon.png'))
try: string_types=(basestring,)
except NameError: string_types=(str,)
def read_json(path):
    with io.open(path,'r',encoding='utf-8-sig') as f: return json.load(f)
def safe_path(root,rel):
    if not isinstance(rel,string_types) or not rel or '\\' in rel or ':' in rel or any(not p or p in ('.','..') or p.endswith(('.', ' ')) for p in rel.split('/')): raise ValueError('Unsafe inventory path')
    path=root
    for part in rel.split('/'):
        path=os.path.join(path,part)
        if os.path.islink(path): raise ValueError('Linked resource refused')
    if not os.path.normcase(os.path.realpath(path)).startswith(os.path.normcase(os.path.realpath(root))+os.sep): raise ValueError('Resource outside extension')
    return path
def png_valid(raw):
    if not raw.startswith(b'\x89PNG\r\n\x1a\n'): return False
    offset=8; first=True; image=False
    while offset+12<=len(raw):
        n=struct.unpack('>I',raw[offset:offset+4])[0]; end=offset+12+n
        if end>len(raw): return False
        kind=raw[offset+4:offset+8]; data=raw[offset+8:end-4]
        if (zlib.crc32(kind+data)&0xffffffff)!=struct.unpack('>I',raw[end-4:end])[0]: return False
        if first and (kind!=b'IHDR' or n!=13 or min(struct.unpack('>II',data[:8]))<1): return False
        first=False
        if kind==b'IDAT': image=True
        if kind==b'IEND': return image and n==0 and end==len(raw)
        offset=end
    return False
def structure(path,rel,raw):
    if rel.endswith('.xaml'):
        root=ET.fromstring(raw); ns='{http://schemas.microsoft.com/winfx/2006/xaml/presentation}'
        return root.tag==ns+('Window' if rel.endswith('Studio.xaml') else 'ResourceDictionary')
    if rel=='resources/modules.json': return bool(Registry.load(path).modules)
    if rel=='resources/presets/famagusta.json': load_config(path); return True
    if rel.endswith('.png'): return png_valid(raw)
    if rel.endswith('.py'): ast.parse(raw); return True
    if rel.endswith('.yaml'): return bool(re.search(br'(?m)^title:\s*\S+',raw))
    if rel.endswith('.json'): read_json(path); return True
    return True # opaque files: byte integrity only

def inspect(root,version):
    meta={'identity':'unavailable','version':'unavailable','status':'invalid','identity_valid':False,'version_valid':False,'inventory_valid':False,'runtime':'not tested'}; inventory={}; valid_inventory=False
    marker={'exists':False,'readable':False,'structure_valid':False,'checksum_valid':None,'status':'missing','runtime':'not tested'}
    try:
        marker_path=safe_path(root,'tectra-install.json'); marker['exists']=os.path.isfile(marker_path)
        with open(marker_path,'rb') as f: f.read()
        marker['readable']=True; marker['status']='invalid'
        data=read_json(marker_path); marker['structure_valid']=isinstance(data,dict); meta['identity_valid']=data.get('product')==PRODUCT and data.get('extension')==IDENTITY; meta['version_valid']=data.get('version')==version
        if meta['identity_valid']: meta['identity']=PRODUCT
        if meta['version_valid']: meta['version']=version
        seen=set()
        for entry in data['files']:
            rel=entry['path']; safe_path(root,rel); digest=entry['sha256']
            if rel.lower() in seen or rel=='tectra-install.json' or not isinstance(digest,string_types) or not re.match(r'^[a-f0-9]{64}$',digest): raise ValueError('Invalid inventory')
            seen.add(rel.lower()); inventory[rel]=digest
        if not set(REQUIRED).issubset(inventory): raise ValueError('Required inventory missing')
        valid_inventory=True
    except Exception: pass
    meta['inventory_valid']=valid_inventory
    details={}
    for rel in sorted(set(REQUIRED).union(inventory)):
        d={'exists':False,'readable':False,'structure_valid':False,'checksum_valid':False,'status':'missing','runtime':'not tested'}
        try:
            path=safe_path(root,rel); d['exists']=os.path.isfile(path)
            if d['exists']:
                d['status']='invalid'
                with open(path,'rb') as f: raw=f.read()
                d['readable']=True; d['checksum_valid']=rel in inventory and hashlib.sha256(raw).hexdigest()==inventory[rel]
                d['structure_valid']=structure(path,rel,raw)
                if valid_inventory and meta['identity_valid'] and meta['version_valid'] and d['checksum_valid'] and d['structure_valid']: d['status']='verified'
        except Exception: d['status']='invalid'
        details[rel]=d
    # Detect unlisted files (bytecode caches are excluded; never trusted as payload).
    unexpected=[]
    for folder,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d!='__pycache__']
        for name in files:
            rel=os.path.relpath(os.path.join(folder,name),root).replace(os.sep,'/')
            if rel!='tectra-install.json' and not rel.endswith('.pyc') and rel not in inventory: unexpected.append(rel)
    meta['unexpected_count']=len(unexpected)
    if valid_inventory and meta['identity_valid'] and meta['version_valid'] and not unexpected and all(d['status']=='verified' for d in details.values()): meta['status']='verified'
    marker['status']=meta['status'] if marker['exists'] else 'missing'
    marker['identity_valid']=meta['identity_valid']; marker['version_valid']=meta['version_valid']
    details['tectra-install.json']=marker
    return meta,details
