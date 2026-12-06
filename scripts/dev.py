"""Start the three independently addressable APIs and the web preview."""
from pathlib import Path
import os
import shutil
import socket
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
NODE=shutil.which('node') or str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node')
def main():
    def stop_handler(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop_handler)
    pidfile=ROOT/'runtime'/'dev.pid'
    if '--stop' in sys.argv or '--restart' in sys.argv:
        if pidfile.exists():
            pid=int(pidfile.read_text())
            inspected=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
            if inspected.returncode==0 and str(ROOT/'scripts'/'dev.py') in inspected.stdout:
                os.kill(pid,signal.SIGTERM)
                for _ in range(100):
                    if subprocess.run(['ps','-p',str(pid)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0:break
                    time.sleep(.1)
                else:raise SystemExit('Previous development session did not stop; inspect its log before restarting.')
            elif inspected.returncode==0:
                raise SystemExit('PID file does not identify this project; no process was stopped.')
            elif 'Operation not permitted' in inspected.stderr:
                raise SystemExit('Process inspection requires local process permissions.')
            pidfile.unlink(missing_ok=True)
        if '--stop' in sys.argv:
            print('Flightwise development session stopped.');return
    for port in (8011,8012,8013,5173):
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1',port))==0:
                raise SystemExit(f'Port {port} is already in use; stop your previous Flightwise session or choose free ports.')
    (ROOT/'runtime').mkdir(exist_ok=True)
    (ROOT/'runtime'/'dev.pid').write_text(str(os.getpid()))
    logdir=ROOT/'runtime'/'logs';logdir.mkdir(parents=True,exist_ok=True)
    children=[];files=[]
    specs=[('profile',[sys.executable,'-m','uvicorn','services.profile.main:app','--host','127.0.0.1','--port','8011']),('dataset',[sys.executable,'-m','uvicorn','services.dataset.main:app','--host','127.0.0.1','--port','8012']),('analytics',[sys.executable,'-m','uvicorn','services.analytics.main:app','--host','127.0.0.1','--port','8013']),('frontend',[NODE,str(ROOT/'frontend/node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port','5173'])]
    try:
        for name,cmd in specs:
            log=(logdir/f'{name}.log').open('a');files.append(log)
            children.append((name,subprocess.Popen(cmd,cwd=ROOT/'frontend' if name=='frontend' else ROOT,stdout=log,stderr=subprocess.STDOUT)))
        print('Flightwise local preview: http://127.0.0.1:5173',flush=True)
        print('API docs: ports 8011, 8012, 8013 /docs. Logs: runtime/logs. Ctrl+C stops these processes.',flush=True)
        while True:
            for name,p in children:
                if p.poll() is not None:
                    print((logdir/f'{name}.log').read_text()[-4000:])
                    raise SystemExit(f'{name} exited with {p.returncode}')
            time.sleep(1)
    except KeyboardInterrupt:pass
    finally:
        for _,p in children:
            if p.poll() is None:p.terminate()
        for _,p in children:
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill()
        for f in files:f.close()
        pidfile=ROOT/'runtime'/'dev.pid'
        if pidfile.exists() and pidfile.read_text()==str(os.getpid()):pidfile.unlink()

if __name__=='__main__':main()
