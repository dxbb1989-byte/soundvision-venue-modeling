"""Inventory an ASCII DXF without guessing physical dimensions or interpreting instructions."""
from collections import Counter
from pathlib import Path
import argparse, json, re

SIGNALS = {
    "plan": r"平面图?|floor\s*plan|layout",
    "section": r"剖面|剖视|section|[A-Z0-9一二三四五]\s*[-－—]\s*[A-Z0-9一二三四五]剖",
    "height": r"标高|高度|净高|elevation|height|(?:±|[+\-])\s*\d+\.\d{2,}",
    "audience": r"看台|观众|楼座|池座|座席|balcony|seating|audience|tribune",
    "stage": r"舞台|台口|台唇|stage|proscenium",
    "ceiling": r"天花|吊顶|顶棚|天棚|ceiling|soffit",
    "obstruction": r"柱|挑台|屋架|吊桥|column|truss|balcony",
}
def scan(path, handles=(), encoding=None):
    with path.open('rb') as f:
        head=f.read(32768)
    if head.startswith((b'AutoCAD Binary DXF', b'AC10')):
        raise ValueError('请先把 DWG 或二进制 DXF 的工作副本导出为 ASCII DXF')
    encoding=encoding or ('utf-8-sig' if re.search(rb'\bAC10(?:2[1-9]|[3-9]\d)\b',head)
                          else 'gbk' if b'ANSI_936' in head else 'cp1252')
    signals={k:[] for k in SIGNALS}
    info={'file':path.name,'encoding':encoding,'insunits':None,'entities':0,'types':Counter(),
          'layers':Counter(),'clues':signals,'handles':{},'needs_review':[]}
    handles={x.upper() for x in handles}
    def record(row):
        data=dict(row)
        if not row or data.get(67)=='1': return
        typ=data.get(0,''); layer=data.get(8,''); h=data.get(5,'').upper()
        info['entities']+=1
        info['types'][typ]+=1
        info['layers'][layer]+=1
        if h in handles:info['handles'][h]=row
        if typ not in ('TEXT','MTEXT','INSERT','ATTRIB','DIMENSION','ATTDEF'):return
        text=''.join(v for k,v in row if k in (1,3) or (k==2 and typ=='INSERT'))
        for k,rx in SIGNALS.items():
            if len(signals[k])<10 and re.search(rx,text+' '+layer,re.I):
                signals[k].append(dict(handle=h,layer=layer,text=text[:120],x=data.get(10),y=data.get(20)))
    section=None;var=None;row=[];done=False
    with path.open(encoding=encoding,errors='replace') as f:
        for raw in f:
            key=int(raw.strip())
            val=next(f,'')
            if not val:raise ValueError('DXF 组码缺少配对值')
            val=val.strip()
            if key==0:
                if section=='ENTITIES':record(row)
                row=[]
                if val=='SECTION':section='NAME'
                elif val=='ENDSEC':section=None
                elif val=='EOF':done=True;break
            if section=='NAME' and key==2:section=val
            if section=='HEADER':
                if key==9:var=val
                elif var=='$INSUNITS' and key==70:info['insunits']=int(val)
            if section=='ENTITIES' and (row or key==0):row.append([key,val])
    if not done or not info['entities']:raise ValueError('未读取到有效模型空间图元或 EOF')
    for k in ('plan','section','height','audience','stage','ceiling','obstruction'):
        if not signals[k]:info['needs_review'].append('未找到明确的文字线索 '+k+'，需查图层、图块和剖面')
    if not info['insunits']:info['needs_review'].append('单位未指定，需用已知尺寸校准')
    if handles-set(info['handles']):info['needs_review'].append('未找到句柄 '+', '.join(sorted(handles-set(info['handles']))))
    info['needs_review'].append('本清单未展开块参照或外部参照。平面和各剖面分别校准，文字命中不等于尺寸已经证实。')
    return info
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('dxf',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--handles',nargs='*',default=[]);p.add_argument('--encoding')
    a=p.parse_args()
    data=scan(a.dxf,a.handles,a.encoding)
    with a.out.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    print(data['entities'],data['insunits'],{k:len(v) for k,v in data['clues'].items()},data['needs_review'])
