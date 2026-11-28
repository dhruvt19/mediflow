"""Read-only source inventory for the academic report. Writes only under this directory."""
import ast
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
EXCLUDE = {'.git', '.venv', 'node_modules', '.next', '__pycache__', '.ruff_cache', '.pytest_cache', '.mypy_cache', 'project-report', 'secrets', 'audit', 'reports', '.pgdata', '.runtime', 'runs'}

def expr(n):
    return ast.unparse(n) if n is not None else ''

def inspect_py(p):
    s = p.read_text(encoding='utf-8-sig')
    t = ast.parse(s)
    symbols = []
    for n in t.body:
        if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            row = {'name': n.name, 'line': n.lineno, 'end': n.end_lineno, 'kind': type(n).__name__, 'doc': ast.get_docstring(n) or ''}
            if isinstance(n, ast.ClassDef):
                row['bases'] = [expr(b) for b in n.bases]
                row['methods'] = [{'name': m.name, 'line': m.lineno, 'doc': ast.get_docstring(m) or '', 'signature': expr(m.args), 'calls': sorted(set(expr(c.func) for c in ast.walk(m) if isinstance(c, ast.Call)))} for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
                row['fields'] = [{'name': expr(x.target), 'type': expr(x.annotation), 'value': expr(x.value), 'line': x.lineno} for x in n.body if isinstance(x, ast.AnnAssign)]
                row['assigns'] = [{'name': expr(x.targets[0]), 'value': expr(x.value), 'line': x.lineno} for x in n.body if isinstance(x, ast.Assign)]
            else:
                row['signature'] = expr(n.args)
                row['returns'] = expr(n.returns)
            symbols.append(row)
    imports = sorted(set(n.module or '' for n in ast.walk(t) if isinstance(n, ast.ImportFrom)) | set(a.name for n in ast.walk(t) if isinstance(n, ast.Import) for a in n.names))
    routes=[]
    prefixes={}
    for n in t.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and expr(n.value.func)=='APIRouter':
            prefixes[expr(n.targets[0])]=next((ast.literal_eval(k.value) for k in n.value.keywords if k.arg=='prefix'),'')
    for n in t.body:
        if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)): continue
        for d in n.decorator_list:
            if isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and d.func.attr in {'get','post','put','patch','delete','head'}:
                route=ast.literal_eval(d.args[0]) if d.args else ''
                routes.append({'method':d.func.attr.upper(),'path':'/api/v1'+prefixes.get(expr(d.func.value),'')+route,'function':n.name,'line':n.lineno,'signature':expr(n.args),'returns':expr(n.returns),'options':{k.arg:expr(k.value) for k in d.keywords},'doc':ast.get_docstring(n) or '', 'calls':sorted(set(expr(c.func) for c in ast.walk(n) if isinstance(c,ast.Call))), 'raises':sorted(set(expr(x.exc.func) if isinstance(x.exc,ast.Call) else expr(x.exc) for x in ast.walk(n) if isinstance(x,ast.Raise) and x.exc))})
    return {'path':p.relative_to(ROOT).as_posix(),'lines':len(s.splitlines()),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'doc':ast.get_docstring(t) or '','imports':imports,'symbols':symbols,'routes':routes}

def main():
    files=[]; python=[]; frontend=[]; errors=[]
    paths=[]
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in EXCLUDE]
        paths.extend(Path(base)/n for n in names)
    for p in sorted(paths):
        if not p.is_file() or any(x in EXCLUDE for x in p.relative_to(ROOT).parts): continue
        rel=p.relative_to(ROOT).as_posix()
        # Private runtime/evidence payloads are inventoried by metadata only.
        if p.name.startswith('.env') and p.name not in {'.env.example','.env.test.example'}: continue
        files.append({'path':rel,'bytes':p.stat().st_size,'suffix':p.suffix})
        if p.suffix=='.py':
            try: python.append(inspect_py(p))
            except Exception as e: errors.append({'path':rel,'error':type(e).__name__})
        if p.suffix in {'.ts','.tsx','.css','.mjs'} and rel.startswith('frontend/'):
            s=p.read_text(encoding='utf-8-sig')
            frontend.append({'path':rel,'lines':len(s.splitlines()),'client':'"use client"' in s or "'use client'" in s,'imports':re.findall(r'from\s+[\'"]([^\'"]+)',s),'exports':re.findall(r'export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|interface|type)\s+(\w+)',s),'api_paths':sorted(set(re.findall(r'[\'"](/api/[^\'"\s]+)',s))),'fetches':s.count('fetch('),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    result={'date':'2026-11-21','root':str(ROOT),'files':files,'python':python,'frontend':frontend,'parse_errors':errors,'counts':dict(Counter(x['path'].split('/')[0] for x in files))}
    (OUT/'evidence/source-inventory.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'files':len(files),'python':len(python),'frontend':len(frontend),'routes':sum(len(x['routes']) for x in python),'counts':result['counts'],'errors':errors},indent=2))

if __name__=='__main__': main()
