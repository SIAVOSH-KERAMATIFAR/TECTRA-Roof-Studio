"""Stage the changed installer in an isolated CI-only distribution, never a release."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
def main():
    subprocess.run([sys.executable,'-B',str(ROOT/'ci/prepare_native_fixture.py')],check=True)
    package=Path(os.environ['RUNNER_TEMP'])/'tectra-ci-only-package'
    target=package/'installer/Deploy.ps1'
    old=target.read_bytes()
    if hashlib.sha1(b'blob '+str(len(old)).encode()+b'\0'+old).hexdigest()!='440ed6445da413ed94d3f90dabebff5a938904a8':
        raise RuntimeError('Unexpected original installer')
    candidate=(ROOT/'development/a007/installer_overlay/installer/Deploy.ps1').read_bytes()
    if candidate==old: raise RuntimeError('No candidate change')
    manifest=package/'releases/FILE_MANIFEST.sha256'
    data=manifest.read_text(encoding='utf-8')
    old_line=hashlib.sha256(old).hexdigest()+'  installer/Deploy.ps1'
    if data.count(old_line)!=1: raise RuntimeError('Fixture manifest mismatch')
    target.write_bytes(candidate)
    manifest.write_bytes(data.replace(old_line,hashlib.sha256(candidate).hexdigest()+'  installer/Deploy.ps1').encode('utf-8'))
    print('Staged A007 candidate installer, preserved original repository bytes; CI-only distribution')
if __name__=='__main__': main()
