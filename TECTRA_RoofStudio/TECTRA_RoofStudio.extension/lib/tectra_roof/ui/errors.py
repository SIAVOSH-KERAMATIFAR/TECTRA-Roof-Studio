"""Bootstrap-safe local error recording; no WPF dependency."""
import os, io, json, uuid, traceback, re, sys, tempfile
from tectra_roof.core.diagnostics import EventLog
from tectra_roof.core.version import CORE_VERSION
from tectra_roof.ui.application import PRODUCT_VERSION

def directory():
    root=os.environ.get('LOCALAPPDATA')
    if not root: raise IOError('LOCALAPPDATA unavailable')
    return os.path.join(root,'TECTRA','RoofStudio')
def _message(error):
    # Do not export arbitrary exception text (paths, credentials and model names may occur).
    # Preserve a recognized fixed message, otherwise retain type and a redaction notice.
    known=('LOCALAPPDATA unavailable','Unsupported context','Unknown or missing settings fields','Invalid units','Invalid theme','Invalid preset','Invalid diagnostics','External command context required')
    try: text=str(error)
    except Exception: text=''
    if text in known: return text
    if isinstance(error,IOError): return 'File operation failed; path and system message withheld for privacy.'
    if isinstance(error,ValueError): return 'Invalid value or resource; input text withheld for privacy.'
    return 'Exception message withheld (may contain local or private data).'
def record(command,error,folder=None):
    operation=uuid.uuid4().hex; folder=folder or directory()
    if not os.path.isdir(folder): os.makedirs(folder)
    frames=[{'file':os.path.basename(f[0]),'line':f[1],'function':f[2]} for f in traceback.extract_tb(sys.exc_info()[2])]
    payload={'command':command,'application_version':PRODUCT_VERSION,'core_version':CORE_VERSION,'message':_message(error),'stack':frames}
    EventLog(os.path.join(folder,'errors.jsonl')).write('ERROR','UI',PRODUCT_VERSION,operation,json.dumps(payload,ensure_ascii=True),exception=error)
    return operation
def recent(folder,limit=20):
    result=[]
    for name in ('errors.jsonl.1','errors.jsonl'):
        try:
            with io.open(os.path.join(folder,name),'r',encoding='utf-8') as f:
                for line in f:
                    try: result.append(json.loads(line))
                    except ValueError: pass
        except IOError: pass
    return result[-limit:]
def installation_history(folder,limit=10):
    entries=[]
    try:
        with io.open(os.path.join(folder,'installation.log'),'r',encoding='utf-8-sig') as f:
            for line in f:
                match=re.match(r'^([0-9T:+.Z-]+) (install|update|rollback|recover) (completed|failed)(?:: [0-9.]+)?\s*$',line)
                if match: entries.append(dict(timestamp=match.group(1),mode=match.group(2),status=match.group(3)))
    except (IOError,UnicodeError): pass
    return entries[-limit:]
def export_report(path,report):
    payload=json.dumps(report,ensure_ascii=True,indent=2,allow_nan=False)
    if len(payload)>1048576: raise ValueError('Diagnostic export exceeds safe size limit')
    folder=os.path.dirname(os.path.abspath(path)); fd,tmp=tempfile.mkstemp(prefix='tectra-report-',suffix='.tmp',dir=folder)
    try:
        os.close(fd)
        with io.open(tmp,'w',encoding='utf-8') as f: f.write(payload if isinstance(payload,type(u'')) else payload.decode('ascii'))
        if hasattr(os,'replace'): os.replace(tmp,path)
        elif os.path.exists(path):
            from System.IO import File
            File.Replace(tmp,path,tmp+'.previous')
        else: os.rename(tmp,path)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
def fail(command,error,folder=None):
    try:
        folder=folder or directory(); op=record(command,error,folder)
        path=os.path.join(folder,'TECTRA-recovery.json')
        export_report(path,{'operation':op,'application_version':PRODUCT_VERSION,'core_version':CORE_VERSION,'recent_errors':recent(folder),'installer_evidence':compatibility_evidence(folder),'runtime_verification':'not tested'})
        return 'TECTRA could not complete the command. Recovery report saved locally: '+path
    except Exception: return 'TECTRA could not complete the command; recovery report could not be saved.'
def run(command,uiapp,launcher=None):
    try:
        if launcher is None:
            from tectra_roof.ui.window import launch as launcher
        launcher(command,uiapp)
        return None
    except Exception as error: return fail(command,error)

MANDATORY_INSTALLER_CASES = ('fresh install with spaces and Unicode', 'unrelated extension protected', 'registered custom config without CLI', 'config accepts empty JSON array', 'config accepts multiple escaped Unicode roots and duplicates', 'config rejects non-string JSON elements', 'config rejects malformed or injected JSON', 'config rejects ambiguous or invalid sections and roots', 'config fallback requires confirmation and available roots', 'config failure detail preserves safe internal reason', 'managed evidence archives prior operation and compacts stages', 'CLI env parsing', 'multiple roots prefer existing owned installation', 'duplicates rejected', 'missing and stale roots', 'corrupt source rejected', 'corrupt inventory rejected', 'unexpected source file rejected', 'update removes obsolete inventory and preserves preferences', 'failed final verification restores prior version and retains backup', 'same version failed final verification restores backup', 'fresh failed final verification leaves no corrupt active extension', 'interrupted move recovered by dedicated command', 'rollback retains previous backup', 'tampered marker blocks unsafe quarantine', 'invalid deployment action refused', 'preflight accepts complete current fixture evidence', 'preflight rejects skipped or failed mandatory fixture', 'preflight rejects incomplete duplicate or stale fixture evidence', 'preflight rejects corrupt or incomplete package inventory', 'atomic report creation repeated updates and prior evidence', 'atomic report invalid destination and interrupted write', 'journal repeated atomic write retains prior state', 'locked report preserves prior and independent fallback', 'locked source prevents replacement', 'directory junction refused')

NATIVE_CASES = ('owned process runner','checkpoint release readiness','recovery with locked report','destination change refusal','nested evidence sanitization','verified journal retention')
WORKFLOW_CASES = ('actual isolated full workflow','actual repeated workflow blocked by locked report','actual repeated full preflight discovery failure')
_FAILURE_REASONS = ('Child process execution or exit verification failed', 'Operation failed; raw message withheld from exported evidence.', 'Invalid report or deployment path', 'File locked or access denied', 'Payload or identity validation failed', 'Mandatory fixture execution or validation failed', 'Destination discovery or confirmation failed', 'Deployment recovery requires inspection', 'Invalid userextensions value', 'Malformed userextensions JSON', 'Unsupported userextensions format', 'Ambiguous userextensions configuration', 'Ambiguous core configuration section', 'Invalid configuration section', 'Invalid configuration file', 'Atomic report readback failed', 'No explicit custom root setting in config', 'No available configured extension roots', 'Configured roots not confirmed', 'Relative registered root refused', 'Invalid registered extension root', 'Drive root refused', 'Extension or deployment subdirectory refused as root', 'Mandatory installer fixture failed or was skipped', 'Mandatory installer fixtures did not complete', 'Missing or invalid fixture result', 'Fixture evidence is stale or invalid', 'Unexpected or duplicate fixture result', 'Mandatory full workflow safety probe failed or incomplete', 'Full workflow probe evidence missing', 'Destination discovery fixture failure', 'Prior compatibility report exceeds safe archive limit', 'Prior evidence archive verification failed', 'Evidence archive requires TECTRA RoofStudio report directory', 'Empty array lost default root', 'JSON array lost element or order', 'Duplicate roots not normalized', 'Escaped Windows paths decoded incorrectly', 'Fallback lost custom root', 'Actionable config failure not retained', 'Private exception leaked', 'Full isolated workflow returned failure', 'Full workflow did not verify installation', 'Repeated preflight evidence incorrect', 'Configuration failure reason not retained', 'Expected one current failure report', 'Nested workflow diagnostic lost actual failure', 'Previous report not preserved', 'Failure incident not archived', 'Prior failure remains in current report folder', 'Redundant stage backups retained', 'Unknown temp file deleted', 'Current operation missing')
_FAILURE_IDS = ('CHILD_PROCESS_FAILED', 'CONFIG_ROOT_VALUE', 'CONFIG_JSON_MALFORMED', 'CONFIG_ROOT_FORMAT', 'CONFIG_DUPLICATE_KEY', 'CONFIG_DUPLICATE_SECTION', 'CONFIG_SECTION', 'CONFIG_FILE', 'REPORT_READBACK', 'CONFIG_ROOT_MISSING', 'CONFIG_ROOT_UNAVAILABLE', 'CONFIG_NOT_CONFIRMED', 'CONFIG_RELATIVE_ROOT', 'CONFIG_INVALID_ROOT', 'CONFIG_DRIVE_ROOT', 'CONFIG_NESTED_ROOT', 'FIXTURE_FAILED', 'FIXTURE_INCOMPLETE', 'FIXTURE_RESULT_MISSING', 'FIXTURE_STALE', 'FIXTURE_DUPLICATE', 'WORKFLOW_FAILED', 'WORKFLOW_RESULT_MISSING', 'DISCOVERY_TEST_FAILED', 'INSTALL_UNKNOWN', 'INSTALL_PATH', 'INSTALL_ACCESS', 'INSTALL_INTEGRITY', 'INSTALL_FIXTURE', 'INSTALL_DISCOVERY', 'INSTALL_RECOVERY', 'REPORT_ARCHIVE_LIMIT', 'REPORT_ARCHIVE_INTEGRITY', 'REPORT_ARCHIVE_PATH', 'CONFIG_EMPTY_TEST', 'CONFIG_ARRAY_TEST', 'CONFIG_DUPLICATE_TEST', 'CONFIG_ESCAPE_TEST', 'CONFIG_FALLBACK_TEST', 'CONFIG_DIAGNOSTIC_TEST', 'CONFIG_PRIVACY_TEST', 'WORKFLOW_DEPLOY_FAILED', 'WORKFLOW_NOT_VERIFIED', 'WORKFLOW_EVIDENCE_INVALID', 'WORKFLOW_DIAGNOSTIC_INVALID', 'WORKFLOW_RETENTION_INVALID', 'WORKFLOW_NESTED_FAILURE_INVALID', 'REPORT_ARCHIVE_TEST', 'REPORT_INCIDENT_TEST', 'REPORT_CURRENT_TEST', 'REPORT_COMPACTION_TEST', 'REPORT_UNKNOWN_TEMP_TEST', 'REPORT_CURRENT_OPERATION_TEST')
def _safe_installer_failure(value):
    if not isinstance(value,dict): return None
    result={}
    for key in ('exception_type','inner_exception_type'):
        v=value.get(key,'')
        if isinstance(v,(str,type(u''))) and re.match(r'^System\.[A-Za-z0-9_.]{1,100}$',v): result[key]=v
    if value.get('script') in ('Deploy.ps1','Preflight.ps1','ProcessRunner.ps1','test_deploy.ps1','test_workflow.ps1','test_process_runner.ps1','test_rc04_c02.ps1'): result['script']=value['script']
    code=value.get('error_code','')
    if isinstance(code,(str,type(u''))) and re.match(r'^-?[0-9]{1,10}$',code): result['error_code']=code
    if type(value.get('line')) is int and 0<=value['line']<=100000: result['line']=value['line']
    if value.get('error_id') in _FAILURE_IDS: result['error_id']=value['error_id']
    if value.get('reason') in _FAILURE_REASONS: result['reason']=value['reason']
    return result or None

def _safe_process_evidence(value):
    if not isinstance(value,dict): return None
    result={}
    for key in ('started','timed_out','drain_timed_out','drained','termination_confirmed','output_truncated'):
        if type(value.get(key)) is bool: result[key]=value[key]
    for key in ('elapsed_ms','stdout_chars','stderr_chars','native_error'):
        if type(value.get(key)) is int and 0<=value[key]<=1000000000: result[key]=value[key]
    if 'exit_code' in value and (value['exit_code'] is None or (type(value['exit_code']) is int and -2147483648<=value['exit_code']<=2147483647)): result['exit_code']=value['exit_code']
    if value.get('validation') in ('pending','PASS','FAIL'): result['validation']=value['validation']
    if value.get('outcome') in ('launch_failed','process_timeout','drain_timeout','termination_unconfirmed','drain_failed','exit_unavailable','process_error','nonzero_exit','exited_zero'): result['outcome']=value['outcome']
    error_type=value.get('error_type','')
    if isinstance(error_type,(str,type(u''))) and re.match(r'^System\.[A-Za-z0-9_.]{1,100}$',error_type): result['error_type']=error_type
    return result or None

def _safe_probe_context(value):
    if not isinstance(value,dict): return None
    result={}
    op=value.get('operation_id','')
    if isinstance(op,(str,type(u''))) and re.match(r'^[a-f0-9]{32}$',op): result['operation_id']=op
    if value.get('stage') in ('environment','payload','fixtures','native','workflow','discovery','revalidate','deployment','completed'): result['stage']=value['stage']
    for key in ('failure','fixture_failure'):
        item=_safe_installer_failure(value.get(key))
        if item: result[key]=item
    if type(value.get('fixture_exit_code')) is int and -2147483648<=value['fixture_exit_code']<=2147483647: result['fixture_exit_code']=value['fixture_exit_code']
    if type(value.get('live_deployment_attempted')) is bool: result['live_deployment_attempted']=value['live_deployment_attempted']
    if isinstance(value.get('failed_fixtures'),list):
        rows=[]; seen=set()
        for item in value['failed_fixtures'][:36]:
            if not isinstance(item,dict) or item.get('name') not in MANDATORY_INSTALLER_CASES or item.get('name') in seen or item.get('status') not in ('FAIL','SKIP'): continue
            seen.add(item['name']); row={'name':item['name'],'status':item['status']}; f=_safe_installer_failure(item.get('failure'))
            if f: row['failure']=f
            rows.append(row)
        result['failed_fixtures']=rows
    return result or None

def _verified_process(value):
    safe=_safe_process_evidence(value)
    return bool(safe and safe.get('started') is True and safe.get('timed_out') is False and safe.get('drain_timed_out') is False and safe.get('drained') is True and safe.get('termination_confirmed') is True and type(safe.get('exit_code')) is int and safe['exit_code']==0 and safe.get('validation')=='PASS' and safe.get('outcome')=='exited_zero' and not value.get('error_type'))

def _primary_compatibility_evidence(folder):
    """Allowlisted, version-bound local evidence; not independent certification."""
    path=os.path.join(folder,'compatibility.json')
    if not os.path.isfile(path): return {'status':'not available'}
    try:
        if os.path.getsize(path)>256*1024: raise ValueError('oversized evidence')
        with io.open(path,'r',encoding='utf-8-sig') as f: data=json.load(f)
        if data.get('schema')!=1 or data.get('product')!='tectra-roof-studio': raise ValueError('identity')
        if data.get('version')!=PRODUCT_VERSION: return {'status':'stale'}
        if not re.match(r'^[a-f0-9]{32}$',data.get('run_id','')): raise ValueError('run identifier')
        if not re.match(r'^\d+(\.\d+){1,3}$',data.get('powershell','')): raise ValueError('engine')
        if data.get('mode') not in ('install','update','rollback','recover'): raise ValueError('mode')
        status=data.get('status')
        if status not in ('started','blocked','installed','rolled back','recovered'): raise ValueError('status')
        cases=data.get('fixture_results',[]); seen=set(); safe=[]
        if not isinstance(cases,list): raise ValueError('cases')
        for item in cases:
            name=item.get('name'); state=item.get('status')
            if name not in MANDATORY_INSTALLER_CASES or name in seen or state not in ('PASS','FAIL','SKIP'): raise ValueError('case')
            seen.add(name); item_safe={'name':name,'status':state}
            failure=_safe_installer_failure(item.get('failure'))
            if failure and state=='FAIL': item_safe['failure']=failure
            safe.append(item_safe)
        if status=='installed' and (data.get('installed_version')!=PRODUCT_VERSION or not re.match(r'^[a-f0-9]{64}$',data.get('installed_marker_sha256',''))): raise ValueError('installed identity')
        workflow=data.get('workflow_results',[]); workflow_seen=set(); workflow_safe=[]
        if not isinstance(workflow,list): raise ValueError('workflow cases')
        for item in workflow:
            name=item.get('name'); state=item.get('status')
            if name not in WORKFLOW_CASES or name in workflow_seen or state not in ('PASS','FAIL','SKIP'): raise ValueError('workflow case')
            workflow_seen.add(name); row={'name':name,'status':state}
            failure=_safe_installer_failure(item.get('failure'))
            if failure and state=='FAIL': row['failure']=failure
            if state=='FAIL':
                ctx=_safe_probe_context(item.get('probe_context'))
                if ctx: row['probe_context']=ctx
            workflow_safe.append(row)
        native=data.get('native_results',[]); native_seen=set(); native_safe=[]
        if not isinstance(native,list): raise ValueError('native cases')
        for item in native:
            name=item.get('name'); state=item.get('status')
            if name not in NATIVE_CASES or name in native_seen or state not in ('PASS','FAIL','SKIP'): raise ValueError('native case')
            native_seen.add(name); row={'name':name,'status':state}
            failure=_safe_installer_failure(item.get('failure'))
            if failure and state=='FAIL': row['failure']=failure
            native_safe.append(row)
        if status=='installed':
            if data.get('mode') not in ('install','update') or data.get('native_regression')!='PASS' or native_seen!=set(NATIVE_CASES) or any(t['status']!='PASS' for t in native_safe): raise ValueError('incomplete native gate')
            if not all(_verified_process(data.get(k)) for k in ('fixture_process','native_process','workflow_process')): raise ValueError('incomplete process proof')
            if data.get('workflow_probe')!='PASS' or workflow_seen!=set(WORKFLOW_CASES) or any(t['status']!='PASS' for t in workflow_safe): raise ValueError('incomplete workflow probe')
            if seen!=set(MANDATORY_INSTALLER_CASES) or any(t['status']!='PASS' for t in safe) or data.get('payload')!='verified' or data.get('discovery')!='confirmed' or data.get('installation') not in ('verified','verified/reporting degraded'): raise ValueError('incomplete success')
        if status in ('rolled back','recovered'):
            if data.get('mode')!=('rollback' if status=='rolled back' else 'recover') or data.get('discovery')!='confirmed' or data.get('installation') not in ('verified','verified/reporting degraded'): raise ValueError('incomplete recovery success')
            if data.get('payload')!='not applicable to recovery/rollback': raise ValueError('recovery scope')
            if status=='recovered':
                expected=data.get('recovery_expected'); actual=data.get('recovery_verified')
                if expected not in ('absence','verified identity') or actual!=expected: raise ValueError('incomplete recovery proof')
                if expected=='absence' and (data.get('installed_version') or data.get('installed_marker_sha256')): raise ValueError('unexpected recovered target')
                if expected=='verified identity' and (not re.match(r'^\d+\.\d+\.\d+$',data.get('installed_version','')) or not re.match(r'^[a-f0-9]{64}$',data.get('installed_marker_sha256',''))): raise ValueError('missing recovered identity')
        result={'status':status,'version':PRODUCT_VERSION,'run_id':data['run_id'],'mode':data['mode'],'powershell':data['powershell'],'fixture_results':safe,'workflow_results':workflow_safe,'workflow_probe':data.get('workflow_probe') if data.get('workflow_probe') in ('PASS','FAIL','started','not attempted','not applicable to recovery/rollback') else 'unknown'}
        result['native_results']=native_safe; result['native_regression']=data.get('native_regression') if data.get('native_regression') in ('PASS','FAIL','started','not attempted') else 'unknown'
        for k in ('recovery_expected','recovery_verified'):
            if data.get(k) in ('absence','verified identity'): result[k]=data[k]
        if data.get('reporting') in ('normal','degraded'): result['reporting']=data['reporting']
        for k in ('failure','fixture_failure','workflow_failure','native_failure'):
            failure=_safe_installer_failure(data.get(k))
            if failure: result[k]=failure
        for k in ('fixture_process','native_process','workflow_process'):
            process=_safe_process_evidence(data.get(k))
            if process: result[k]=process
        if isinstance(data.get('discovery_processes'),list):
            result['discovery_processes']=[p for p in (_safe_process_evidence(v) for v in data['discovery_processes'][:8]) if p]
        if data.get('stage') in ('environment','payload','fixtures','native','workflow','discovery','revalidate','deployment','completed'): result['stage']=data['stage']
        if re.match(r'^\d{4}-\d{2}-\d{2}T[0-9:.]+Z$',data.get('timestamp_utc','')): result['timestamp_utc']=data['timestamp_utc']
        for k,allowed in [('payload',('not checked','verified','failed','not applicable to recovery/rollback')),('discovery',('not checked','confirmed')),('installation',('not attempted','started','verified','verified/reporting degraded','failed/recovered','failed/recovery required','final verification failed','failed; no recovery confirmation','failed or interrupted; recovery may be required'))]:
            result[k]=data[k] if data.get(k) in allowed else 'unknown'
        if re.match(r'^\d+\.\d+\.\d+$',data.get('installed_version','')): result['installed_version']=data['installed_version']
        if re.match(r'^[a-f0-9]{64}$',data.get('installed_marker_sha256','')): result['installed_marker_sha256']=data['installed_marker_sha256']
        return result
    except Exception: return {'status':'invalid'}


def compatibility_evidence(folder):
    primary=_primary_compatibility_evidence(folder)
    # A locked/oversized primary report may describe an older operation. Do not silently
    # display it as current when a newer independently written fallback is available.
    try:
        path=os.path.join(folder,'compatibility.json')
        primary_time=os.path.getmtime(path) if os.path.isfile(path) else 0
        candidates=[]
        for name in os.listdir(folder):
            if not re.match(r'^TECTRA-install-failure-[a-f0-9]{32}\.json$',name): continue
            file=os.path.join(folder,name)
            if os.path.islink(file) or not os.path.isfile(file): continue
            mtime=os.path.getmtime(file)
            if mtime>=primary_time and os.path.getsize(file)<=262144: candidates.append((mtime,name,file))
        for _,name,file in sorted(candidates,reverse=True)[:8]:
            with io.open(file,'r',encoding='utf-8-sig') as f: value=json.load(f)
            op=value.get('operation_id','')
            if value.get('schema')!=1 or value.get('product')!='tectra-roof-studio' or value.get('version')!=PRODUCT_VERSION or name!='TECTRA-install-failure-'+op+'.json': continue
            if type(value.get('verified_deployment')) is not bool: continue
            if value['verified_deployment'] and value.get('installation')!='verified/reporting degraded': continue
            result={'status':'reporting degraded; review independent report' if value['verified_deployment'] else 'blocked','reporting':'degraded','operation_id':op,'verified_deployment':value['verified_deployment'],'primary_status':primary['status']}
            failure=_safe_installer_failure(value.get('failure'))
            if failure: result['failure']=failure
            if value.get('mode') in ('install','update','rollback','recover'): result['mode']=value['mode']
            if value.get('recovery_required') in ('required','no active journal','unknown','not applicable'): result['recovery_required']=value['recovery_required']
            if value.get('recovery_expected') in ('absence','verified identity') and value.get('recovery_verified')==value.get('recovery_expected'): result['recovery_verified']=value['recovery_verified']
            return result
    except (IOError,OSError,ValueError,TypeError,AttributeError): pass
    return primary
