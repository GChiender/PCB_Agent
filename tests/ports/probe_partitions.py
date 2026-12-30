"""Compare terminal partitions in a net after every single copper-object cut."""
from collections import defaultdict,Counter
from pathlib import Path
import json
import hashlib
import sys

import networkx as nx
from portguard.copper import copper_parts, drill_trees, contacts
from portguard.audit import require


def freeze(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def partitions(graph,pads,removed):
    # Keep physical pad UUIDs separate even where a pin name occurs more than once.
    todo=set(graph)-removed
    groups=[]
    while todo:
        root=todo.pop()
        stack=[root]
        members=set()
        while stack:
            i=stack.pop()
            if i in pads:
                members.add(pads[i])
            for nxt in graph[i]:
                if nxt in todo:
                    todo.remove(nxt)
                    stack.append(nxt)
        if members:
            groups.append(sorted(members))
    return sorted(groups)


def net_sweep(snapshot):
    holes=drill_trees(snapshot)
    bynet=defaultdict(lambda: {k:[]for k in ("pads","vias","tracks","filled")})
    for k in ("pads","vias","tracks","filled"):
        for i,o in enumerate(snapshot[k],1):
            if o["net"]:
                bynet[o["net"]][k].append(dict(o,key=k[0]+str(i)))
    totals={}
    for n,parts in sorted(bynet.items()):
        layers,pin_ids,bridges=copper_parts(parts,holes)
        graph,pins,objects=contacts(layers,pin_ids,bridges)
        lookup=defaultdict(set)
        for key,ns in objects.items():
            lookup[key.split(".")[0]].update(ns)
        id_map={node:parts["pads"][int(key[1:])]["uid"]for key in pin_ids for node in objects[key]}
        base=partitions(graph,id_map,set())
        results={}
        for k in ("vias","tracks","filled"):
            for item in parts[k]:
                remove=lookup[item["key"]]
                groups=partitions(graph,id_map,remove) if remove else base
                results[item["uid"]]=freeze(groups) if groups!=base else "="
        totals[str(n)]={"name":snapshot["netnames"][str(n)],"pads":len(parts["pads"]),"groups":len(base),
                        "nominal":freeze(base),"cuts":results}
    return totals


def inspect(origin,updated):
    a,b=map(net_sweep,(origin,updated))
    require(a.keys()==b.keys() and len(a)==170,"incomplete network list")
    count=0
    missing=[]
    delta=[]
    for key,group in a.items():
        left=group["cuts"]
        right=b[key]["cuts"]
        require(left.keys()==right.keys(),"lost object")
        count+=len(left)
        if any(group[k]!=b[key][k] for k in ["name","pads","groups","nominal"]):
            missing.append(key)
        for item in sorted(left):
            if left[item]!=right[item]:
                delta.append({"net":key,"name":group["name"],"item":item,"before":left[item],"after":right[item]})
    return dict(boards=[origin["sha256"],updated["sha256"]],nets=len(a),trials=count,
                baseline=missing,changes=delta,proofs=[freeze(a),freeze(b)],
                network_tests={k:[v["name"],v["pads"],v["groups"],len(v["cuts"]),sum(x!="="for x in v["cuts"].values())]for k,v in a.items()})


if __name__=="__main__":
    old,new,output=map(Path,sys.argv[1:4])
    boards=[]
    for folder in (old,new):
        obj=json.loads((folder/"snapshot.json").read_bytes())
        require(obj["sha256"]==hashlib.sha256((folder/"Check.kicad_pcb").read_bytes()).hexdigest(), "capture mismatch")
        boards.append(obj)
    data=inspect(*boards)
    print(data["nets"],data["trials"],data["baseline"],len(data["changes"]),str(data["changes"])[:360],data["proofs"])
    with output.open("x",encoding="utf8")as fd:
        json.dump(data,fd,sort_keys=True)
