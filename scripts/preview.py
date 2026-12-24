"""Metric orthographic QA views of the actual exported surfaces."""
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
def render(out,faces,rep):
    font=next((str(p) for p in [Path('C:/Windows/Fonts/msyh.ttc'),Path('/System/Library/Fonts/PingFang.ttc'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')] if p.exists()),None)
    def label(x,y,text,sz=28,color='#203c55'):
        d.text((x,y),text,fill=color,font=ImageFont.truetype(font,sz) if font else ImageFont.load_default())
    for view,cam in [('Plan',[0,0,1]),('Overview',[.7,-1.0,1.12])]:
        im=Image.new('RGB',(2400,1700),'#f2f5f7')
        d=ImageDraw.Draw(im)
        c=np.asarray(cam,dtype=float);c/=np.linalg.norm(c)
        i=np.array([1.,0.,0.]) if view=='Plan' else np.cross([0,0,1],c)
        i/=np.linalg.norm(i);j=np.cross(c,i)
        M=np.stack([i,-j,c]).T
        panels=[];tot=0
        for key,group in faces.items():
            entry=rep['meta'][key]
            if entry['role']=='ceiling':continue
            for v in group:
                p=np.array(v)@M
                panels.append((np.mean(p[:,2]),p,np.array(entry['color'])))
                tot+=1
        if not panels:raise ValueError('没有可见的非顶面')
        allp=np.vstack([p for _,p,_ in panels])[:,:2]
        mid=(allp.max(0)+allp.min(0))/2
        scale=min([1900,1320]/np.maximum(np.ptp(allp,axis=0),1e-5))
        def px(p):return tuple(np.round((p[:2]-mid)*scale+[1200,900]).astype(int))
        d.rectangle([0,0,2400,142],fill='#132d44')
        label(70,34,rep['name'],48,'white')
        label(1820,54,f"Soundvision  /  {view}",34,'#ccedfc')
        for z,p,col in sorted(panels,key=lambda x:x[0]):
            n=np.cross(p[1]-p[0],p[2]-p[0])
            if np.linalg.norm(n)<1e-9:continue
            if abs(n[2])/np.linalg.norm(n)<1.e-8:continue
            shade=1 if view=='Plan' else .76+.23*abs(n@np.array([-.35,-.40,.84]))/np.linalg.norm(n)
            pts=[px(x) for x in p]
            d.polygon(pts,fill=tuple((col*shade).astype(int)))
            d.line(pts+[pts[0]],fill='#f0f6f8',width=2)
        label(66,174,f"{rep['level']}   /   {tot} surfaces   /   m",30)
        if view=='Plan':
            x,y=px(np.zeros(3))
            d.ellipse([x-8,y-8,x+8,y+8],fill='#c53a28')
            d.line([x,y-6,x,y-63],fill='#c53a28',width=4)
            label(x+12,y-87,'+Y',26,'#af2b1c')
        label(67,1618,'几何核对图   ·   顶面隐藏   ·   观众面按地面标高表示',28)
        im.resize((1680,1190),Image.Resampling.LANCZOS).save(out/(view+'.png'))
