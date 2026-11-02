# Provenance: copied from HaloSNES-SuperFX/tools/actor_animation.py (sha256 8d6044635678a5ff5345f95e4800d072a1d64a424bae408bc9c5c2a084b01a06)
# and the pure-math helpers of HaloSNES-SuperFX/tools/study_actor_pose.py (sha256 df541960fced997103ca4cb7fd4e6f66909a3c3964a1fdfda016b87dd65b4268).
import hashlib
import math
import struct

CHANNELS=[('node rotation flag data','<4h',8),('node transform flag data','<3f',12),('node scale flag data','<f',4)]


def layout(animation,default,frames):
    count=animation['node count'];nframes=animation['frame count']
    if animation['flags']&1:raise ValueError('Compressed animation unsupported')
    if not 1<=count<=64 or not 1<=nframes<=4096:raise ValueError('Animation dimensions outside bounded reader')
    offsets=[];fixed=dynamic=0
    for node in range(count):
        entry=[]
        for key,fmt,size in CHANNELS:
            bits=animation[key]
            if len(bits)!=2 or any(not 0<=b<=0xffffffff for b in bits):raise ValueError('Invalid channel mask')
            moving=bool(bits[node//32]&(1<<(node&31)))
            entry.append((moving,dynamic if moving else fixed,fmt,size))
            if moving:dynamic+=size
            else:fixed+=size
        offsets.append(entry)
    if animation['frame size']!=dynamic or len(default)!=fixed or len(frames)!=dynamic*nframes:raise ValueError('Animation channel/payload stride differs')
    return offsets


def read_frame(animation,default,frames,offsets,index):
    if not 0<=index<animation['frame count']:raise ValueError('Frame outside animation')
    result=[]
    for entry in offsets:
        channels=[]
        for moving,offset,fmt,size in entry:
            data=frames if moving else default;at=offset+(index*animation['frame size'] if moving else 0)
            values=struct.unpack_from(fmt,data,at)
            if struct.pack(fmt,*values)!=data[at:at+size]:raise ValueError('Source channel failed byte roundtrip')
            if any(not math.isfinite(v) for v in values):raise ValueError('Nonfinite source channel')
            channels.append(values)
        quaternion,translation,scale=channels
        if any(abs(v)>10000 for v in translation) or not 0<=scale[0]<=64:raise ValueError('Unsafe source orientation')
        result.append((tuple(v/32767 for v in quaternion),translation,scale[0]))
    return result


def audit(animation,default,frames):
    offsets=layout(animation,default,frames);digest=hashlib.sha256();lo,hi=math.inf,0;scale_lo,scale_hi=math.inf,0;position=0
    for i in range(animation['frame count']):
        for q,t,s in read_frame(animation,default,frames,offsets,i):
            length=math.sqrt(sum(v*v for v in q));lo=min(lo,length);hi=max(hi,length)
            scale_lo=min(scale_lo,s);scale_hi=max(scale_hi,s);position=max(position,*map(abs,t))
            digest.update(struct.pack('<8d',*q,*t,s))
    return dict(frames=animation['frame count'],bone_frames=animation['frame count']*animation['node count'],decoded_sha256=digest.hexdigest(),
        quaternion_norm_min=lo,quaternion_norm_max=hi,scale_min=scale_lo,scale_max=scale_hi,translation_max_abs=position)


def multiply(a,b):return tuple(tuple(sum(a[i][k]*b[k][j] for k in range(4)) for j in range(4)) for i in range(4))


def orientation(q,t,scale=1):
    x,y,z,w=(-q[0],-q[1],-q[2],q[3])
    rotation=((1-2*y*y-2*z*z,2*x*y-2*z*w,2*x*z+2*y*w),
              (2*x*y+2*z*w,1-2*x*x-2*z*z,2*y*z-2*x*w),
              (2*x*z-2*y*w,2*y*z+2*x*w,1-2*x*x-2*y*y))
    return tuple(tuple(c*scale for c in rotation[i])+(t[i],) for i in range(3))+((0,0,0,1),)


def inverse_bind(values):
    if len(values)!=13 or any(not math.isfinite(v) for v in values):raise ValueError('Invalid bind matrix')
    return tuple(tuple(values[1+j*3+i]*values[0] for j in range(3))+(values[10+i],) for i in range(3))+((0,0,0,1),)


def hierarchy(nodes,channels):
    if len(nodes)!=len(channels):raise ValueError('Channel/node count differs')
    matrices=[]
    for i,(node,(q,t,s)) in enumerate(zip(nodes,channels)):
        p=node['parent']
        if not (p==-1 and i==0 or 0<=p<i):raise ValueError('Model hierarchy must reach prior/root nodes')
        local=orientation(q,t,s);matrices.append(local if p<0 else multiply(matrices[p],local))
    if len(matrices)!=len(nodes):raise ValueError('Channel/node count differs')
    return matrices


def skin(vertex,matrices):
    xyz=vertex[:3];a,b,word=vertex[8:11]
    if not 0<=word<=65535 or a%3 or b%3:raise ValueError('Invalid encoded skin channels')
    weight=(word&32767)/32767-(1 if word&32768 else 0)
    if not 0<=weight<=1:raise ValueError('Negative/outside model weight is unsupported')
    entries=[(a//3 if a>=0 else -1,weight),(b//3 if b>=0 else -1,1-weight)]
    result=[0,0,0]
    for node,w in entries:
        if w==0:continue
        if not 0<=node<len(matrices):raise ValueError('Nonzero weight has invalid node')
        for axis in range(3):result[axis]+=w*(sum(matrices[node][axis][k]*xyz[k] for k in range(3))+matrices[node][axis][3])
    return tuple(result)


