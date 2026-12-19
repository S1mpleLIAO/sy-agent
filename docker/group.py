"""Group processes that already share an image. Docker init reaps descendants."""
import os
import signal
import subprocess
import sys
import time
import urllib.request

processes = {}
closing = False

def request_stop(signum, frame):
    global closing
    closing = True

def start(name, command, env=None):
    print(f"[{name}] start", flush=True)
    processes[name] = subprocess.Popen(command, env=env, start_new_session=True)

def alive():
    for name, p in processes.items():
        if p.poll() is not None:
            raise RuntimeError(f"{name} exited with {p.returncode}")

def stop(names, timeout):
    group = [processes[n] for n in names if n in processes]
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for p in group:
            if p.poll() is None:
                try:
                    if sig == signal.SIGTERM:
                        p.terminate()
                    else:
                        os.killpg(p.pid, sig)
                except ProcessLookupError:
                    pass
        limit = time.monotonic() + timeout
        for p in group:
            try:
                p.wait(max(0.1, limit-time.monotonic()))
            except subprocess.TimeoutExpired:
                pass

def knowwork():
    worker = os.environ.copy()
    worker['KNOWWORK_INTERNAL_URL'] = 'http://'+worker['KNOWWORK_INTERNAL_HOST']+':'+worker['KNOWWORK_INTERNAL_PORT']
    api = worker.copy()
    for key in ('JOB_CORE_SLOTS','JOB_ANALYSIS_SLOTS','JOB_GRACE_SECONDS','INTERNAL_URL'):
        api.pop('KNOWWORK_'+key, None)
    for key in ('INTERNAL_HOST','INTERNAL_PORT','PUBLIC_HOST','PUBLIC_PORT','MIGRATION_DATABASE_URL','APP_DB_ROLE'):
        worker.pop('KNOWWORK_'+key, None)
    worker['KNOWWORK_AUTO_MIGRATE'] = 'false'
    start('api', [sys.executable, '-m', 'knowwork_server'], api)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    limit = time.monotonic()+210
    while not closing:
        alive()
        try:
            with opener.open('http://127.0.0.1:8000/health', timeout=3) as response:
                response.read()
            break
        except OSError:
            if time.monotonic() > limit:
                raise RuntimeError('API startup timed out')
            time.sleep(1)
    if not closing:
        start('worker',[sys.executable,'-m','knowwork_server.ops.worker'], worker)

def frappe():
    env = {k:v for k,v in os.environ.items() if k not in {
        'FRAPPE_SITE_NAME_HEADER','BACKEND','SOCKETIO','CLIENT_MAX_BODY_SIZE',
        'PROXY_READ_TIMEOUT','UPSTREAM_REAL_IP_ADDRESS'}}
    start('websocket', ['node','/home/frappe/frappe-bench/apps/frappe/socketio.js'],env)
    start('scheduler', ['bench','schedule'],env)
    start('queue-short', ['bench','worker','--queue','short,default'],env)
    start('queue-long', ['bench','worker','--queue','long,default,short'],env)
    start('nginx', ['nginx-entrypoint.sh'])

if __name__=='__main__':
    signal.signal(signal.SIGTERM,request_stop)
    signal.signal(signal.SIGINT,request_stop)
    try:
        {'frappe':frappe,'knowwork':knowwork}[sys.argv[1]]()
        while not closing:
            alive()
            time.sleep(0.5)
    finally:
        stop(['worker'],65)
        stop(processes.keys()-{'worker'}, 25)
