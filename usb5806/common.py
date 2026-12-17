"""Deterministic project primitives. No external libraries needed on the drawing host."""
from uuid import UUID,uuid5
import json
NAME='USB5806_Lab'
LIBNAME='HubLab'
NS=UUID('41b2d204-6a6b-42c4-a8d3-a70c4abefef0')
def uid(*keys):
    return str(uuid5(NS,'/'.join(map(str,keys))))
def q(s):
    return json.dumps(s,ensure_ascii=False)
def uuid(*args):
    return '(uuid "'+uid(*args)+'")'
def num(n):
    s=f'{n:.6f}'.rstrip('0').rstrip('.')
    return '0' if s=='-0' else s
def pair(x,y):
    return num(x)+' '+num(y)
def textout(path,s):
    path.write_bytes((s.rstrip()+'\n').encode('utf-8'))
def jsonout(path,data):
    textout(path,json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False))
