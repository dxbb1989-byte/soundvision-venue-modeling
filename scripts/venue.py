"""Create metric, low-face-count Soundvision geometry from reviewed venue data."""
import argparse, csv, hashlib, json, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from itertools import pairwise
import numpy as np

PRESETS={'fast':(.60,15.,.30),'standard':(.25,10.,.12),'high':(.055,5.,.035)}
COLORS={'audience':[35,129,169],'ground':[91,151,129],'structure':[175,189,201],
        'stage':[208,147,68],'ceiling':[130,152,171],'obstacle':[137,102,100]}
TYPES=('图纸实测','几何计算','推算','待确认')
def require(ok,why):
    if not ok:raise ValueError(why)
def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
def write(path,data):
    with path.open('x',encoding='utf-8') as f:
        if isinstance(data,str):f.write(data)
        else:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
def vec(v,n):
    a=np.asarray(v,dtype=float)
    require(a.shape==(n,) and np.all(np.isfinite(a)),f'需要 {n} 个有限数值，得到 {v}')
    return a
def length(v):return float(np.linalg.norm(v))
def frame(cfg,choice):
    f=cfg.get('frame',{})
    if choice=='auto':
        choice='stage_front' if f.get('stage_front') is not None and f.get('forward') is not None else 'center'
    require(choice in ('center','stage_front','stage_center','custom'), '原点类型无效')
    require(choice in f and f[choice] is not None,'原点缺失 '+choice+'，请用已知基准填写，勿猜测')
    origin=vec(f[choice],3)
    if choice.startswith('stage'):require('forward' in f,'指定舞台原点时需给出指向观众的二维向量 forward')
    y=vec(f.get('forward',[0,1]),2)
    require(length(y)>1e-9,'观众方向不可为零')
    y=y/length(y)
    rotation=np.array([[y[1],-y[0],0],[y[0],y[1],0],[0,0,1]])
    return choice,origin,rotation
def reduce_profile(raw,eps,keep):
    # Preserve endpoints and marked transitions. Bound vertical error at every supplied station.
    p=np.asarray(raw,dtype=float)
    require(p.ndim==2 and p.shape[1]==2 and len(p)>1 and np.all(np.isfinite(p)) and np.all(np.diff(p[:,0])>0),'剖面深度必须严格递增')
    ids=sorted({0,len(p)-1,*keep})
    require(ids[0]==0 and ids[-1]==len(p)-1,'keep 越界')
    def recurse(i,j):
        if j==i+1:return [i]
        segment=p[i+1:j]
        t=(segment[:,0]-p[i,0])/(p[j,0]-p[i,0])
        delta=abs(segment[:,1]-p[i,1]-t*(p[j,1]-p[i,1]))
        if max(delta)<=eps:return [i]
        k=i+1+int(np.argmax(delta))
        return recurse(i,k)+recurse(k,j)
    selected=[n for i,j in pairwise(ids) for n in recurse(i,j)]+[ids[-1]]
    actual=float(max(abs(np.interp(p[:,0],p[selected,0],p[selected,1])-p[:,1])))
    return p[selected],actual
def generate(g,level):
    if 'faces' in g:return g['faces'],None
    eps,angle,height=PRESETS[level]
    profile,err=reduce_profile(g['profile'],height,g.get('keep',[]))
    kind=g['shape']
    if kind=='arc':
        centre=vec(g['center'],2)
        a,b=np.deg2rad(vec(g['angles'],2))
        r=max(profile[:,0])
        require(min(profile[:,0])>0 and 0<abs(b-a)<=math.tau+1e-10,'检查半径和圆心角')
        step=min(math.radians(angle),2*math.acos(max(-1,1-eps/r)))
        count=max(1,math.ceil(abs(b-a)/step))
        require(count<20000,'分段过多，检查米制单位')
        axes=[(centre,np.array([math.cos(t),math.sin(t)])) for t in np.linspace(a,b,count+1)]
        sag=r*(1-math.cos(abs(b-a)/(2*count)))
    elif kind=='straight':
        x=vec(g['left'],2);y=vec(g['right'],2)
        d=vec(g['depth'],2)
        require(length(d)>1e-9,'进深方向不可为零')
        d=d/length(d)
        require(length(x-y)>.001 and abs((x-y)@d)<1.e-5*length(x-y),'直看台端点和进深方向须正交')
        axes=[(x,d),(y,d)]
        count=1;sag=0.
    else:raise ValueError('未知建模方式 '+kind)
    paths=[[np.array([*(base+axis*depth),z]) for depth,z in profile] for base,axis in axes]
    return [[A[i],B[i],B[i+1],A[i+1]] for A,B in pairwise(paths) for i in range(len(profile)-1)],{
        'segments':count,'bands':len(profile)-1,'sag_m':sag,'profile_error_m':err}
def normal(p):
    v=p-p[0];n=np.cross(v,np.roll(v,-1,axis=0)).sum(0)
    require(length(n)>1e-7,'退化面或自交面')
    return n/length(n),length(n)/2
def polygon(raw):
    p=np.asarray(raw,dtype=float)
    require(p.ndim==2 and p.shape[1]==3 and len(p)>=3 and np.isfinite(p).all(),'顶点必须为有限三维坐标')
    n,area=normal(p)
    require(max(abs((p-p[0])@n))<=1e-5,'非共面，请保留控制点并拆成平面')
    e=np.roll(p,-1,axis=0)-p
    size=np.linalg.norm(e,axis=1)
    require(min(size)>.0001 and area>1e-6,'过短边或面过小')
    # Every point must lie on the interior side of every edge. This catches star polygons as well.
    for a,v,L in zip(p,e,size):
        require(min((p-a)@np.cross(n,v))>=-1e-7*L,'凹面或自交，请分为无孔凸面')
    require(len({tuple(x) for x in p})==len(p),'重复顶点')
    return p,n,area
def overlap(p,q,n):
    for v in (p,q):
        for edge in np.roll(v,-1,axis=0)-v:
            axis=np.cross(n,edge);a=p@axis;b=q@axis
            if min(max(a),max(b))-max(min(a),min(b))<=1e-6*length(axis):return False
    return True
def audit(faces):
    entries=[];keys=set();bounds=[];summary={};reverse=[];shared=Counter()
    for k,group in faces.items():
        require(group,k+' 空分组')
        area=0;points=[];low=1.
        for i,v in enumerate(group):
            tag=f'{k}/{i+1}'
            try:p,n,A=polygon(v)
            except ValueError as e:raise ValueError(tag+' '+str(e)) from e
            key=tuple(sorted(tuple(x) for x in p.round(6)))
            require(key not in keys,'重复面 '+tag)
            keys.add(key)
            entries.append((p,n,tag));bounds.append([p.min(0),p.max(0)])
            area+=A;points.extend(p);low=min(low,n[2])
            for a,b in zip(p.round(6),np.roll(p.round(6),-1,axis=0)):
                shared[tuple(sorted([tuple(a),tuple(b)]))]+=1
        points=np.array(points)
        summary[k]=dict(count=len(group),area_m2=round(area,4),low=round(float(points[:,2].min()),6),
                        high=round(float(points[:,2].max()),6),min_nz=round(float(low),6))
    require(entries,'未生成有效面')
    box=np.array(bounds)
    active=[]
    for i in np.argsort(box[:,0,0]):
        p,n,tag=entries[i]
        active=[j for j in active if box[j,1,0]>=box[i,0,0]-1e-6]
        for j in active:
            if np.any(box[j,0]>box[i,1]+1e-6) or np.any(box[j,1]<box[i,0]-1e-6):continue
            q,m,other=entries[j]
            if abs(n@m)<1-1e-10 or max(abs((q-p[0])@n))>1e-6:continue
            require(not overlap(p,q,n),'共面重叠 '+other+' 和 '+tag)
        active.append(i)
    return dict(total=len(entries),groups=summary,min=box[:,0].min(0).tolist(),max=box[:,1].max(0).tolist(),
                boundary_segments=sum(v==1 for v in shared.values()),multi_segments=sum(v>2 for v in shared.values()))
def txtread(path,winding='su4sv'):
    groups=defaultdict(list);key=None;unit=False;labels=set()
    with path.open(encoding='utf-8-sig',newline='') as fp:
        for row in csv.reader(fp):
            if not row:continue
            if row[0].startswith(';'):
                if row==['; LengthUnit','m']:unit=True
                if key is not None:
                    groups[key].append(v[::-1] if winding=='su4sv' else v);key=None
            elif row[0]=='Label':
                require(unit and key is None and len(row)==2 and row[1] not in labels,'单位、分隔符或标签错误')
                labels.add(row[1]);key,number=row[1].rsplit(' ',1)
                require(number.isdigit() and key,'标签应为组名和序号');v=[]
            else:
                require(key is not None and len(row)==3,'TXT 需要三列坐标')
                v.append(list(map(float,row)))
    require(key is None and groups,'TXT 为空或截断')
    return dict(groups)
# Match the ten-line preamble of the Windows SU4SV 7.0 by-layer export.
# The first line identifies the file dialect. Record the actual writer in audit.json.
SU4SV_HEADER = (
    '"; Exported by SU4SV v7.0"', '"; Venue"',
    '";   using Outside is front (white)"', '";   using Name By Layer"',
    '";   using Visible Entities"', '";"', '";"', '";"', '"; LengthUnit","m"', '";"'
)

def label_width(count):
    # In the reference export 8 faces use 1..8, but 9 use 01..09.
    return len(str(count + 1))

def check_txt_format(path):
    """Validate the export profile independently of the loose geometry reader."""
    counts=Counter()
    widths={}
    points=None
    numeric=re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?')
    with path.open(encoding='utf-8',newline='') as fp:
        for line_no,expected in enumerate(SU4SV_HEADER,1):
            line=fp.readline()
            require(line.endswith('\r\n'),f'TXT 第 {line_no} 行缺失或不是 CRLF 换行')
            value=line[:-2]
            valid=(re.fullmatch(r'"; [^"\r\n]+"',value) if line_no==2 else value==expected)
            require(valid,f'TXT 第 {line_no} 行不符合 SU4SV 7.0 按图层导出的文件头。旧文件可用 extract 提取几何后重新生成。')
        for line_no,line in enumerate(fp,11):
            require(line.endswith('\r\n'),f'TXT 第 {line_no} 行缺少 CRLF 换行')
            value=line[:-2]
            if points is None:
                match=re.fullmatch(r'"Label","([^"\r\n]+) ([0-9]+)"',value)
                require(match,f'TXT 第 {line_no} 行应为面标签')
                key,number=match.groups()
                counts[key]+=1
                width=widths.setdefault(key,len(number))
                require(number==str(counts[key]).zfill(width),f'TXT 第 {line_no} 行 {key} 面编号不连续或位数不一致')
                points=0
            elif value=='";"':
                require(points>=3,f'TXT 第 {line_no} 行之前的面不足三个顶点')
                points=None
            else:
                coords=value.split(',')
                require(len(coords)==3 and all(numeric.fullmatch(x) and math.isfinite(float(x)) for x in coords),
                        f'TXT 第 {line_no} 行坐标或面分隔符异常')
                points+=1
    require(counts and points is None,'TXT 无面或末尾缺少面分隔符')
    for key,count in counts.items():
        require(widths[key]==label_width(count),f'TXT 分组 {key} 编号宽度与 SU4SV 7.0 样本规则不符')
    return dict(profile='SU4SV 7.0 / Name By Layer',unit='m',newline='CRLF',
                group_count=len(counts),face_count=sum(counts.values()))

def txtwrite(path,faces,winding):
    require(winding in ('su4sv','ccw'),'未知 TXT 点序')
    lines=list(SU4SV_HEADER)
    for k in sorted(faces):
        g=faces[k]
        width=label_width(len(g))
        for i,v in enumerate(g,1):
            lines.append(f'"Label","{k} {i:0{width}d}"')
            for p in (v[::-1] if winding=='su4sv' else v):
                lines.append(','.join(str(float(x)) if x else '0.0' for x in p))
            lines.append('";"')
    with path.open('xb') as f:f.write(('\r\n'.join(lines)+'\r\n').encode('ascii'))
    return check_txt_format(path)
def equal(a,b):
    require(set(a)==set(b),'分组不匹配')
    for k in a:
        def key(v):
            # area, position and signed normal provide a search key independent of the starting vertex.
            p=np.array(v);n,A=normal(p)
            return np.r_[p.min(0),p.max(0),n,A]
        rest=[(np.array(v),key(v)) for v in b[k]]
        for vs in a[k]:
            q=key(vs)
            def match(item):
                raw,s=item
                if not np.allclose(q,s,atol=1e-6,rtol=1e-8):return False
                return all(min(np.linalg.norm(raw-p,axis=1))<=1e-6 for p in vs)
            i=next((i for i,r in enumerate(rest) if match(r)),None)
            require(i is not None,'回读坐标或法线不匹配 '+k);rest.pop(i)
        require(not rest,'回读面数不匹配 '+k)
def from_source(cfg,base):
    if not cfg.get('source'):return {}
    p=(base/cfg['source']).resolve()
    if p.suffix.lower()=='.skp':
        import skp_io
        return skp_io.read_skp(p)
    if p.suffix.lower()=='.txt':return txtread(p,cfg.get('source_winding','su4sv'))
    raw=load(p);return raw.get('faces',raw)
def build(cfg,base,level,choice):
    source=from_source(cfg,base)
    require(cfg.get('unit')=='m','需先校准单位并声明 unit 为 m')
    env=cfg['environment'];require(env in ('indoor','outdoor'),'environment 选 indoor 或 outdoor')
    choice,o,r=frame(cfg,choice)
    zones=cfg['groups']
    require(set(source)==(set(source)&set(zones))|set(cfg.get('omit',[])),'源文件有未分类分组或 omit 不正确')
    require(not set(cfg.get('omit',[]))&set(zones),'同一组不能同时保留和省略')
    meta={};faces={};warnings=[];flipped=Counter();quality={}
    if choice=='center' and 'stage_front' in cfg['frame'] and 'forward' not in cfg['frame']:warnings.append('舞台方向不明，使用场地中心和源轴向')
    provenance=cfg.get('evidence',[])
    for e in provenance:
        require(e['kind'] in TYPES and e.get('item') and e.get('basis'),'尺寸来源记录不完整')
        if e['kind']=='待确认':warnings.append('待确认 · '+e['item'])
    for item in cfg.get('required',['平面比例','标高基准','观众面']):
        if not any(e['item']==item and e['kind']!='待确认' for e in provenance):warnings.append('缺少已核对的依据 · '+item)
    for k,z in zones.items():
        require(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,23}',k) and k.lower()!='layer0','使用英文短组名 '+k)
        role=z['role'];require(role in COLORS,'未知分组类别 '+role)
        default=['fast','standard','high'] if role in ('audience','stage','ground','obstacle') else ['standard','high']
        if level not in z.get('levels',default):continue
        if k in source:
            require(not ('faces' in z or 'shape' in z),'同名分组来源冲突 '+k)
            g=source[k];err=None
        else:g,err=generate(z,level)
        if err:quality[k]=err
        orientation=z.get('orientation',{'audience':'up','ground':'up','stage':'up','ceiling':'down'}.get(role,'keep'))
        require(orientation in ('up','down','keep','target'),'orientation 无效')
        require(role!='audience' or orientation=='up','观众面必须向上')
        processed=[]
        for v in g:
            p=(np.asarray(v,dtype=float)-o)@r.T
            p=p.round(9)
            p,n,_=polygon(p)
            dot=1.
            if orientation in ('up','down'):dot=n[2]*(1 if orientation=='up' else -1)
            elif orientation=='target':dot=n@((vec(z['target'],3)-o)@r.T-p.mean(0))
            require(abs(dot)>1e-7,'朝向不明确 '+k)
            if dot<0:p=p[::-1];flipped[k]+=1
            processed.append(p.tolist())
        faces[k]=processed
        rgb=z.get('color',COLORS[role])
        require(len(rgb)==3 and all(isinstance(c,int) and 0<=c<=255 for c in rgb),'RGB 不合法')
        meta[k]={'role':role,'name':z.get('name',k),'color':rgb,'orientation':orientation}
        if 'ear_m' in z:
            require(role=='audience' and 0<float(z['ear_m'])<4,'听音高度只用于观众区，请核实以米计的数值')
            meta[k]['ear_m']=float(z['ear_m'])
    require(len(set(k.lower() for k in meta))==len(meta),'组名忽略大小写后冲突')
    roles={z['role'] for z in meta.values()}
    if 'audience' not in roles:warnings.append('没有定义观众区，不能用于观众区覆盖统计')
    if 'ground' not in roles and not cfg.get('ground_is_audience'):warnings.append('未单列地面，核实是否被遗漏')
    if env=='indoor':
        if 'ceiling' not in roles:warnings.append('室内场馆未包含天花或楼座底面，检查遮挡')
        if not cfg.get('obstructions_reviewed'):warnings.append('请核对挑台、梁柱、楼座底面及其他遮挡')
    if level=='high' and not quality:warnings.append('已显式给定全部面，高精度需从原始曲线或剖面重新取样')
    if 'stage' in roles and not cfg['frame'].get('stage_front'):warnings.append('舞台存在，尚未记录台口中点')
    for k,v in meta.items():
        if v['role']=='structure' and v['orientation']=='keep':warnings.append(k+' 按源模型保留法线，请核对室内侧或室外侧')
    inspection=audit(faces)
    report=dict(name=cfg['name'],environment=env,level=level,origin_mode=choice,origin=o.tolist(),rotation=r.tolist(),
                meta=meta,evidence=provenance,warnings=list(dict.fromkeys(warnings)),flipped=dict(flipped),sampling=quality,
                excluded=sorted((set(zones)|set(source))-set(faces)),geometry=inspection,
                soundvision='未实测',txt='未生成',skp='未生成')
    return faces,report


def markdown(rep):
    g=rep['geometry'];m=rep['meta']
    audience=sum(z['count'] for k,z in g['groups'].items() if m[k]['role']=='audience')
    role_names={'audience':'观众','ground':'地面','stage':'舞台','structure':'建筑','ceiling':'顶面或楼座底','obstacle':'遮挡物'}
    out=['# '+rep['name'],'',f"模型共 {g['total']} 个面，其中 {audience} 个观众面。所有长度单位为米。",'',
         f"环境为 {rep['environment']}，精度为 {rep['level']}。按 {rep['origin_mode']} 定位，原点为 {rep['origin']}，观众方向取源坐标 {rep['rotation'][1]}。",
         f"模型范围从 {g['min']} 到 {g['max']}。",'',
         '## 文件与软件检查','',f"- TXT {rep['txt']}",f"- SKP {rep['skp']}",f"- Soundvision {rep['soundvision']}",
         '- 已检查退化面、非共面、自交或凹面、重复面、共面重叠及指定方向。穿插、声学遮挡和实际听音区域另行核对。',
         f"- 按整边统计，单侧边 {g['boundary_segments']} 条，多面共边 {g['multi_segments']} 条。开敞边及长短边相接处需结合模型检查。",'',
         '## 分组与高度','', '| 组名 | 区域 | 用途 | 面数 | 最低标高 | 最高标高 | 建议耳高 |','|---|---|---|---:|---:|---:|---:|']
    for k,v in g['groups'].items():
        x=m[k];height=x.get('ear_m','待定' if x['role']=='audience' else '—')
        out.append(f"| {k} | {x['name']} | {role_names[x['role']]} | {v['count']} | {v['low']:.3f} | {v['high']:.3f} | {height} |")
    out+=['','耳高为相对地面的建议值，未加在模型顶点上，须在 Soundvision 中设定。','',
          '## 取样与来源','']
    for k,q in rep['sampling'].items():
        out.append(f"- {k} 有 {q['segments']} 段，{q['bands']} 条坡带。最大弦高差 {q['sag_m']:.4f} m，给定剖面采样点最大高差 {q['profile_error_m']:.4f} m。")
    out.extend(f"- {e['kind']} · {e['item']}　{e['basis']}" for e in rep['evidence'])
    if rep['excluded']:out.append('- 本版省略 '+', '.join(rep['excluded']))
    if rep['flipped']:out.append('- 调整法线 '+', '.join(f'{k} {v} 面' for k,v in rep['flipped'].items()))
    out+=['','## 复核说明','']+['- '+w for w in rep['warnings']]
    if not rep['warnings']:out.append('未触发资料缺项提示。仍需结合图纸和实际工况核验。')
    return '\n'.join(out)+'\n'
def run(a):
    if a.command=='check':
        profile=None if a.geometry_only else check_txt_format(a.source)
        f=txtread(a.source,a.winding)
        info=audit(f)
        info['txt_format']=profile if profile else '已跳过格式检查，仅核验几何'
        # The SU4SV reader reverses vertices. Report file order separately.
        info['sha256']=hashlib.sha256(a.source.read_bytes()).hexdigest()
        info['winding']=a.winding
        info['raw_txt_xy_from_above']={}
        for group,polys in f.items():
            counts=dict(cw=0,ccw=0,vertical=0)
            for poly in polys:
                raw=poly[::-1] if a.winding=='su4sv' else poly
                n,_=normal(np.asarray(raw,dtype=float))
                counts['vertical' if abs(n[2])<1e-8 else 'cw' if n[2]<0 else 'ccw']+=1
            info['raw_txt_xy_from_above'][group]=counts
        info['note']='原始 TXT 俯视点序与回读后的 min_nz 分开核对。软件内点序、耳高及有效计算侧需另行验证。'
        if a.skp:
            import skp_io
            equal(f,skp_io.read_skp(a.skp))
        print(json.dumps(info,ensure_ascii=False,indent=2))
        return
    if a.command=='extract':
        if a.source.suffix.lower()=='.skp':
            import skp_io
            f=skp_io.read_skp(a.source)
        else:f=txtread(a.source,a.winding)
        require(f,'源文件无可见面')
        write(a.out,{'faces':f})
        print({k:len(v) for k,v in f.items()});return
    cfg=load(a.config)
    faces,rep=build(cfg,a.config.parent,a.level or cfg.get('level','standard'),a.origin or cfg.get('origin','auto'))
    require(not a.out.exists(),'输出目录已存在，请使用新版本目录')
    a.out.mkdir(parents=True)
    rep['winding']=a.winding
    txt=a.out/'Venue.txt'
    rep['txt_format']=txtwrite(txt,faces,a.winding)
    rep['txt_writer']='venue.py'
    equal(faces,txtread(txt,a.winding))
    rep['txt']='由 venue.py 按 SU4SV 7.0 图层格式生成，已检查文件结构并回读比对顶点和法线，文件点序为 '+a.winding
    rep['sha256']=hashlib.sha256(txt.read_bytes()).hexdigest()
    write(a.out/'geometry.json',{'faces':faces})
    failures=[]
    if not a.no_skp:
        try:
            import skp_io
            path=a.out/'Venue.skp'
            equal(faces,skp_io.save_skp(path,cfg['name'],faces,rep['meta']))
            rep['skp']='已通过本机 SketchUp 接口重开并比对分组、顶点和法线'
        except Exception as exc:
            rep['skp']='未通过，勿交付此 SKP。'+str(exc)
            failures.append(rep['skp'])
    if not a.no_preview:
        try:
            from preview import render
            render(a.out,faces,rep)
        except Exception as exc:
            failures.append('预览失败 '+str(exc));rep['warnings'].append(failures[-1])
    write(a.out/'audit.json',rep)
    write(a.out/'报告.md',markdown(rep))
    print(a.out.resolve(),rep['geometry']['total'],rep['warnings'])
    if failures:raise RuntimeError(' / '.join(failures))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    tasks=p.add_subparsers(dest='command',required=True)
    for cmd in ('build','extract','check'):
        task=tasks.add_parser(cmd)
        task.add_argument('--winding',choices=['su4sv','ccw'],default='su4sv')
        if cmd=='build':
            task.add_argument('config',type=Path);task.add_argument('out',type=Path)
            task.add_argument('--level',choices=PRESETS)
            task.add_argument('--origin',choices=['auto','center','stage_center','stage_front','custom'])
            task.add_argument('--no-skp',action='store_true');task.add_argument('--no-preview',action='store_true')
        else:
            task.add_argument('source',type=Path)
            if cmd=='extract':task.add_argument('out',type=Path)
            else:
                task.add_argument('--skp',type=Path)
                task.add_argument('--geometry-only',action='store_true',help='只检查旧版或其他格式的几何，不验证导入文件结构')
    try:run(p.parse_args())
    except ValueError as exc:p.error(str(exc))
    finally:
        if 'skp_io' in sys.modules:sys.modules['skp_io'].su.SUTerminate()
