"""Independent KiCad 9 SWIG extraction. Run inside a private project directory."""
import json,sys
from pathlib import Path
import pcbnew as k
from collections import Counter

def mm(point):
    return [round(v,6) for v in k.ToMM(point)]

def read(name,refill=False):
    path=name+'.kicad_pcb'
    board=k.LoadBoard(path)
    if refill:
        board.BuildConnectivity()
        k.ZONE_FILLER(board).Fill(board.Zones())
        if not k.SaveBoard(path,board): raise ValueError('SaveBoard failed')
        board=k.LoadBoard(path)
    layers=[board.GetLayerName(l) for l in board.GetEnabledLayers().CuStack()]
    edges=[d for d in board.GetDrawings() if d.GetLayer()==k.Edge_Cuts]
    if len(edges)!=1 or edges[0].GetShape()!=k.SHAPE_T_RECT: raise ValueError('unexpected outline')
    bounds=[mm(edges[0].GetStart()),mm(edges[0].GetEnd())]
    footprints={}
    pads=[]
    for fp in board.GetFootprints():
        ref=fp.GetReference()
        if ref in footprints: raise ValueError('duplicate '+ref)
        footprints[ref]=dict(value=fp.GetValue(),footprint=fp.GetFPIDAsString(),at=mm(fp.GetPosition()),
                             angle=fp.GetOrientationDegrees(),layer=fp.GetLayerName())
        for pad in fp.Pads():
            dims=mm(pad.GetSize())
            hole=mm(pad.GetDrillSize())
            if round(pad.GetOrientationDegrees())%180:
                dims=dims[::-1];hole=hole[::-1]
            pads.append(dict(ref=ref,n=pad.GetNumber(),net=pad.GetNetname(),name=pad.GetPinFunction(),
                             at=mm(pad.GetPosition()),dims=dims,drill=hole,npth=pad.GetAttribute()==k.PAD_ATTRIB_NPTH,
                             layer=fp.GetLayerName(),cu=bool(pad.GetLayerSet().CuStack().size())))
    tracks=[]
    vias=[]
    for t in board.GetTracks():
        if isinstance(t,k.PCB_VIA):
            vias.append(dict(net=t.GetNetname(),at=mm(t.GetPosition()),d=k.ToMM(t.GetWidth(k.F_Cu)),
                             drill=k.ToMM(t.GetDrillValue()),layers=[board.GetLayerName(l) for l in t.GetLayerSet().CuStack()]))
        elif t.GetClass()=='PCB_TRACK':
            tracks.append(dict(net=t.GetNetname(),a=mm(t.GetStart()),b=mm(t.GetEnd()),w=k.ToMM(t.GetWidth()),
                               layer=t.GetLayerName(),length=round(k.ToMM(t.GetLength()),7)))
        else: raise ValueError(t.GetClass())
    zones=[]
    for z in board.Zones():
        l=z.GetLayer()
        g=z.GetFilledPolysList(l)
        rings=[]
        for idx in range(g.OutlineCount()):
            if g.HoleCount(idx): raise ValueError('requires fractured polygons')
            obj=g.COutline(idx)
            rings.append([mm(obj.CPoint(n)) for n in range(obj.PointCount())])
        zones.append(dict(layer=board.GetLayerName(l),net=z.GetNetname(),area=round(z.CalculateFilledArea()*1e-12,5),rings=rings))
    result=dict(version=k.GetBuildVersion(),bounds=bounds,layers=layers,
                thickness=k.ToMM(board.GetDesignSettings().GetBoardThickness()),components=footprints,pads=pads,
                vias=vias,tracks=tracks,zones=zones)
    return result

if __name__=='__main__':
    result=read('USB5806_Lab','--fill' in sys.argv[1:])
    print({n:len(result[n]) for n in ['components','pads','tracks','vias','zones']})
    Path('measured.json').write_text(json.dumps(result,separators=(',',':'))+'\n')
