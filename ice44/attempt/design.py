"""S44 blind exercise. Independent logical boundaries only. No vendor pin data."""
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PROMPT = ROOT / "PROMPT.md"
DIGEST = "803e489e8bb9504784c350223f54f94b9d55d2180248cbd4d81661d8f8fa6e4a"
assert hashlib.sha256(PROMPT.read_bytes()).hexdigest() == DIGEST
WIDTH, HEIGHT, THICKNESS = 265, 370, 5.62
BANKS = "NESW"
INNER = (3, 5, 7, 9, 14, 16, 18, 20, 25, 27, 29, 31, 36, 38, 40, 42)
POWER = (11, 12, 22, 23, 33, 34)
WIRE, BARREL, LAND, ANTI, TERM = .10, .40, .70, 1., .42
EDGE = .5

def f(value):
    return round(value, 9)

def pos(face, radial, lateral):
    """Top view. Clockwise tangential coordinate. No rotation of polarity."""
    dx, dy = {"N":(lateral,-radial), "E":(radial,lateral),
              "S":(-lateral,radial), "W":(-radial,-lateral)}[face]
    return [f(WIDTH/2 + dx), f(HEIGHT/2 + dy)]

def box(face, r0, r1, t0, t1):
    x1, y1 = pos(face, r0, t0)
    x2, y2 = pos(face, r1, t1)
    return [min(x1,x2), min(y1,y2), max(x1,x2), max(y1,y2)]

def layer_def(number):
    if number in INNER or number in (1,44):
        kind = "signal"
        refs = [n for n in [number-1,number+1] if 1 <= n <= 44]
        suffix = ("BOUNDARY" if number == 1 else "RESERVED") if number not in INNER else f"HS{INNER.index(number)+1:02d}"
    elif number in POWER:
        kind, refs, suffix = "power", [], "PWR_RESERVED"
    else:
        kind, refs, suffix = "gnd", [], "GND"
    return dict(id=number, name=f"L{number:02d}_{suffix}", kind=kind,
                net="GND" if kind=="gnd" else None, refs=refs,
                z=f(THICKNESS*(number-1)/43))
layers = [layer_def(i) for i in range(1,45)]
placements, keepouts, holes, pathways = [], [], [], []

def place(ref,role,rect,note,side="top"):
    placements.append(dict(ref=ref,role=role,side=side,rect=rect,
                           note=note,status="concept_only"))

def area(id_,kind,rect,note):
    keepouts.append(dict(id=id_,kind=kind,rect=rect,note=note))

def hole(id_,x,y,diameter,head_half_span):
    holes.append(dict(id=id_,x=x,y=y,kind="NPTH",diameter=diameter,clearance=1.,
                      status="mechanical_proxy"))
    a = head_half_span
    area(id_+"_HEAD","hardware", [x-a, y-a, x+a, y+a],
         "双面保留紧固件投影，禁止信号铜与器件。孔边退铜 1.0。")

def flow(src,dst,role):
    pathways.append(dict(src=src,dst=dst,role=role,status="block_diagram_only"))

place("U_ASIC","switch_core",[86.1,138.6,178.9,231.4],
      "仅为交换核心占位，芯片封装与内部逃线未知。四面独立的信号边界属于同一交换芯片。")
for face in BANKS:
    place("ASIC_"+face,"asic_port_boundary",box(face,46.8,73,-46.4,46.4),
          "逻辑交界面。此区仅实现练习焊盘、引线、信号及地过孔。")
    area("LANES_"+face,"high_speed",box(face,46.8,113,-46.4,46.4),
         "保留本向高速通道与回流，允许相应 ASIC 边界和 J 接口，不放无关器件或开孔。")
    for sub in range(4):
        group = BANKS.index(face)*4 + sub
        connector = f"J{group+1:02d}"
        begin = -46.4 + 23.2*sub
        rect = box(face,85.8,113,begin+.25,begin+23.2-.25)
        place(connector,"cable_interface",rect,
              f"端口 {4*group+1}–{4*group+4}，外置卡 {'A' if group<8 else 'B'}。投影内有练习接口，实际接插件、键位与插装方向待定。")
        area("MATE_"+connector,"cable_mating",rect,
             "顶面沿 +Z 插拔的预留投影，允许本接口。上方高度、线缆弯曲与维修通道未验证。")
area("COLD_PLATE","cold_plate",[57.5,110,207.5,260],
     "顶面冷板及压紧机构投影。允许 ASIC 及其逻辑边界、专用紧固孔和经过的内层通道。高度及背板未知。")
for xx in (71.5,193.5):
    for yy in (124,246):
        hole(f"CP{len(holes)+1}",xx,yy,4.5,6)
for seq,(xx,yy) in enumerate(((x,y) for x in (7.5,257.5) for y in (7.5,95,275,362.5)),1):
    hole(f"MH{seq}",xx,yy,3.4,5)
for ref,role,rect,note in [
    ("J_OOB","oob_link",[15,2,43,24],"独立带外管理接入，协议及连接器待定。"),
    ("J_CARRIER","carrier_link",[65,5,200,27],"到上级载板。功能、信号方向与连接形式待定。"),
    ("J_ETH","ethernet_management",[222,2,250,24],"以太网管理链路，介质、速率与隔离待定。"),
    ("U_OOB","oob_interface",[14,35,54,57],"带外接口适配及保护占位。"),
    ("U_CTRL","controller",[78,37,120,61],"管理汇聚与控制域。"),
    ("U_SUP","supervisor",[149,37,189,61],"板级监控与上电时序域。"),
    ("U_ETH","ethernet_interface",[211,35,251,57],"管理以太网接口及保护占位。"),
    ("U_CLK","clock",[31,104,54,125],"时钟源与分配占位。"),
    ("U_RST","reset",[211,104,234,125],"复位及电平适配占位。"),
    ("U_SENSE","power_monitor",[21,251,47,274],"电压、电流及温度监测占位。"),
    ("U_AUX","aux_supply",[218,251,244,274],"管理与辅助供电占位。"),
    ("J_BUS","rear_busbar",[100,342,165,369],"后部母排供电与回流的共用机械预留。接触面、极性和孔位未知。"),
    ("U_ENTRY","input_protection",[93,310,172,337],"输入保护和配电占位，器件与拓扑待定。"),
    ("U_LEFT","conversion_left",[23,297,78,337],"左侧转换分区，不预设电压、电流、功率。"),
    ("U_RIGHT","conversion_right",[187,297,242,337],"右侧转换分区，不预设电压、电流、功率。"),
]:
    place(ref,role,rect,note)
for ref,role,rect,note in [
    ("U_POL_L","local_regulation",[90.5,144,117.5,226],"近负载转换备选区，待核对背板和热限制。"),
    ("U_POL_R","local_regulation",[147.5,144,174.5,226],"近负载转换备选区，待核对背板和热限制。"),
    ("C_LOCAL","decoupling",[120.5,151,144.5,219],"背面去耦占位，待核对真实焊球、过孔和阻抗掩模。"),
]:
    place(ref,role,rect,note,"bottom")
for label,chain in [
    ("带外管理",("J_OOB","U_OOB","U_CTRL","U_ASIC")),
    ("以太网管理",("J_ETH","U_ETH","U_CTRL")),
    ("上级载板互连",("J_CARRIER","U_CTRL")),
    ("时钟",("U_CLK","U_ASIC")),
    ("复位",("U_SUP","U_RST","U_ASIC")),
    ("监测",("U_SENSE","U_SUP","U_CTRL")),
    ("输入与配电",("J_BUS","U_ENTRY")),
    ("左供电分区",("U_ENTRY","U_LEFT","U_POL_L","U_ASIC")),
    ("右供电分区",("U_ENTRY","U_RIGHT","U_POL_R","U_ASIC")),
    ("辅助供电",("U_ENTRY","U_AUX","U_CTRL")),
    ("本地去耦",("C_LOCAL","U_ASIC")),
]:
    for src,dst in zip(chain,chain[1:]):
        flow(src,dst,label)

def via(name,net,xy,kind,layer):
    return dict(id=name,net=net,x=xy[0],y=xy[1],start=1,end=44,
                diameter=LAND,drill=BARREL,antipad=ANTI,kind=kind,used=[1,layer])

def pad(name,net,xy,role):
    return dict(id=name,net=net,x=xy[0],y=xy[1],layer=1,
                diameter=TERM,shape="circle",role=role)

pairs, returns, rows = [], [], []
for port in range(1,65):
    face = BANKS[(port-1)//16]
    center = ((port-1)%16 - 7.5)*5.8
    jack = f"J{1+(port-1)//4:02d}"
    card = "A" if port<=32 else "B"
    for row,layer in enumerate(INNER):
        lane, direction = row//2, ("TX","RX")[row%2]
        logical = f"P{port:02d}_L{lane}_{direction}"
        refs = layers[layer-1]["refs"]
        used_z = layers[layer-1]["z"]
        unused_z = f(THICKNESS-used_z)
        r0, r1 = 48+row*1.6, 87+row*1.6
        pair = dict(id=logical,port=port,lane=lane,dir=direction,bank=face,card=card,
                    group_800=1+lane//4,connector=jack,layer=layer,refs=refs,
                    row=row,asic_boundary="ASIC_"+face)
        for pol,sign in (("P",-1),("N",1)):
            net = f"{logical}_{pol}"
            def point(rad,offset=1.):
                return pos(face,rad,center+sign*offset)
            a, b = point(r0), point(r1)
            ia, ib = point(r0-.8), point(r1+.8)
            c, d = point(r0+.875,.125), point(r1-.875,.125)
            vias = [via(f"{net}_{tag}",net,q,"signal",layer) for tag,q in (("A",a),("B",b))]
            for v,rad in zip(vias,[r0,r1]):
                v.update(return_id="G_"+v["id"],active_depth=used_z,unused_tail=unused_z,
                         backdrill="UNRESOLVED")
                g = via(v["return_id"],"GND",point(rad,2.2),"return",44)
                g.update(signal_via=v["id"])
                returns.append(g)
            pads = [pad(net+"_ASIC",net,ia,"ASIC"),pad(net+"_CABLE",net,ib,"CABLE")]
            segments = [dict(layer=1,points=[ia,a]),dict(layer=layer,points=[a,c,d,b]),
                        dict(layer=1,points=[b,ib])]
            length = sum(math.dist(p,q) for part in segments
                         for p,q in zip(part["points"],part["points"][1:]))
            pair[pol] = dict(net=net,width=WIRE,segments=segments,vias=vias,pads=pads,
                             length_xy=f(length),length_3d=f(length+2*used_z))
            rows.append([net,port,1+lane//4,lane,direction,pol,card,jack,face,row,layer,
                         *refs,1,1,44,*ia,*a,*c,*d,*b,*ib,vias[0]["id"],vias[1]["id"],
                         vias[0]["return_id"],vias[1]["return_id"],f(length),used_z,
                         unused_z,f(length+2*used_z),"UNRESOLVED"])
        pairs.append(pair)

data = dict(
    meta=dict(exam="S44",revision="blind-r1",source="PROMPT.md",sha256=DIGEST,
              python=sys.version,units="mm",view="top",origin="upper_left",x="right",y="down",
              front="y=0",rear="y=370",scope="one_mainboard",route_order="ASIC_to_CABLE",
              tx_origin="ASIC",rx_origin="CABLE",release="EXERCISE_ONLY_DO_NOT_FABRICATE_OR_POWER"),
    assumptions=[
        "整个矩形作主板轮廓，前端在上，母排在后。坐标取顶视图，背面位置也投影到顶视图。",
        "N/E 归外置卡 A，S/W 归 B。四端口合并一组主板电接口，1..64 端口顺时针递增。",
        "每端口两组逻辑 800G，组 1 占 lane 0..3，组 2 占 lane 4..7。方向相对 ASIC，所有几何均由 ASIC 写向主板的线缆接口。",
        "所有占位、焊盘和孔均为练习尺寸。逻辑端点不代表封装球位或已知接插件针脚。未布外部卡、线缆、ASIC 内部和其余低速或供电网络。",
        "层高按目标厚度等分，仅用于换层距离估算。地铜连续，机械孔退让，信号通孔各层保留环，地孔实连地层。无额定电气、工艺或背钻参数。",
    ],
    open_items=dict(
        interface=["真实封装和球图、线缆端子定义、引脚交换与极性规则","两卡拓扑、协议编码、连接器模型、外部板卡及线缆预算","管理、时钟、复位及载板针表与电平标准"],
        mechanical=["机械外形和公差、孔型位置、机箱导轨及限高","冷板接触区、预紧力、背板、冷却管路和可维修性","线缆弯曲半径与接插件插装净空、母排绝缘和承载"],
        power=["输入范围及回流、母排接触、各轨功率与瞬态","供电路径、保护、时序、压降、阻抗及热验证","监测与散热控制、异常处理"],
        fabrication=["真实叠层、各铜厚与介质、孔和对位公差、成品纵横比能力","控阻线距、反焊盘、背钻入刀面与停层、残桩上限、钻径及误差","板翘、可装配性、测试点、阻焊与生产 DFM"],
        signal_integrity=["损耗、阻抗、反射、回流、串扰、玻纤及过孔建模","链路时延和偏斜限值、均衡、眼图、协议及误码目标","联合仿真与实测，包含封装、接插件、线缆和对端"]),
    board=dict(width=WIDTH,height=HEIGHT,thickness=THICKNESS,
               outline=[[0,0],[WIDTH,0],[WIDTH,HEIGHT],[0,HEIGHT],[0,0]],
               ground_inset=EDGE),
    rules=dict(status="exercise_geometric_assumptions",clearance=.15,edge=.5,ground_web=.2,
               via_annulus=.15,nominal_return_radius=1.2,main_pair_pitch=.25,
               ground_fill="GND layers use board inset minus NPTH clearances and signal antipads. Solid GND via connection.",
               power_fill="No assigned nets. Reserve blank.",backdrill="UNRESOLVED"),
    layers=layers,placements=placements,keepouts=keepouts,holes=holes,
    auxiliary_paths=pathways,pairs=pairs,returns=returns)
with (ROOT/"answer.json").open("w",encoding="utf-8",newline="") as fp:
    json.dump(data,fp,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    fp.write("\n")
with (ROOT/"routes.csv").open("w",encoding="utf-8",newline="") as fp:
    out=csv.writer(fp,lineterminator="\n")
    out.writerow("net port group_800 lane direction polarity card connector bank row layer ref_1 ref_2 terminal_layer via_start via_end pad_A_x pad_A_y via_A_x via_A_y bend_A_x bend_A_y bend_B_x bend_B_y via_B_x via_B_y pad_B_x pad_B_y via_A via_B return_A return_B length_xy active_z_each unused_tail_each length_3d backdrill".split())
    out.writerows(rows)
print(f"answer.json: {len(pairs)} pairs, {len(returns)} ground vias, {len(placements)} concept regions")
print(f"routes.csv: {len(rows)} conductors")
