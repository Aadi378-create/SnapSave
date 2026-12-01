"""Prepare a private loopback SearXNG container; never install Docker/WSL or alter SnapSave's .env."""
import argparse
import json
from pathlib import Path
import secrets
import shutil
import subprocess

HERE=Path(__file__).resolve().parent
DEFAULT_RUNTIME=HERE.parents[2]/'.private-backups'/'private-search'


def prepare(runtime=DEFAULT_RUNTIME):
    runtime=Path(runtime).resolve()
    (runtime/'config').mkdir(parents=True,exist_ok=True);(runtime/'data').mkdir(exist_ok=True)
    # Preserve the per-instance secret and operator settings across repeated preparation.
    if not (runtime/'.env').exists():
        with (runtime/'.env').open('x',encoding='utf-8') as output:output.write('SEARXNG_SECRET='+secrets.token_hex(32)+'\n')
    for source,target in [(HERE/'compose.yaml',runtime/'compose.yaml'),(HERE/'settings.yml.example',runtime/'config/settings.yml')]:
        if not target.exists():shutil.copyfile(source,target)
    return runtime


def runtime_status():
    docker=shutil.which('docker')
    if not docker:return {'docker_cli':False,'docker_ready':False,'reason':'Docker CLI is not installed; install and start an official Docker Desktop Linux-container runtime'}
    try:
        checked=subprocess.run([docker,'info','--format','{{.OSType}}'],capture_output=True,text=True,timeout=10)
        compose=subprocess.run([docker,'compose','version'],capture_output=True,text=True,timeout=10)
        ready=checked.returncode==0 and checked.stdout.strip()=='linux' and compose.returncode==0
        return {'docker_cli':True,'docker_ready':ready,'reason':'Ready for Linux containers' if ready else 'Start Docker Desktop with Linux containers and Docker Compose'}
    except (OSError,subprocess.TimeoutExpired):
        return {'docker_cli':True,'docker_ready':False,'reason':'Docker engine did not respond'}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--start',action='store_true');parser.add_argument('--status',action='store_true');args=parser.parse_args()
    status=runtime_status()
    if args.status:print(json.dumps(status,indent=2));return
    runtime=prepare()
    print(json.dumps({'prepared':True,'private_runtime':str(runtime),'endpoint':'http://127.0.0.1:8088/search',**status},indent=2))
    if args.start:
        if not status['docker_ready']:parser.exit(2,status['reason']+'\n')
        result=subprocess.run([shutil.which('docker'),'compose','-f',str(runtime/'compose.yaml'),'up','-d'],cwd=runtime,timeout=180)
        if result.returncode:parser.exit(result.returncode,'SearXNG container did not start\n')
        print('Container start requested. Run check_search.py before enabling order discovery.')

if __name__=='__main__':main()
