"""Run all local suites before any paid calls; record real process outcomes."""
import json
import os
import subprocess
import sys
import time
from retrieval.core import ROOT, write_json


def main():
    base=ROOT/'data/phase323'
    env=dict(os.environ, PHASE2_INTEGRATION='1', PHASE3_ARTIFACTS='1', PYTHONUTF8='1')
    suites=[]
    for name in ['tests','tests_phase2','tests_phase21','tests_phase22','tests_phase3','tests_phase31','tests_phase32','tests_phase321','tests_phase322','tests_phase323']:
        python=ROOT/'.venv/Scripts/python.exe' if name=='tests' else __import__('pathlib').Path(sys.executable)
        start=time.perf_counter()
        p=subprocess.run([str(python),'-m','unittest','discover','-s',name,'-v'],cwd=ROOT,env=env,capture_output=True,encoding='utf8')
        log=p.stdout+p.stderr
        (base/(name+'.log')).write_text(log,encoding='utf8')
        import re
        count=re.search(r'Ran (\d+) tests?',log)
        skipped=re.search(r'skipped=(\d+)',log)
        item=dict(suite=name,exit_code=p.returncode,tests=int(count[1]) if count else 0,skipped=int(skipped[1]) if skipped else 0,seconds=time.perf_counter()-start)
        suites.append(item);print(item,flush=True)
    write_json(base/'test_results_before_generation.json',dict(all_passed=all(s['exit_code']==0 and s['tests']>0 and s['skipped']==0 for s in suites),total_tests=sum(s['tests'] for s in suites),suites=suites))
    if not all(s['exit_code']==0 for s in suites):raise SystemExit(1)

if __name__=='__main__': main()
