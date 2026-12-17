"""Compose the paginated Chinese handbook and the portable set of linked notes."""
import csv,html,json,math,re,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent.parent
def read(name):return json.loads((ROOT/name).read_bytes())
def load(name):return read('output/'+name+'.json')
def esc(x):return html.escape(str(x))
sources=read('data/sources.json')
book=read('data/catalog.json')
web=read('data/web.json')
clips=read('data/videos.json')
cards=read('data/cards.json')
audit=load('audit')
dc,field,spice,mech,screen=map(load,('plane-dc','field','spice','mechanical','screen'))
pages=[]
def add(unit,title,lead,body='',refs='',cls=''):
    n=len(pages)+1
    linkbar=''
    for k in refs.split():
        key,_,loc=k.partition(':')
        if key in sources:
            ref=sources[key]
            if not 1<=int(loc)<=ref['pages']:raise ValueError(k)
            url=ref.get('manufacturer_url',ref['url'])+'#page='+loc
            label=book[key].split(' · ')[-1] if key not in ('wurev','typea','wu','wire2025','route2015','evb','evba') else book[key].split(' · ')[0]
            label+=' p.'+loc
        elif key in web:
            label,url=web[key]
        else: raise ValueError(k)
        linkbar+=f'<a href="{esc(url)}">{esc(label)}</a>'
    if linkbar:linkbar='<div class="source">查阅　'+linkbar+'</div>'
    start='' if cls=='cover' else f'<div class="chapter">{unit}</div><h2>{title}</h2><p class="lead">{lead}</p>'
    pages.append(f'''<article class="{cls}" id="p{n}">
    <header><div><i class="square"></i>PCB AGENT　/　设计研习</div><span>USB5806　•　REV A</span></header>
    <main>{start}{body}{linkbar}</main>
    <footer><span>USB5806/KD　 ·　参考设计练习　 /　未放行生产</span><b>{n:02d}　/　@COUNT@</b></footer></article>''')
def table(headers,rows,cls=''):
    return f'<table class="{cls}"><thead><tr>'+''.join('<th>'+h+'</th>'for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(v)+'</td>' for v in r)+'</tr>' for r in rows)+'</tbody></table>'
def block(title,content,kind='note'):return f'<div class="{kind}"><b>{title}</b>{content}</div>'
def stat(*items):return '<div class="stat">'+''.join(f'<div><strong>{n}</strong>{label}</div>'for n,label in items)+'</div>'
def seq(*items):return '<div class="seq">'+'<i>→</i>'.join(f'<div>{a}<small>{b}</small></div>' for a,b in items)+'</div>'
def pic(path,caption,cls=''):
    if not path.startswith('output/'):path='viewer/'+path+'.png'
    if not (ROOT/path).is_file():raise FileNotFoundError(path)
    return f'<figure><img class="{cls}" src="{path}" alt="{esc(caption)}"><figcaption>{caption}</figcaption></figure>'
def row(a,b):return f'<div class="row"><div>{a}</div><div>{b}</div></div>'
def chart(title,series,xlim,ylim,yticks,xticks,caption,axis='ms'):
    h=240;w=672;low,high=ylim
    def X(x):return 51+(x-xlim[0])/(xlim[1]-xlim[0])*602
    def Y(y):return 197-(y-low)/(high-low)*151
    svg=[f'<svg viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="#eef3ee"/><text x="15" y="23" font-weight="600" fill="#15342f">{title}</text>']
    for y in yticks:
        svg.append(f'<path d="M51 {Y(y)}H653" stroke="#c0d2c9"/><text x="40" text-anchor="end" y="{Y(y)+4}" fill="#45645a">{y}</text>')
    for x in xticks:svg.append(f'<text x="{X(x)}" y="218" text-anchor="middle" fill="#45645a">{x}</text>')
    svg.append(f'<text x="651" y="233" text-anchor="end" fill="#45645a">{axis}</text>')
    for j,(data,label,color) in enumerate(series):
        path=' '.join(f'{X(x):.3f},{Y(y):.3f}' for x,y in data if xlim[0]<=x<=xlim[1])
        svg.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2.6" stroke-linecap="round"/><text x="{650-j*140}" y="23" fill="{color}" text-anchor="end">{label}</text>')
    return '<figure class="chart">'+''.join(svg)+f'</svg><figcaption>{caption}</figcaption></figure>'
def links(items):return '<div class="toc">'+''.join(f'<a href="#p{n}">{n:02d}　{title}</a>'for n,title in items)+'</div>'
def index(rows):return ''.join(f'<div class="idx"><b>{i}</b><span>{s}</span><a href="#p{n}">第 {n} 页 ↗</a></div>'for i,s,n in rows)
add('','','','''
<div class="chapter">器件研读　 /　可编辑 EDA 工程　 /　审图练习</div>
<h1>USB5806 <em>六口集线器</em></h1>
<div class="covertext">从百脚器件表到六层板的设计与验证</div>
'''+pic('output/assembly.jpg','图 01　KiCad 9.0.9 渲染的试绘工程。连接器和器件采用自建几何模型。')+
stat(('1 + 6','上行 Type-B 与下行 Type-A'),('21 对','按铜线逐对追踪'),('2S4P','信号层与平面层'),('128 × 130','板框尺寸，单位 mm'))+
'''<h3>先看结论</h3><p>原理图、PCB 与网表一致。回读到 99 个有效网络，未布线项为零。局部间距、连接器装配、供电与高速合规仍需实物验证。本册用来说明每项结论的依据和边界。</p>'''+links([(2,'设计目标'),(5,'上电'),(9,'差分'),(13,'装配'),(17,'验收'),(19,'出处')]),cls='cover')

add('01　/　设计目标','从需求建立一张能核查的板','目标是用传统 USB 插座研究一上六下的自供电集线器。接口等级以 5 Gb/s 为目标，六个下行口共用上行链路。额定速率不能照抄成整板吞吐量。',row(
pic('board','图 02　高亮示例为 J4 的接收通道。图形来自保存后的走线和焊盘数据。'),
'''<h3>这一版取舍</h3><p>使用 USB5806/KD。上行固定为 J1，下行从 P1 至 P6 对应 J2 至 J7。采用外部已稳压且有顺序控制的三路台架电源。</p>
<p>J8 只送端口电源。J9 送 1.2 V 与 3.3 V。主机 VBUS 用于检测。六个下行口各有一颗开关，默认不充电。</p>
<p>未加入 USB PD、Type-C 方向切换、外部 SPI ROM、定制 OTP 或板载降压。机壳和线缆长度待定。</p>
<p class="muted">本例读过原厂评估板和引脚资料，不作为只给要求的盲测成绩。</p>''')+
index([('01','先区分器件、文档修订和硅步进，再定复用脚。',3),('02','测试复位释放、电压检测、端口限流与总供电。',5),('03','把上行和下行针序逐一落到实测铜线。',9),('04','用装配模型和线束清单核对孔槽、线号和插座。',13),('05','按异常现象分流，再查原理图、手册与测量表。',15)])+
block('能力边界','这是一次限定型号、固定拓扑的工程练习。既没有对通用模型做权重训练，也没有通过独立工程师签核。'), 'ds:57 hub:9 options:152')

add('02　/　版本与证据','同一个名字，三套版本标记','型号末尾的 C、文档修订字母和芯片顶标步进需要分开记录。先确定拿到的实物是哪一版，再使用对应的工作条件和勘误。',table(['核查对象','本次查到的事实','设计动作'],[
['USB5806','厂商标记为不推荐用于新设计。','保留为指定训练对象。'],
['USB5806C','产品页仍标在产。','新产品重新做选型评审。'],
['DS00002236C','旧版第 57 页列出 USB5806/KD。','记录无 C 的订货名。'],
['DS00002236E','第 57 页说明订货码加入 C，另删去旧 GPIO 别名。','查修订说明与第 60 页，不能只看封面。'],
['DS00003173D','C 型第 9 页的符号和复位状态与 E 版 100 行一致。','可交叉核对针脚，不能推定行为与勘误都相同。']])+
'''<h3>三件容易照抄错的事</h3>
<ol><li><b>功能别名。</b>旧表中的 GPIO10、GPIO72、GPIO16 分别附在 21、22、24 脚，后来移除。本例使用 FLEX_CMD 和 VBUS_DET，保留 FLEX_STATE 输出未接。</li>
<li><b>待机功耗。</b>按 DS80000720B，A0 的复位、无 VBUS、挂起典型值为 82、80.8、82 mW。E 版表值是 16、23、23 mW。应依步进替换对应项，C0 已修正该问题。</li>
<li><b>故障适用范围。</b>DS80001003A 的第二口翻转故障限定 USB5826C 和 USB5926C。六口 A/B 练习板没有这个 Type-C 翻转条件。</li></ol>'''+
block('评估板也有版本','早期下行开关为 MIC2039，A1 改成 MIC2009 并把配套电阻换为 124 Ω。本例选了 TPS2553，必须另查限流表。共版指南里的第七外口也不能移植。','risk'),
'status statusc hub:57 ds:57 dsc:9 err:2 errc:1 evb:3 evba:1 guide:16')
add('03　/　电路入口','从 100 个引脚中找出高风险项','按脚号建立台账，再按功能重新分组。每行同时保留主功能、复位状态和实际网络。数据线还应追溯到连接器、隔直电容和保护器件。',
row(pic('pin83','图 03　黄圈是 83 脚。两侧有多只 NC，跳读整段容易漏接核心供电。'),
'''<h3>不要整段标成未连接</h3><p>79 至 82、84、85 均为 NC。83 脚应连 VDD12。所有 VDD12 共 11 脚，VDD33 共 8 脚，每脚单配 100 nF。EP 单独编号 101 并接地。</p><p>1 脚用独立的 12.0 kΩ、1% 电阻设定偏置。RBIAS 的回地路径应短而低阻。23 脚 TESTEN 直接接地。</p>''')+
table(['引脚','练习电路','核对理由'],[
['20','CFG_STRAP，200 kΩ 下拉','CONFIG1，速度指示与 I²C 主机桥。'],
['67','CFG_BC_EN，200 kΩ 下拉','不启用电池充电。'],
['68','CFG_NON_REM，200 kΩ 下拉','六个外部接口均可拔插。'],
['21 / 22','FLEX_CMD 经 10 kΩ 下拉，状态输出未接','保持常规上行主机角色。'],
['76 / 73 / 66 / 65','C_ATTACH0 至 3，各用 10 kΩ 上拉至 3.3 V','传统插座需要相应的 SS PHY 保持开启。'],
['74 / 75','SMBDATA 和 SMBCLK 未接外设','本例没有配置主控或用桥接总线。']],'compact')+
block('反例','把三只 200 kΩ 同时改为 10 kΩ，信号仍被拉低，但配置编码会变。必须核对阻值和方向。引脚用途要按实际启动方式读取，尤其是没有 SPI 存储器时。','risk')+
'''<p class="muted">对应文件　data/pins.csv　·　data/portmap.csv　·　output/pin-review.csv</p>''',
'hub:9 hub:14 hub:16 hub:19 hub:21 checkc:2')

add('04　/　供电与复位','先能供电，再判断能否启动','外部供电负责控制先后顺序。两只电源监控器负责在门限不满足时保持复位。把两项职责分开，才能排查电压正常却不启动的故障。',
seq(('VDD12','先于或同时'),('VDD33','两轨均稳定'),('25 MHz','时钟已稳定'),('RESET_N ↑','释放低复位'),('绑带采样','继续保持 1 ms'))+
table(['核查点','手册条件与本例决策'],[
['上电顺序','1.2 V 不晚于 3.3 V。RESET_N 和 VBUS_DET 不得先于 3.3 V。未供电时避免外部信号强驱。'],
['上升时间','两轨按 10% 到 90% 不超过 400 µs 复查。3.3 V 有受控复位条件下的扩展例外，本例不使用。'],
['外部复位','主动低脉宽至少 5 µs。U8、U9 的 MR_N 接高，CT 悬空。开漏输出并接，由 12 kΩ 上拉。CT 悬空延迟范围 12 至 28 ms。'],
['外部时钟','Y1 的 3 脚到 U1.3，U1.4 悬空。选择 25 MHz 有源晶振，取较严的 ±50 ppm。占空比 40% 至 60%，抖动小于 100 ps RMS。']
],'compact')+
'''<h3>看一个反直觉的边界条件</h3>
<p>TPS3808G12 的标称门限为 1.12 V。把阈值偏差与迟滞的高端组合，估算释放门限为 1.12 × 1.015 × 1.025，即 1.16522 V。叠加核心面与地面各自最坏压降后，得到下表。</p>'''+
table(['J9 处容差','保守芯片端','释放门限估值','余量'],[
['1.20 V ±1%','1.18352 V','1.16522 V','<strong>+18.3 mV</strong>'],
['1.20 V ±3%','1.15952 V','1.16522 V','<b style="color:#a2471f">−5.7 mV</b>'],
['3.30 V ±1%','3.26292 V','3.19395 V','<strong>+69.0 mV</strong>']],'compact')+
block('设计判定','即使还在芯片的供电范围内，也可能达不到监控器的释放条件。本例按板端 ±1% 评估，须对上电、掉电、欠压和温漂实测。'),
'hub:45 hub:48 hub:49 hub:51 hub:52 reset:3 reset:6 reset:7 xo:1')

raw=list(csv.DictReader((ROOT/'output/transient.csv').open()))
curves=[([(float(t['t_ms']),float(t[k])) for t in raw],label,c) for k,label,c in [
('host_vbus','主机 VBUS','#b85821'),('host_sense','U10 输入','#006755')]]
add('05　/　上行电压检测','5 V 只能送到合适的输入','J1.1 不给板上的 5 V 总线供电。若将上臂 50 kΩ、下臂 100 kΩ 的示例直接用于 5.5 V 输入，分压节点升至 3.667 V，高于普通输入 3.6 V 工作上限。',
seq(('J1.1','HOST_VBUS'),('R11 / R12','12 kΩ / 22 kΩ'),('U10','施密特缓冲器'),('U1.24','VBUS_DET，R13 并接下拉'))+
'''<p>R13 为 10 kΩ，从 U10 输出接地。U10 为 SN74LVC1G17DBVR，输入可容许 5.5 V，输出由 3.3 V 供电。考虑上下臂 1% 偏差及 ±5 µA 输入漏电，16 种组合下缓冲器输入约 2.852 至 3.623 V。</p>'''+
chart('断开主机后的电压 / V',curves,(0,10),(0,5.5),[0,1,2,3,4,5],[0,2,4,6,8,10],
'图 04　ngspice 被动网络实验。2 ms 时断开主机，绿色为 U10 输入，未模拟缓冲器的逻辑输出。')+
'''<h3>如何用手算复核波形</h3><p>主机断开后，C20 约 100 nF，经 34 kΩ 放电，时间常数约 3.4 ms。以 3 V 供电表格中的 0.89 V 作观察点，理论越阈约 4.39 ms，仿真为断开后 4.388 ms。</p>'''+
block('保留的风险','阈值表给出的是离散供电点。实际板使用 3.3 V，不能把 0.89 V 作为保证值。需核查缓冲器电源未建立时的输出、反灌电流、主机放电和重复插拔。','risk')+
'''<p class="muted">实验输入　output/supply.cir　　原始采样节选　output/transient.csv　　结果　output/spice.json</p>''',
'hub:11 hub:45 checkc:9 trigger:3 trigger:5 trigger:6')

add('06　/　下行端口','一根控制线如何兼顾开关与故障','关口时 Hub 主动拉低。开口后切为输入，同时启用内部上拉。TPS2553 的高有效使能与低有效开漏故障可以共用这个节点。不要再加固定上拉。',
row(pic('p3','图 05　P3 的两根发送线先通过隔直电容，再到保护器件与 J4。'),
'''<h3>从 P3 追到电源脚</h3>
<p>U1.58 仅去 U4 的 3、4 脚。U4.1 取 PORT5V，U4.6 到 J4.1。5 脚通过 20 kΩ 到地。按表格条件，限流约 1.20 至 1.375 A。</p>
<p>这是保护设定。正常用电还取决于设备配置和 USB 供电规则。没有启用 BC 时，按 HS 每口 0.5 A、SS 每口 0.9 A 做负载预算。</p>''')+
'''<h3>上电与故障时序要分开看</h3>'''+
table(['时序源','观察窗口','排查要点'],[
['开关 FAULT_N','3 至 11 ms','开关端的过流消抖。'],
['启动屏蔽 30E1h','默认 10 ms','开启初段暂不判断过流。'],
['单低脉冲 30EAh','默认 5 ms','核查连续低电平的持续时间。'],
['两次低脉冲 30EBh','默认 20 ms','两组短低脉冲也可能被判为故障。']],'compact')+
block('模型观察','150 µF 在 1 ms 内升到 5.1 V，平均电容电流约 0.765 A。加上 5.67 Ω 人工负载时，简化模型触及 1.20 A 上限约 0.70 ms。不能以这个时长直接预测开关故障或 Hub 动作。')+
'''<p class="muted">额定 150 µF ±20% 的候选件可达 180 µF。练习按有效 120 至 150 µF 筛选，须核实端口总电容和冲击电流。</p>''',
'hub:32 hub:33 hub:34 checkc:11 switch:4 switch:7 can')

ports=[[f"P{r['port']} / J{r['port']+1}",f"{r['feed_mV']:.2f}",f"{r['trace_mV']:.2f}",f"{r['ground_mV']:.2f}",f"{r['at_pad_V']:.4f}"] for r in dc['ports']]
add('07　/　静态负载与热','沿供电路径分配压降预算','假设 J8 焊盘处为 5.10 V ±1%，端口各 0.9 A。取 5.049 V 的低端输入，减去开关、正向供电和回流压降。结果只到插座焊盘。',
stat(('5.4 A','端口总负载'),('27 W','按 5 V 计的总功率'),('121.5 mV','每只开关压降上界估计'),('4.907 V','本例最低焊盘电压'))+
table(['接口','5 V 面 / mV','表层估值 / mV','回流 / mV','端口焊盘 / V'],ports,'compact')+
'''<p class="caption">表内未重复列出开关压降。按 DBV 封装的 135 mΩ 估计，六只开关共损耗约 0.656 W。每个端口还需考虑接点、线缆、焊点、过孔和瞬态。</p>
<h3>如何验证这组数</h3><p>以实际填铜多边形近似二维导电片。只取一层回流面，铜厚 35 µm，电阻率取 2.1 × 10⁻⁸ Ω·m。三档网格为 0.50、0.25 和 0.20 mm。最后两档在所列负载点的最大变化约 0.09 mV。</p>
<p>在理想等电位进线下，三个 5 V 输入针约分到 1.91、1.61 和 1.88 A。端子阻值和压接差异仍会改变均流。稳定后的余量也不能覆盖热插拔瞬间。</p>'''+
block('热设计','六路 SS 典型约 1.333 W，六路 SS 与 HS 并行典型约 1.545 W。芯片最大功耗列 2.15 W。数据表 19 ℃/W 的参考条件为 2S2P，不足以外推本板的真实热点和结温。','risk'),
'hub:46 hub:47 checkc:14 switch:6 scn:1')
groups=[audit['channels'][i:i+3] for i in range(0,21,3)]
routed=[]
for i,g in enumerate(groups):
    tx,rx,hs=g
    routed.append(['J'+str(i+1)+' / '+('P'+str(i) if i else 'UP'),
                   '、'.join(str(t['lanes'][0]['pin']) for t in [hs,tx,rx]),
                   *[f"{t['lanes'][0]['copper_mm']:.3f}" for t in g],
                   'D'+str(6*i+1)+'–D'+str(6*i+6)])
add('08　/　差分走线','一根线从芯片到哪一只插座脚','每个端口各有一对 TX、一对 RX 和一对 USB 2.0 数据线。先核验视图与收发方向，再看正负极性。表中 U1 依次列 D+、TX+、RX+ 的脚号，长度为正线的平面铜长。',
table(['端口','U1 三只正脚','TX / mm','RX / mm','D / mm','保护管'],routed,'compact')+
row(pic('up','图 06　J1 上行。橙色为发送，绿色为接收，紫色为 USB 2.0。折返用于 D− 长度补偿。'),
'''<h3>从 U1.96 开始查</h3><p>沿 UP_TX_IC_P 到 C100，经 100 nF 后为 UP_TX_P，穿过 D1 的信号焊盘，到 J1.5。该针在 B 座定义为 TX−。</p><p>本例仅在 J1 把两组 SS 的正负极性分别翻转。SS 支持对内纠正。D+ 始终到 3，D− 到 2。USB2 没有启用交换寄存器。</p>
<p>下行 A 口的 5、6 脚是 RX−、RX+。8、9 脚是 TX−、TX+。切勿整对互换收发。</p>''')+
block('核查范围','14 条发送线各串联一只 100 nF。RX 远端由对端发送器处理。PCB 长度不含电容封装、焊盘中心间隙、过孔壁和插座内部路径。'),
'options:36 options:152 options:153 checkc:3 checkc:6 wurev:2 typea:1')
add('09　/　六层叠层与回流','不要只看铜层的名字','本例把两面信号各自贴近一张地平面。电源分区放在 L4，避免把高速线路直接布在电源分界线上方。必须在重新填铜后检查实际多边形。',
row(pic('gnd','图 07　L2 地层，带有反焊盘开口。'),pic('vcc','图 08　L4 橙色为 3.3 V，黄色为端口供电。'))+
table(['层序','用途','与下一层的介质间隔'],[
['L1 · F.Cu','SS、D 线引出、局部控制与供电','0.10 mm'],
['L2 · In1.Cu','顶层信号的地参考面','0.15 mm'],
['L3 · In2.Cu','VDD12 核心供电面','0.49 mm'],
['L4 · In3.Cu','VDD33 岛与 PORT5V 面','0.15 mm'],
['L5 · In4.Cu','底层信号的地参考面','0.10 mm'],
['L6 · B.Cu','USB 2.0 主通路、局部控制与旁路器件','外侧阻焊独立建模']],'compact')+
block('回流检查','把走线按实际宽度投影到相邻地平面，扣除同一导体自己的换层孔与插座端子局部半径 0.55 和 0.98 mm。其余区域未发现无参考面的铜带。这不代表实测回流阻抗合格。'),
'hub:46 layout:17 layout:18')

g=field['convergence'];z=field['scenarios']
def zval(k):return f"{z[k]['Zdiff_ohm']:.2f} Ω"
add('10　/　阻抗与局部几何','为什么 90 Ω 不能反推出唯一线宽','以 0.16 mm 线宽、0.24 mm 边距、0.10 mm 介质厚度作候选。采用介电常数 4.1、铜厚 35 µm 和覆盖铜面上方 12 µm 的理想填平阻焊层。实际工厂参数尚未确定。',
'''<div class="strip"><b>计算方法</b>　用奇模对称面把问题减半。在空气和介质中分别求每米电容 C₀ 与 C，再用 Zdiff = 2 / (c √(C₀C)) 估算差分阻抗。此处 c 是真空光速。</div>'''+
table(['截面条件','差分估值','改变的量'],[
['标称，4 µm 网格',zval('nominal'),'用于同档条件比较'],
['无阻焊',zval('no_mask'),'忽略层间填充与表层覆盖'],
['窄线 / 宽线',zval('narrow')+' / '+zval('wide'),'0.145 / 0.175 mm，中心距固定'],
['薄介质 / 厚介质',zval('thin_dielectric')+' / '+zval('thick_dielectric'),'0.09 / 0.11 mm'],
['低 / 高介电常数',zval('low_Dk')+' / '+zval('high_Dk'),'3.8 / 4.4'],
['组合压力条件',zval('stress_low_Z')+' / '+zval('stress_high_Z'),'同时改变线宽、介质、铜厚与 Dk']],'compact')+
'''<h3>网格细化结果</h3>'''+
table(['近场网格']+[f"{p['params']['dx']*1000:g} µm" for p in g],[['差分 Ω']+[f"{p['Zdiff_ohm']:.3f}"for p in g]],'compact')+
'''<p>最后两档相差约 0.065 Ω。缩小和增大求解区域后也做了边界敏感性检查。这些观察说明该数值模型逐步收敛，不能说明介质和截面假设正确。</p>'''+
'''<p>按两根导体平面铜长之和统计，与另一根平行且铜边距在 0.240 ±0.002 mm 的区段占 68.44% 至 92.84%。即使在同一条链路内，也存在不符合该均匀截面的过渡段。</p>'''+
block('真实链路还缺什么','该模型限于均匀直线截面。焊盘、出线、玻纤编织、铜粗糙度、过孔、ESD 和连接器都可能改变损耗与阻抗。下一步是板厂复算、阻抗测试条、TDR、插损和眼图。','risk')+
'''<p class="muted">数据　output/field.json　　求解与趋势自检　field.py</p>''','layout:16 layout:17')

add('11　/　审图与纠错','规则通过后，仍有 74 组间距要看','KiCad 的通用铜间距设为 0.12 mm。另按较大的线宽或介质高度取基准，HS 的 3X 为 0.48 mm，SS 的 5X 为 0.80 mm。两项检查回答不同的问题。',
row(pic('compare','图 09　黄圈内 P3_D 靠近 VDD33 引出，最小边距 0.120 mm。虚线表示扇出统计区。'),
'''<h3>读懂 74 这个数</h3><p>以受检线对、相邻网络或线对为一组，记录最小间距。顶层 70 组，底层 4 组。包含反向重复和 GND 走线。它们用于复查局部耦合。</p><p>排除地线，并将 U1 中心 18.8 mm 方区单列后，区外没有其他走线命中当前筛选。该区域仍需审查。</p>''')+
table(['规则','实际回读','余下的不确定性'],[
['对内等长','21 对铜长差均小于 0.001 mm。','SS 参考 0.05 mm，HS 参考 1.25 mm。电气延时还需算封装与器件。'],
['换层','14 对 SS 全在顶层，7 对 D 各导体换层一次。','最近地孔中心距最大约 1.47 mm，仍需复核换层过渡。'],
['支线','42 个 TVS 的信号脚均在主路上。','线电容仅有典型值，TVS 到插座最大平面直线距离约 6.16 mm。'],
['反焊盘','移动引出与地回流后，投影检查通过。','全宽投影能发现中心线没有碰到的小缺口，但不能估算反射。']],'compact')+
'''<p>再按线段投影复算。六个下行口各自的 TX 与 D 线靠近时，受检两线的平行投影合计均为 3.88 mm。最小边距所在的 P3_D 与 VDD33 组合只有 0.88 mm。两项都应复核。</p>'''+
block('已复现的失误','U1.27 的电源孔曾切到 P3_D 参考面。另一次拉近保护器件时，正反两面的地孔间距过小。两次均调整几何后重做填铜和原生检查。','risk'),
'layout:16 layout:17 checkc:7 tvs:7')

add('12　/　封装与装配','检查孔槽时，要看板子两面','U1 的 100 个边脚之外还有接地裸露焊盘。将它记为 101 号，在符号、封装和网表三处追踪。热孔与钢网开窗分别统计。',
row(pic('back','图 10　底层按顶视方向显示。中心为热孔阵列，周围是去耦与控制电路。'),
'''<h3>中央焊盘的四个尺寸</h3>
<p>中心铜皮为 8.10 mm 正方形。边脚间距 0.40 mm，焊盘为 0.20 × 1.05 mm。</p>
<p>热孔直径 0.33 mm，按 1.20 mm 间距排成 6 × 6。假设填孔盖铜。36 个 1 mm 方形钢网窗合计覆盖约 54.87%。</p>
<p>工厂还需审核吸锡、空洞率和钢网厚度。</p>''')+
table(['回读的孔型','数量','复核要点'],[
['过孔','253','含 36 个热孔。最小名义环宽 0.10 mm。'],
['电镀圆孔','77','核实成品孔径、插入力与孔铜。'],
['电镀长槽','24','按槽计数，不折算为钻击数。查镀后槽宽和刀具。'],
['非金属化孔','4','直径 3.2 mm。查螺柱、垫片和外壳间隙。'],
['合计','358','孔槽特征数，不能代替工厂钻铣报告。']],'compact')+
block('板厚仍有冲突','本板取 1.20 mm。A 座焊尾 1.10 ±0.15 mm，相对板底为 −0.25 至 +0.05 mm。B 座新版图纸推荐 1.6 mm，其他厚度须调整温度工艺。需实测固定脚压入、吃锡与插拔力。','risk')+
'''<p>FreeCAD 回读 14 类代理模型，覆盖 152 件元件，787 个实体有效。按 1.13 mm 基材与两面各 35 µm 铜核对，101 个焊尾与孔槽位置匹配。装配外形约 129.25 × 133.26 × 16.11 mm。仍需带机壳和插头复查。</p>''',
'hub:55 hub:56 typea:1 wu:1 wurev:1 scn:2')

add('13　/　线束与人工示范','用线号和针号核对两束电源线','J8、J9 均为六位板入式线束。线色用于辅助辨认。核查时以电路网络、两端针号和线标为准。图中供电端采用试验接口定义，未确定实物端接。',
pic('output/harness.png','图 11　从 WireViz 生成的接线图。两束共 12 条导线，24 个端点已经对照网表和生成图。','widepic')+
table(['线束','第 1 至 2 针','第 3 针','第 4 至 6 针','板端'],[
['W1 / J8','PORT5V','PORT5V','GND','SCN，K 端子'],
['W2 / J9','VDD12','VDD33','GND','SCN，K 端子']],'compact')+
'''<p>试用 22 AWG。装配前确认绝缘外径、压接工具、导通、拉脱力、线长和均流。与电源端约定好 1 脚方向，核对正视图和焊接面镜像。未确定线长的列保留 TBD。</p>'''+
row('''<h3>看讲者如何追线</h3><p>Daniel Rojas 在 05:30 展示的图里，X1.2 到 X2.3 的 RX。逐端点核对能发现单看颜色遗漏的换序。07:00 后可见模板与端子表达。</p>''',
'''<h3>把同样的方法用于布线</h3><p>Tomasz Włostowski 在 12:13 至 12:29 比较两种转折。把首段方向不同的候选分别画出来，先检查它们是否挡住下一根线的出口。</p>''')+
'''<p class="muted">视频采用分段抽帧和讲义互查。WireViz 另核对局部字幕。没有使用录音转写。讲者页及讲义见第 20 页。</p>''',
'scn:1 scn:2 wire2025:57 route2015:29')

add('14　/　上板前的排障练习','看到设备树之后，先判断测试条件','先保存主机与线缆能力、供电波形、镜像来源和原始拓扑，再判断是否缺口。下表以本例六口、默认描述符以及已知的配置方式为前提。',
seq(('供电顺序','斜率与电压'),('时钟与复位','释放与保持'),('配置','绑带和镜像'),('上行','主机和线材'),('分口','供电与数据'))+
table(['观察到的现象','先查什么','为什么'],[
['完全不枚举','同步采集两轨、时钟、RESET_N、VBUS_DET。','需排除上电顺序、未释放复位和缺少主机电压。'],
['卡在 SOC_CFG','核验是否进入 CONFIG2，检查总线上拉与配置主控。','两根线具备上拉时，芯片可能一直等待主控完成配置。'],
['只有 2806h','先核实主机、线缆和端口都支持 SS，再查 J1、隔直和保护。','HS 主机没有 USB3 分支。上行失效会影响所有端口。'],
['出现 2840h','识别内部功能控制器 HFC，核对不可移除标志。','HFC 默认启用。仍然只有六个外部插座。'],
['2805h 和 5805h','排除镜像改写，再查相应 D+ 和 D− 是否同时被上拉。','按禁口绑带关闭一个外口，默认的两个 Hub PID 可各减一。'],
['仅一个口失败','比较相邻正常口。同步看 PRT_CTL、电压、故障与拓扑。','区分未供电、限流、D 线故障与 SS 训练失败。']],'compact')+
block('读懂过流判据','本例把已采样的低电平分组，先忽略使能后的前 10 ms，再判断 5 ms 连续低电平，或间隔小于 20 ms 的两组脉冲。没有模拟开关内部消抖和 Hub 的实际采样频率。')+
'''<p>在 <code>bench.py</code> 中构造 19 种上电与枚举场景、6 种低脉冲场景。<code>output/bench.json</code> 只记录离线判断。真实设备的 19 行测量与签核记录在另一张空表内。</p>''',
'hub:21 hub:23 hub:24 hub:33 hub:34 options:66 options:148')

add('15　/　Agent 工作流','把每项设计判断变成可复查的记录','LangGraph 按顺序执行八步。任一步失败就保留失败节点和已有证据。远端模式需要已经认证的 SSH 连接。选择远端后，连接失败会停在该分支。',
seq(('01　资料','型号与证据'),('02　重绘','本地或远端'),('03　原生检查','填铜和网表'),('04　回读','连接与几何'))+
seq(('05　计算','电源与阻抗'),('06　装配','模型与线束'),('07　反例','构造错误'),('08　审核','保留未决项'))+
'''<p>本次在 Linux 生成，隔离进程重绘的 23 份填铜前文件与本地副本逐一同摘要。原生 KiCad 9.0.9 返回零 ERC、零 DRC、零未布线、零图板差异。没有使用规则排除项。</p>
<h3>把错误放回四份临时工程</h3>'''+
table(['故意引入的问题','ERC','DRC','未连','图板差异','还需看的证据'],[
['断开一条 SS 线',0,2,1,0,'实际通路'],
['只在图上对调 D 线',0,0,0,2,'端点针序'],
['图板同时改错配置阻值',0,0,0,0,'独立器件规则'],
['移除相邻地平面',0,7,0,0,'参考面投影']],'tight')+
block('为什么还要再做 35 个反例','图板同步写错的阻值会通过原生检查。反例另覆盖供电、NC、极性、孔槽、支路和参考面。测试只能说明当前检查能发现这些指定错误。','risk')+
'''<h3>检索和作图分开验收</h3><p>本例新增 50 张知识卡，综合库共 113 张。首轮 50 题中有 48 题首位命中，追加的 12 题首轮为 10 题。修正后，两组回归的首位命中为 50 和 12，6 条无关查询均返回空。另有 20 道定版后自拟口语题，14 道首位命中，18 道进入前三。两道漏检题可按 USB28 和 USB44 回查。这些复测均不计作设计盲测。</p>
<p class="muted">执行详情　output/flow.json　·　output/workflow.mmd　·　output/station.json　·　checks/</p>''')

add('16　/　评审边界','什么已经验证，什么仍需测量','工程检查的终点是可供复查的学习样例。保留六类未决项。只有把相应批次的实物、样板、波形和审核意见放在一起，才能讨论是否放行。',
table(['审查维度','已有材料','放行还缺哪些证据'],[
['器件','100 脚表、订货号和勘误对照。','实际顶标、批次、温度范围、完整 BOM 与替代料。'],
['制造与装配','EDA、孔槽核对、装配模型和线束。','板厚、端子、填孔、钢网、实配与 DFM 回签。'],
['信号与 EMC','差分截面、走线、参考面与间距清单。','实叠层、74 组逐项评审、TDR、损耗、眼图、ESD 和辐射。'],
['供电','片电阻模型与行为级仿真。','上下电、阈值、反灌、满载、故障、纹波和热像。'],
['独立审图','图板一致、网表和错误样例。','逐页审图、布局复审、问题关闭记录和签名。'],
['USB 实测','默认 PID、故障树和测量表。','两代主机、六端口、并发、反复插拔、休眠和互操作。']],'compact')+
'''<h3>随包文件怎么用</h3>'''+
table(['从目录内打开','用途'],[
['index.html','查引脚、看走线与切层，逐项查看 74 组间距。'],
['output/USB5806-KiCad.zip','解压到新目录，用 KiCad 9 打开 .kicad_pro。'],
['output/USB5806_Lab.step','用机械 CAD 查看自建近似包络，保留坐标。'],
['output/bench-template.csv','19 行均为未测。记录样机、仪器、附件和审核人。'],
['USB5806设计与研读.md','按问题查 50 张卡。每条附来源和复查动作。']],'tight')+
block('使用范围','没有生成生产放行单，没有下单、操作电源或给芯片烧写配置。不要用仿真或检索得分替代测试报告。','risk'))

add('17　/　自测与迁移','合上图纸，能否重建关键决定','先只读上半页，写出你的判断、理由和需要的证据。再用下半页逐项核实。练习中已经读过原厂图纸，这些题只用于复习和定位薄弱点。',
'''<h3>练习题</h3>
<ol>
<li>检查 NC 列表时，有人把 U1 的 79 至 85 脚整体标为空脚。用哪一行台账反驳？缺少的旁路应接在哪里？</li>
<li>主机端 5.5 V，用 50 kΩ 与 100 kΩ 上下分压。直接送到 VBUS_DET 有什么问题？换缓冲器后还要检验什么？</li>
<li>1.2 V 电源改为 ±3% 后，标称工作范围仍满足。哪一只器件可能导致无法启动？最差余量还有多少？</li>
<li>换一条已确认只支持 USB 2.0 的线，主机看到 2806h、2840h。能否断定六路 SS 全部损坏，或者板上有第七个插座？</li>
<li>电源开关的限流下限为 1.20 A。若把 150 µF 在 1 ms 内充到 5.1 V，能否同时向重负载提供 0.9 A 而保证不限流？</li>
<li>板厂把信号层到地的介质从 0.10 调到 0.11 mm。原来的 0.16 / 0.24 mm 能否直接沿用？</li>
</ol><h3>核对你的推理</h3>'''+
index([('01','83 脚必须连 VDD12。该脚单配 100 nF 到地。',4),
('02','分压 3.667 V 超出普通输入工作范围。核对阈值、反灌和放电。',6),
('03','TPS3808G12 释放门限可能过高。保守估算少约 5.7 mV。',5),
('04','当前条件只能观察 HS。2840h 是内部功能控制器的默认 PID。',15),
('05','电容约需 0.765 A。若叠加 0.9 A 会超过限流下限。',7),
('06','介质加厚会改变阻抗。向板厂索取截面复算和测试条数据。',11)])+
block('迁移规则','若改成 C 型芯片、Type-C 插座、不同端口数或板载供电，请重新核对版本和拓扑，不能靠修改 BOM 名称迁移本练习。'))

notes={
'hub':'百脚功能、启动、供电、热参数及封装。核查第 57 页修订。','ds':'非 C 型订货名与旧 GPIO 别名。','dsc':'C 型器件对照，保留独立的型号与步进。','err':'A0 的待机功耗和 C0 修复说明。','errc':'按型号限定 Type-C 翻转问题。','checkc':'复用脚、保护、供电与布线。用于交叉核验。','evb':'早期图纸。按分区检查端口开关和控制线。','evba':'与早期版对照开关和限流电阻的变化。','guide':'辨认共用评估板上的器件与端口差异。','layout':'回流、差分对距、换层和长度差。','options':'配置与运行期功能，重点查第 148 页表 273。','typea':'A 口孔槽、视图和焊尾尺寸，采购版本待确认。','wu':'B 口旧图，用于比较固定脚及压入说明。','wurev':'B 口新版，核实推荐板厚、针序与温度条件。','scn':'线束壳体、孔位、K 端子与支持板厚。','switch':'电流限制、导通电阻和故障消抖。','tvs':'二极管方向、典型线电容和布局。','reset':'阈值、迟滞、延时与开漏复位。','trigger':'施密特门限、电源范围与静态输入电流。','xo':'有源晶振输出、选项与外形。','route2015':'讲义第 29 页涉及差分对。','wire2025':'讲义第 57 页涉及线束定义。'}
ordered='hub ds dsc err errc checkc evb evba guide layout options typea wu wurev scn switch tvs reset trigger xo route2015 wire2025'.split()
assert set(ordered)==set(book)==set(sources)==set(notes)
def listing(ids):
    rows=[]
    for k in ids:
        d=sources[k];n=ordered.index(k)+1
        url=esc(d.get('manufacturer_url',d['url']))
        rows.append(f'''<div class="ref"><span>{n:02}</span><div><a href="{url}">{esc(book[k])} ↗</a>
            <small>{d["pages"]} 页　·　{esc(notes[k])}</small></div><code>{d["sha256"][:12]}</code></div>''')
    return ''.join(rows)
add('18　/　来源索引　1 / 2','芯片、应用笔记与参考设计','点标题打开原件。右侧为所用副本 SHA-256 的前 12 位。完整摘要及获取地址见 data/sources.json。页码以存档 PDF 的实际页序为准。',listing(ordered[:11])+
'''<p class="muted">查阅时间为 2026 年 12 月 17 日。器件状态和供货情况可能变化，采购前应回看产品页。</p>''',
'status statusc board current')
talks=''.join(f'''<p class="caption"><a href="{esc(c["page"])}">{esc(c["event"])} ↗　{esc(c["speaker"])}　·　{esc(c["title"])}</a></p>'''for c in clips.values())
add('19　/　来源索引　2 / 2','连接器、外围器件与真人讲座','连接器图纸须对到完整料号和修订版。旧版及分销渠道副本仅用于辨析差异。讲座的画面时间、字幕来源和核对方式见 data/videos.json。',listing(ordered[11:])+talks,'aref can')

assert len(pages)==20
document='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>USB5806 六口集线器 · 设计与研读</title><link rel="stylesheet" href="viewer/print.css"></head><body>'''+''.join(pages).replace('@COUNT@',str(len(pages)))+'</body></html>'
(ROOT/'研读手册.html').write_text(document,encoding='utf8')
md=['# USB5806 六口集线器设计与研读','[离线审图](index.html) · [20 页手册](USB5806-研读手册.pdf) · [工程说明](README.md) · [实测空表](output/bench-template.csv)',
    '按器件、接线、布局、计算、装配和复验顺序整理。50 张卡采用原厂资料、讲者画面与本例回读交叉核对。视频只核对所列片段与讲义，WireViz 另核对局部字幕。本次是已看参考图的固定拓扑练习，未做盲测、样板测试或独立签核。','## 目录']
for chapter in dict.fromkeys(c['chapter'] for c in cards):
    group=[c for c in cards if c['chapter']==chapter]
    md.append(f'- [{chapter}](#card-{group[0]["id"].lower()}) · {len(group)} 条')
prev=None
for c in cards:
    head=c['chapter']
    if head!=prev:md.append('## '+head);prev=head
    md+=['<a id="card-'+c['id'].lower()+'"></a>','### '+c['id']+'　'+c['title'],c['evidence'],'**复核动作**　'+c['action']]
    refs=[]
    for r in c['refs']:
        if r['kind']=='lab':
            assert (ROOT/r['url']).is_file(),r
        else:assert r['url'].startswith('https://')
        refs.append(f'[{r["label"]}](<{r["url"]}>)')
    md.append(' · '.join(refs))
md+=['## 证据清单','[22 份文档的版本与摘要](data/sources.json) · [文档名](data/catalog.json) · [网页](data/web.json) · [讲座与时间点](data/videos.json) · [可移植卡片](data/cards.json)']
(ROOT/'USB5806设计与研读.md').write_text('\n\n'.join(md)+'\n',encoding='utf8')
print(len(pages),'pages',len(cards),'cards')
