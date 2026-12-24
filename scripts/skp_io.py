import os,sys,ctypes as ct,math,json,collections
from ctypes import byref as ptr, c_void_p as Ref,c_char_p as Str,c_double as D,c_size_t as N,c_int32 as I,c_bool as B,c_uint8 as U, POINTER
from pathlib import Path
# Use the configured, installed desktop SDK only. Do not change process directories.
paths=[Path(os.environ['SKETCHUP_DIR'])] if os.environ.get('SKETCHUP_DIR') else []
paths+=sorted((Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'SketchUp').glob('SketchUp 20*'),reverse=True)
sdk_dir=next((d for d in paths if d.is_absolute() and (d/'SketchUpAPI.dll').is_file()),None)
if not sdk_dir:raise RuntimeError('未找到 SketchUpAPI.dll，请将 SKETCHUP_DIR 指向已安装的 SketchUp 程序目录')
dll_source = os.add_dll_directory(str(sdk_dir))
su=ct.CDLL(str(sdk_dir/'SketchUpAPI.dll'))
su.SUInitialize.restype=None
su.SUTerminate.restype=None
su.SUInitialize()
P3 = D*3
P2 = D*2
Color = U*4
class MaterialInput(ct.Structure):
    _fields_=[('num_uv_coords',N),('uv_coords',P2*4),('vertex_indices',N*4),('material',Ref)]
class SUError(Exception): pass
def check(ret,name):
    if ret: raise SUError(f'{name} returned {ret}')
def ok(name,*args):
    check(getattr(su,'SU'+name)(*args),name)
def out(name,*args,ty=Ref):
    v=ty()
    ok(name,*args,ptr(v))
    return v
def release(k,obj):
    ok(k+'Release',ptr(obj))
def cast(name,obj):
    fn=getattr(su,'SU'+name)
    fn.restype=Ref
    return Ref(fn(obj))
def getstr(name,*args):
    s=out('StringCreate')
    try:
        ok(name,*args,ptr(s))
        n=out('StringGetUTF8Length',s,ty=N).value
        a=ct.create_string_buffer(n+1)
        ok('StringGetUTF8',s,N(n+1),a,ptr(N()))
        return a.value.decode('utf-8')
    finally:release('String',s)
def refs(prefix,what,obj,*args):
    count=out(prefix+'GetNum'+what,obj,*args,ty=N)
    if not count.value:return []
    data=(Ref*count.value)(); n=N()
    ok(prefix+'Get'+what,obj,*args,count,data,ptr(n))
    return [Ref(data[i]) for i in range(n.value)]
def model_open(path=None):
    if path:
        return out_path(path)
    return out('ModelCreate')
def out_path(path):
    model=Ref()
    ok('ModelCreateFromFile',ptr(model),str(path).encode())
    return model
def provider(model,which):
    if which=='RenderingOptions': return out('ModelGetRenderingOptions',model)
    man=out('ModelGetOptionsManager',model)
    return out('OptionsManagerGetOptionsProviderByName',man,which.encode())
def option(target,name,val=None,render=False):
    a=out('TypedValueCreate')
    t='RenderingOptions' if render else 'OptionsProvider'
    try:
        ok(t+'GetValue',target,name.encode(),ptr(a))
        kind=out('TypedValueGetType',a,ty=I).value
        k={1:('Byte',U),2:('Int16',ct.c_short),3:('Int32',I),4:('Float',ct.c_float),5:('Double',D),6:('Bool',B),7:('Color',Color)}.get(kind)
        if k is None: return 'type',kind
        if val is not None:
            v=k[1](val) if kind!=7 else Color(*val)
            ok('TypedValueSet'+k[0],a,v)
            ok(t+'SetValue',target,name.encode(),a)
        v=out('TypedValueGet'+k[0],a,ty=k[1])
        return k[0],list(v) if kind==7 else v.value
    finally:release('TypedValue',a)
def set_camera(cam,loc,target,h,up=(0,0,1)):
    ok('CameraSetOrientation',cam,P3(*(p/.0254 for p in loc)),P3(*(p/.0254 for p in target)),P3(*up))
    ok('CameraSetPerspective',cam,B(False))
    ok('CameraSetOrthographicFrustumHeight',cam,D(h/.0254))
def read_camera(cam):
    eye,at,up=P3(),P3(),P3()
    ok('CameraGetOrientation',cam,ptr(eye),ptr(at),ptr(up))
    return ([round(x*.0254,4) for x in eye],[round(x*.0254,4) for x in at],round(out('CameraGetOrthographicFrustumHeight',cam,ty=D).value*.0254,4))
def scene(m,name,loc,t,h,up=(0,0,1),layers=()):
    page=out('SceneCreate')
    ok('SceneSetName',page,name.encode())
    ok('SceneSetFlags',page,I(0))
    for k in ['Camera','HiddenLayers']:ok('SceneSetUse'+k,page,B(True))
    ok('ModelAddScenes',m,N(1),ptr(page))
    cam=out('CameraCreate')
    set_camera(cam,loc,t,h,up)
    ok('SceneSetCamera',page,cam)
    ok('SceneClearLayers',page)
    for layer in layers:ok('SceneAddLayer',page,layer)
    return page
def make_setup(m):
    units=provider(m,'UnitsOptions')
    for key,v in dict(LengthFormat=0,LengthUnit=4,AreaUnit=4,VolumeUnit=4,LengthPrecision=3,AreaPrecision=3,VolumePrecision=3,SuppressUnitsDisplay=False).items():
        option(units,key,v)
    r=provider(m,'RenderingOptions')
    for key,v in dict(RenderMode=2,Texture=True,DisplaySketchAxes=False,DrawSilhouettes=False,DrawGround=False,DrawHorizon=False,EdgeDisplayMode=1,BackgroundColor=(242,246,249,255),ForegroundColor=(54,69,85,255)).items():
        option(r,key,v,True)


import numpy as np
MM=.0254
def read_skp(path):
    """Visible geometry by English tag or group name. Reject openings that need separate treatment."""
    m=model_open(path.resolve())
    data=collections.defaultdict(list)
    def visible(obj,kind,parent):
        de=cast(kind+'ToDrawingElement',obj)
        layer=out('DrawingElementGetLayer',de)
        if out('DrawingElementGetHidden',de,ty=B).value or not out('LayerGetVisibility',layer,ty=B).value:
            return None
        key=getstr('LayerGetName',layer)
        return key if key!='Layer0' else parent
    def walk(ent,key,t,level):
        if level>32:raise ValueError('组件嵌套超过 32 层，先整理副本')
        for face in refs('Entities','Faces',ent):
            k=visible(face,'Face',key)
            if k is None:continue
            if out('FaceGetNumInnerLoops',face,ty=N).value:
                raise ValueError(f'{k} 中有开孔，请先沿孔边分成无孔平面，或按 CAD 重新生成')
            v=[]
            for p in refs('Loop','Vertices',out('FaceGetOuterLoop',face)):
                q=t@np.array([*out('VertexGetPosition',p,ty=P3),1.])
                v.append((q[:3]*MM/q[3]).tolist())
            if np.linalg.det(t[:3,:3])<0:v.reverse()
            data[k].append(v)
        for kind,what in [('Group','Groups'),('ComponentInstance','Instances')]:
            for obj in refs('Entities',what,ent):
                k=visible(obj,kind,key)
                if k is None:continue
                x=np.array(out(kind+'GetTransform',obj,ty=D*16)).reshape(4,4).T
                if kind=='Group':
                    sub=out('GroupGetEntities',obj)
                else:
                    sub=out('ComponentDefinitionGetEntities',out('ComponentInstanceGetDefinition',obj))
                if k=='Untagged':
                    k=getstr(kind+'GetName',obj) or k
                walk(sub,k,t@x,level+1)
    try:
        walk(out('ModelGetEntities',m),'Untagged',np.eye(4),0)
    finally:release('Model',m)
    return dict(data)
def save_skp(path,title,faces,meta):
    model=model_open()
    try:
        make_setup(model)
        ok('ModelSetName',model,title.encode())
        ok('ModelSetDescription',model,'单位为米。观众面保留建筑标高，听音高度在 Soundvision 中另设。'.encode())
        root=out('ModelGetEntities',model)
        hidden=[]
        for key,group in faces.items():
            tag=out('LayerCreate')
            ok('LayerSetName',tag,key.encode())
            ok('ModelAddLayers',model,N(1),ptr(tag))
            g=out('GroupCreate')
            ok('EntitiesAddGroup',root,g)
            label=meta[key].get('name',key)
            ok('GroupSetName',g,(key+' · '+label).encode())
            ok('DrawingElementSetLayer',cast('GroupToDrawingElement',g),tag)
            if meta[key]['role']!='audience':hidden.append(tag)
            mat=out('MaterialCreate')
            ok('MaterialSetName',mat,(key+' '+label).encode())
            ok('MaterialSetColor',mat,Color(*meta[key]['color'],255))
            ok('ModelAddMaterials',model,N(1),ptr(mat))
            idx={tuple(v):0 for p in group for v in p}
            idx={v:i for i,v in enumerate(idx)}
            pts=(P3*len(idx))(*(P3(*(c/MM for c in v)) for v in idx))
            geo=out('GeometryInputCreate')
            ok('GeometryInputSetVertices',geo,N(len(idx)),pts)
            for vs in group:
                loop=out('LoopInputCreate')
                for p in vs:ok('LoopInputAddVertexIndex',loop,N(idx[tuple(p)]))
                i=out('GeometryInputAddFace',geo,ptr(loop),ty=N)
                mi=MaterialInput();mi.material=mat
                ok('GeometryInputFaceSetFrontMaterial',geo,i,ptr(mi))
            ok('EntitiesFill',out('GroupGetEntities',g),geo,B(True))
            release('GeometryInput',geo)
        allp=np.array([p for vs in faces.values() for v in vs for p in v])
        mid=(allp.max(0)+allp.min(0))/2
        w=max(float(np.linalg.norm(np.ptp(allp,axis=0))),1.)
        eye=mid+w*np.array([.85,-.94,.80]);h=w*1.05
        set_camera(out('ModelGetCamera',model),eye,mid,h)
        p=scene(model,'01 总览',eye,mid,h)
        scene(model,'02 俯视',mid+np.array([0.,0.,2*w]),mid,h,up=(0,1,0))
        if hidden and len(hidden)<len(faces):scene(model,'03 仅观众面',eye,mid,h,layers=hidden)
        ok('ModelSetActiveScene',model,p);ok('SceneActivate',p)
        ok('ModelSaveToFile',model,str(path.resolve()).encode())
    finally:release('Model',model)
    return read_skp(path)
