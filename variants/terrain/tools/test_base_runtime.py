"""Run banked geometry and projection arithmetic on Mesen's emulated NES CPU.

Uses a dedicated test ROM and portable emulator configuration. No normal ROM,
saved game, SD card or user's controller configuration is changed.
"""
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import sys
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build/bases-test'


def fixtures():
    cases = []
    for a in [0, 1, 255, 256, 32767, 32768, 65534, 65535]:
        for b in [0, 1, 255, 256, 32767, 32768, 65534, 65535]:
            cases.append((0, a, b, 0, a*b, None, None))
    for a in [-32768, -32767, -1, 0, 1, 127, 32766, 32767]:
        for b in [-32768, -32767, -1, 0, 1, 127, 32766, 32767]:
            cases.append((1, a & 65535, b & 65535, 0, (a*b) & 0xFFFFFFFF, None, None))
    def divide(n, d):
        q, r = divmod(n, d) if d else (0xFFFFFFFF, None)
        cases.append((2, 0, d, n, q, r, int(d == 0)))
    for n in [0, 1, 65535, 65536, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF]:
        for d in [0, 1, 2, 255, 256, 32768, 65534, 65535]:
            divide(n, d)
    rng = random.Random(41712)
    for _ in range(24):
        divide(rng.randrange(1 << 32), rng.randrange(1, 65536))
    for depth in [0, 127, 128, 1024, 32767, 65535]:
        for lateral in [-32768, -1024, -1, 0, 1024, 32767]:
            vertical = rng.choice([-32768, -1024, -1, 0, 1024, 32767])
            focal = rng.choice([640, 1280, 5120])
            near = int(depth < 128 or depth >= 32768)
            def axis(value):
                magnitude = min(32767, abs(value)*focal//depth)
                return -magnitude if value < 0 else magnitude
            x, y = (0, 0) if near else (axis(lateral), axis(vertical))
            packed = (x & 65535) | ((y & 65535) << 16)
            cases.append((3, depth, lateral & 65535, (vertical & 65535) | (focal << 16), packed, None, near))
    assert len(cases) < 256
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD/'arithmetic.bin').write_bytes(b''.join(struct.pack('<BHHI',op,a,b,n) for op,a,b,n,*_ in cases))
    (BUILD/'base_fixtures.inc').write_text(f'BASE_FIXTURE_COUNT = {len(cases)}\n')
    (BUILD/'expected.txt').write_text('\n'.join(f'{q} {r if r is not None else -1} {c if c is not None else -1}'
        for _,_,_,_,q,r,c in cases)+'\n')
    return cases


def source_points():
    manifest = json.loads((BUILD/'base_geometry.json').read_text())
    payload = (BUILD/'base_geometry.bin').read_bytes()
    records = []
    for base in manifest['bases']:
        stream = base['streams']['vertices']
        points = [struct.unpack_from('<3h', payload, stream['offset']+i*8) for i in range(stream['count'])]
        for distance in [0, 4, 12]:
            for direction in range(4):
                angle = direction*math.pi/2
                facing = angle if distance == 0 else angle+math.pi
                cy, sy = math.cos(facing), math.sin(facing)
                # Eye 0.9 above the source flag floor. Inputs are camera-space
                # source vertices; native world-camera rotation is a later gate.
                camera = [distance*math.cos(angle), distance*math.sin(angle),
                          -.275985+.9-base['centre'][2]]
                for x,y,z in points:
                    dx, dy = x/1024-camera[0], y/1024-camera[1]
                    depth = round((dx*cy+dy*sy)*1024)
                    lateral = round((-dx*sy+dy*cy)*1024)
                    vertical = round(z-camera[2]*1024)
                    near = int(depth < 128)
                    focal = 640
                    def axis(v):
                        return (1 if v>=0 else -1)*min(32767,abs(v)*focal//depth)
                    sx, sy_out = (0,0) if near else (axis(lateral),axis(vertical))
                    records.append(struct.pack('<hhhHhhB',depth,lateral,vertical,focal,sx,sy_out,near))
    (BUILD/'source-projections.bin').write_bytes(b''.join(records))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_PROJECT_COUNT = {len(records)}\n')
    return len(records)


def world_points():
    """Independent integer reference for rotation of actual packed source points."""
    manifest = json.loads((BUILD/'base_geometry.json').read_text())
    payload = (BUILD/'base_geometry.bin').read_bytes()
    rows = []
    def add(point, camera, cosine, sine):
        delta = [p-c for p,c in zip(point,camera)]
        invalid = any(v < -32768 or v > 32767 for v in delta)
        depth = (delta[0]*cosine+delta[1]*sine)//16384
        lateral = (delta[1]*cosine-delta[0]*sine)//16384
        invalid |= any(v < -32768 or v > 32767 for v in (depth,lateral))
        near = int(depth < 128)
        def axis(value):
            return (1 if value>=0 else -1)*min(32767,abs(value)*640//depth)
        sx,sy = (0,0) if near or invalid else (axis(lateral),axis(delta[2]))
        expected = (0,0,0) if invalid else (depth,lateral,delta[2])
        rows.append(struct.pack('<8h3hB2hB',*point,*camera,cosine,sine,
                                *expected,int(invalid),sx,sy,near))
    for base in manifest['bases']:
        stream=base['streams']['vertices']
        points=[struct.unpack_from('<3h',payload,stream['offset']+i*8) for i in range(stream['count'])]
        for distance in (0,4,12):
            for direction in range(8):
                angle=direction*math.pi/4
                facing=angle if distance==0 else angle+math.pi
                cosine,sine=round(math.cos(facing)*16384),round(math.sin(facing)*16384)
                camera=(round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024),
                        round((-.275985+.9-base['centre'][2])*1024))
                # Cardinal views cover every vertex. Oblique views include
                # source vertices throughout both structures without duplicating
                # the full, already-covered cardinal geometry four more times.
                for point in points if direction%2==0 else points[::13]:
                    add(point,camera,cosine,sine)
    for point,camera,cosine,sine in [
        ((32767,0,0),(-1,0,0),16384,0),
        ((-32768,0,0),(1,0,0),16384,0),
        ((0,32767,0),(0,-1,0),16384,0),
        ((0,0,-32768),(0,0,1),16384,0),
        ((32767,32767,0),(0,0,0),11585,11585),
        ((32767,-32768,0),(0,0,0),11585,11585),
        ((-32768,0,0),(0,0,0),16384,0),
        ((128,-32768,32767),(0,0,0),16384,0),
    ]:
        add(point,camera,cosine,sine)
    (BUILD/'world-projections.bin').write_bytes(b''.join(rows))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_WORLD_COUNT = {len(rows)}\n')
    return len(rows)


def clip_edges():
    rows=[]
    def add(a,b):
        invalid = int(a[0]>=128 or b[0]<128)
        actual = a
        if not invalid:
            numerator,denominator=128-a[0],b[0]-a[0]
            actual=(128,)+tuple(x+(1 if y>=x else -1)*(abs(y-x)*numerator//denominator)
                               for x,y in zip(a[1:],b[1:]))
        rows.append(struct.pack('<6h3hB',*a,*b,*actual,invalid))
    # All endpoint sign/borrow cases, tiny near-plane gaps, exact intersections,
    # and entire signed-word spans. No source surface is replaced by this test.
    values=(-32768,-32767,-257,-256,-1,0,1,255,256,32766,32767)
    for x in values:
        for y in values:
            for d1,d2 in ((127,128),(0,1024),(-32768,32767),(-100,128)):
                add((d1,x,y),(d2,y,x))
    for a,b in [((128,1,2),(1024,3,4)),((0,1,2),(127,3,4)),
                ((-32768,3,4),(-1,5,6)),((32767,7,8),(128,9,10))]:
        add(a,b)
    rng=random.Random(128)
    for _ in range(512):
        add((rng.randrange(-32768,128),rng.randrange(-32768,32768),rng.randrange(-32768,32768)),
            (rng.randrange(128,32768),rng.randrange(-32768,32768),rng.randrange(-32768,32768)))
    (BUILD/'clip-edges.bin').write_bytes(b''.join(rows))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_CLIP_COUNT = {len(rows)}\n')
    return len(rows)


def reference_triangle(points,half,row0,colour,pixels,covered=None):
    """Pixel-centre edge tests, independent of the native scanline algorithm."""
    def edge(a,b,p):
        return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
    a,b,c=points
    area=edge(a,b,c)
    if not area:
        return
    if area<0:
        b,c=c,b
    pairs=((a,b),(b,c),(c,a))
    inclusive=[v[1]<u[1] or (v[1]==u[1] and v[0]>u[0]) for u,v in pairs]
    # Conservative integer bounds reduce test preparation work, not coverage.
    x0=max(0,min(p[0] for p in points)//16-1)
    x1=min(56,max(p[0] for p in points)//16+2)
    y0=max(0,min(p[1] for p in points)//16-1)
    y1=min(half*2,max(p[1] for p in points)//16+2)
    for y in range(y0,y1):
        for x in range(x0,x1):
            values=[edge(u,v,(x*16+8,y*16+8)) for u,v in pairs]
            if not all(value>0 or value==0 and inc for value,inc in zip(values,inclusive)):
                continue
            if covered is not None:
                bit=1<<(x%8)
                address=y*7+x//8
                if covered[address]&bit:
                    continue
                covered[address]|=bit
            tile_row=y//2 if y<half else half+half//2-1-y//2
            address=(x//2+2)*32+row0+tile_row
            shift=(x%2)*2+(y%2)*4
            pixels[address]=(pixels[address]&~(3<<shift))|(colour<<shift)


def triangles():
    cases=[]
    for points in [((0,0),(896,0),(0,640)),((8,8),(888,8),(888,632)),
                   ((-32768,-32768),(32767,0),(0,32767)),
                   ((-1200,320),(1600,-900),(1600,1300)),
                   ((8,8),(24,8),(8,24)),((8,8),(8,8),(8,8)),
                   ((-20,-20),(400,400),(900,900)),
                   ((0,8),(895,8),(895,9)),((-7,-8),(900,-7),(900,641))]:
        cases.extend(itertools.permutations(points))
    rng=random.Random(5640)
    for _ in range(96):
        cases.append(tuple((rng.randrange(-1200,2000),rng.randrange(-1000,1600)) for _ in range(3)))
    inputs,expected,masks=[],[],[]
    for points in cases:
        for half,row0 in ((20,0),(12,0),(12,12)):
            for covered_mode in (0,1):
                index=len(inputs)+1
                colour=(index//2)%4
                stage=0x60 if (index//2)%2==0 else 0x64
                inputs.append(struct.pack('<6h5B',*(v for p in points for v in p),stage,half,row0,colour,covered_mode))
                pixels=bytearray((i*37+index*17)&255 for i in range(1024))
                mask=bytearray((i*29+index*7)&255 for i in range(280))
                reference_triangle(points,half,row0,colour,pixels,mask if covered_mode else None)
                expected.append(pixels)
                masks.append(mask)
    (BUILD/'triangles.bin').write_bytes(b''.join(inputs))
    (BUILD/'triangles-expected.bin').write_bytes(b''.join(expected))
    (BUILD/'triangles-masks.bin').write_bytes(b''.join(masks))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_TRIANGLE_COUNT = {len(inputs)}\n')
    return len(inputs)


def source_triangles():
    """Host prepares views; the NES CPU does all tile-buffer rasterization.

    This gate tests whole source-derived silhouettes, not game integration or
    native traversal/projection. Near/screen clipping here uses exact fractions.
    """
    manifest=json.loads((BUILD/'base_geometry.json').read_text())
    payload=(BUILD/'base_geometry.bin').read_bytes()
    commands,frames,expected=[],[],[]
    def clip(polygon,axis,bound,greater):
        result=[]
        for a,b in zip(polygon,polygon[1:]+polygon[:1]):
            inside_a=a[axis]>=bound if greater else a[axis]<=bound
            inside_b=b[axis]>=bound if greater else b[axis]<=bound
            if inside_a:
                result.append(a)
            if inside_a!=inside_b:
                t=Fraction(bound-a[axis],b[axis]-a[axis])
                result.append(tuple(x+(y-x)*t for x,y in zip(a,b)))
        return result
    for base in manifest['bases']:
        def records(name,fmt):
            stream=base['streams'][name]
            return [struct.unpack_from(fmt,payload,stream['offset']+i*stream['stride']) for i in range(stream['count'])]
        vertices=records('vertices','<3hH')
        nodes=records('nodes','<4h4H')
        faces=records('triangles','<4H')
        for distance in (0,4,12):
            for direction in range(4):
                angle=direction*math.pi/2
                facing=angle if distance==0 else angle+math.pi
                cosine,sine=round(math.cos(facing)*16384),round(math.sin(facing)*16384)
                camera=(round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024),
                        round((-.275985+.9-base['centre'][2])*1024))
                transformed=[]
                for x,y,z,_ in vertices:
                    dx,dy=x-camera[0],y-camera[1]
                    transformed.append(((dx*cosine+dy*sine)//16384,
                                        (dy*cosine-dx*sine)//16384,z-camera[2]))
                order=[]
                def visit(index):
                    if index==65535:
                        return
                    nx,ny,nz,d,front,back,first,count=nodes[index]
                    side=nx*camera[0]+ny*camera[1]+nz*camera[2]>=d*16384
                    visit(back if side else front)
                    # Temporary geometry-only shading; source textures/lightmaps
                    # are a separate acceptance requirement, not claimed here.
                    colour=2 if nx*(-2)+ny*(-3)+nz*5>=0 else 3
                    order.extend((face,colour) for face in range(first,first+count))
                    visit(front if side else back)
                visit(base['root'])
                pixels=bytearray([85]*1024)
                first_command=len(commands)
                for face,colour in order:
                    polygon=clip([transformed[i] for i in faces[face][:3]],0,128,True)
                    polygon=[(Fraction(448)+p[1]*Fraction(640,p[0]),
                              Fraction(320)-p[2]*Fraction(640,p[0])) for p in polygon]
                    for axis,bound,greater in ((0,0,True),(0,896,False),(1,0,True),(1,640,False)):
                        polygon=clip(polygon,axis,bound,greater) if polygon else []
                    polygon=[tuple(round(v) for v in p) for p in polygon]
                    for i in range(1,len(polygon)-1):
                        points=(polygon[0],polygon[i],polygon[i+1])
                        if not ((points[1][0]-points[0][0])*(points[2][1]-points[0][1])-
                                (points[1][1]-points[0][1])*(points[2][0]-points[0][0])):
                            continue
                        command=struct.pack('<B6h4B',0,*(v for p in points for v in p),0x64,20,0,colour)
                        commands.append(bytearray(command))
                        reference_triangle(points,20,0,colour,pixels)
                if len(commands)==first_command:
                    raise ValueError('source view contains no visible surface')
                # The independent reference above paints far-to-near. The CPU
                # draws the exact reverse stream and writes only uncovered pixels.
                commands[first_command:]=reversed(commands[first_command:])
                commands[first_command][0]|=1
                commands[-1][0]|=2
                frames.append(dict(team=base['team'],distance=distance,direction=direction,
                    camera_q10=camera,first_command=first_command+1,last_command=len(commands),
                    triangles=len(commands)-first_command,scope='native CPU coverage raster; host near-to-far view preparation'))
                expected.append(pixels)
    (BUILD/'source-triangles.bin').write_bytes(b''.join(commands))
    (BUILD/'source-triangles-expected.bin').write_bytes(b''.join(expected))
    (BUILD/'source-frames.json').write_text(json.dumps(frames,indent=2)+'\n')
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_SOURCE_TRIANGLE_COUNT = {len(commands)}\n')
    return len(commands),len(frames)


def source_previews():
    import site
    sys.path.append(site.getusersitepackages())
    from PIL import Image,ImageDraw
    frames=json.loads((BUILD/'source-frames.json').read_text())
    out=ROOT/'build/previews/base-native-raster'
    out.mkdir(parents=True,exist_ok=True)
    sheet=Image.new('RGB',(4*224,6*180),(20,20,24))
    draw=ImageDraw.Draw(sheet)
    for index,frame in enumerate(frames,1):
        stage=(BUILD/f'source-view-{index}.bin').read_bytes()
        image=Image.new('RGB',(56,40))
        for y in range(40):
            for x in range(56):
                row=y//2 if y<20 else 29-y//2
                code=stage[(x//2+2)*32+row]
                colour=(code>>((x%2)*2+(y%2)*4))&3
                rgb=[(0,0,0),(80,145,190) if y<20 else (137,121,73),(179,184,184),(75,80,84)][colour]
                image.putpixel((x,y),rgb)
        image=image.resize((224,160),Image.Resampling.NEAREST)
        name=f'{frame["team"]}-d{frame["distance"]}-a{frame["direction"]}'
        image.save(out/(name+'.png'))
        sx,sy=((index-1)%4)*224,((index-1)//4)*180
        sheet.paste(image,(sx,sy))
        draw.text((sx+4,sy+162),name,fill='white')
    sheet.save(out/'contact-sheet.png')


def walks():
    manifest=json.loads((BUILD/'base_geometry.json').read_text())
    payload=(BUILD/'base_geometry.bin').read_bytes()
    inputs,orders=[],[]
    def add(header,order,carry=0):
        inputs.append(bytes(header)+struct.pack('<HB',len(order),carry))
        orders.extend(order)
    for base in manifest['bases']:
        stream=base['streams']['nodes']
        nodes=[struct.unpack_from('<4h4H',payload,stream['offset']+i*16) for i in range(stream['count'])]
        for distance in (0,4,12):
            for direction in range(4):
                angle=direction*math.pi/2
                camera=(round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024),
                        round((-.275985+.9-base['centre'][2])*1024))
                order=[]
                def visit(index):
                    if index==65535:
                        return
                    nx,ny,nz,d,front,back,first,count=nodes[index]
                    side=nx*camera[0]+ny*camera[1]+nz*camera[2]>=d*16384
                    visit(front if side else back)
                    order.extend(range(first,first+count))
                    visit(back if side else front)
                visit(base['root'])
                assert sorted(order)==list(range(base['streams']['triangles']['count']))
                header=bytearray(56)
                struct.pack_into('<3h3H',header,0,*camera,base['root'],stream['offset'],
                                 base['streams']['triangles']['offset'])
                struct.pack_into('<HH',header,50,base['streams']['triangles']['count'],stream['count'])
                add(header,order)
    header=bytearray(56)
    struct.pack_into('<H',header,6,65535)
    add(header,[])
    # Out-of-range root, and a complete record starting beyond the payload.
    struct.pack_into('<H',header,6,1)
    struct.pack_into('<HH',header,50,1,1)
    add(header,[],1)
    struct.pack_into('<HH',header,6,0,len(payload)-8)
    add(header,[],1)
    (BUILD/'walk-cases.bin').write_bytes(b''.join(inputs))
    (BUILD/'walk-expected.bin').write_bytes(b''.join(struct.pack('<H',face) for face in orders))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_WALK_COUNT = {len(inputs)}\n')
    return len(inputs),len(orders)


def copies():
    payload=(BUILD/'base_geometry.bin').read_bytes()
    manifest=json.loads((BUILD/'base_geometry.json').read_text())
    last=manifest['banks'][-1]
    cases=[]
    for ptr,bank,count in [(0xA000,35,16),(0xBFF0,35,16),(0xBFFF,35,1),
                           (0xBFFF,35,2),(0xBFF8,35,16),(0x9FFF,35,8),
                           (0xA000,34,4),(0xA000,last+1,4),(0xBFF8,35,8),
                           (0xA000,35,0),(0xA000,35,17),(0xBFF0,last,16)]:
        valid=35<=bank<=last and 1<=count<=16 and 0xA000<=ptr<0xC000 and ptr+count<=0xC000
        expected=bytearray([165]*16)
        if valid:
            offset=(bank-35)*8192+ptr-0xA000
            expected[:count]=payload[offset:offset+count].ljust(count,b'\xff')
        cases.append(struct.pack('<HBBB',ptr,bank,count,int(not valid))+expected)
    (BUILD/'copy-cases.bin').write_bytes(b''.join(cases))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_COPY_COUNT = {len(cases)}\n')
    return len(cases)


def wide_projections():
    rows=[]
    rng=random.Random(240)
    for depth in (-1,0,127,128,129,1024,32767):
        for lateral in (-32768,-1024,-1,0,1024,32767):
            for focal in (0,640,1280,5120,5121,65535):
                vertical=rng.choice((-32768,-2048,-1,0,2048,32767))
                reject=int(depth<128 or focal>5120)
                output=bytes([165]*6)
                if not reject:
                    values=[(1 if n>=0 else -1)*(abs(n)*focal//depth) for n in (lateral,vertical)]
                    output=b''.join((n&0xFFFFFF).to_bytes(3,'little') for n in values)
                rows.append(struct.pack('<hhhH',depth,lateral,vertical,focal)+output+bytes([reject]))
    (BUILD/'wide-projections.bin').write_bytes(b''.join(rows))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_WIDE_COUNT = {len(rows)}\n')
    return len(rows)


def prepared_faces():
    manifest=json.loads((BUILD/'base_geometry.json').read_text())
    payload=(BUILD/'base_geometry.bin').read_bytes()
    rows=[]
    def add(header,face,clear,vertices,faces):
        expected=bytes(41)
        invalid=face>=len(faces) or struct.unpack_from('<H',header,42)[0]>5120
        if not invalid:
            camera=struct.unpack_from('<3h',header)
            cosine=struct.unpack_from('<h',header,12)[0]
            sine=struct.unpack_from('<h',header,38)[0]
            focal=struct.unpack_from('<H',header,42)[0]
            vertex_count=struct.unpack_from('<H',header,60)[0]
            vertex_stream=struct.unpack_from('<H',header,58)[0]
            camera_points,screens,flags=[],[],[]
            for vertex in faces[face][:3]:
                if vertex>=vertex_count or vertex_stream+vertex*8+8>len(payload):
                    invalid=True
                    break
                point=vertices[vertex][:3]
                dx,dy,dz=(p-c for p,c in zip(point,camera))
                depth=(dx*cosine+dy*sine)//16384
                lateral=(dy*cosine-dx*sine)//16384
                if any(n< -32768 or n>32767 for n in (dx,dy,dz,depth,lateral)):
                    invalid=True
                    break
                near=int(depth<128)
                camera_points.append(struct.pack('<3h',depth,lateral,dz))
                values=(0,0) if near else tuple((1 if n>=0 else -1)*(abs(n)*focal//depth) for n in (lateral,dz))
                screens.append(b''.join((n&0xFFFFFF).to_bytes(3,'little') for n in values))
                flags.append(near)
            if not invalid:
                expected=b''.join(camera_points+screens)+bytes(flags)+struct.pack('<H',faces[face][3])
        rows.append(bytes(header)+struct.pack('<HBB',face,clear,int(invalid))+expected)
    for base in manifest['bases']:
        stream=base['streams']['vertices']
        vertices=[struct.unpack_from('<3hH',payload,stream['offset']+i*8) for i in range(stream['count'])]
        fs=base['streams']['triangles']
        faces=[struct.unpack_from('<4H',payload,fs['offset']+i*8) for i in range(fs['count'])]
        for distance in (0,4,12):
            for direction in range(8):
                angle=direction*math.pi/4
                facing=angle if distance==0 else angle+math.pi
                header=bytearray(64)
                camera=(round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024),
                        round((-.275985+.9-base['centre'][2])*1024))
                struct.pack_into('<3h',header,0,*camera)
                struct.pack_into('<h',header,12,round(math.cos(facing)*16384))
                struct.pack_into('<h',header,38,round(math.sin(facing)*16384))
                struct.pack_into('<H',header,42,(640,1280,5120)[direction%3])
                struct.pack_into('<H',header,10,fs['offset'])
                struct.pack_into('<H',header,50,len(faces))
                struct.pack_into('<HH',header,58,stream['offset'],len(vertices))
                selected=list(range(len(faces))) if distance==4 and direction==0 else list(range(0,len(faces),max(1,len(faces)//24)))
                selected+=selected[-3:]*2
                for index,face in enumerate(selected):
                    add(header,face,int(index==0),vertices,faces)
        # Fail before reading an invalid face, invalid vertex/count, or bad stream.
        for face in (len(faces),65535):
            add(header,face,1,vertices,faces)
        bad=bytearray(header);struct.pack_into('<H',bad,60,0)
        add(bad,0,1,vertices,faces)
        bad=bytearray(header);struct.pack_into('<H',bad,58,len(payload)-4)
        add(bad,0,1,vertices,faces)
        bad=bytearray(header);struct.pack_into('<H',bad,42,5121)
        add(bad,0,1,vertices,faces)
        bad=bytearray(header)
        cx=-32768 if max(vertices[i][0] for i in faces[0][:3])>=0 else 32767
        struct.pack_into('<h',bad,0,cx)
        add(bad,0,1,vertices,faces)
    assert all(len(row)==109 for row in rows)
    (BUILD/'prepared-faces.bin').write_bytes(b''.join(rows))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_PREPARE_COUNT = {len(rows)}\n')
    return len(rows)


def integrated_walks():
    manifest=json.loads((BUILD/'base_geometry.json').read_text())
    payload=(BUILD/'base_geometry.bin').read_bytes()
    inputs,expected=[],[]
    for base in manifest['bases']:
        def records(name,fmt):
            stream=base['streams'][name]
            return [struct.unpack_from(fmt,payload,stream['offset']+i*stream['stride']) for i in range(stream['count'])]
        vertices=records('vertices','<3hH')
        faces=records('triangles','<4H')
        nodes=records('nodes','<4h4H')
        for distance in (0,4,12):
            for direction in range(4):
                angle=direction*math.pi/2
                facing=angle if distance==0 else angle+math.pi
                camera=(round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024),
                        round((-.275985+.9-base['centre'][2])*1024))
                cosine,sine=round(math.cos(facing)*16384),round(math.sin(facing)*16384)
                header=bytearray(128)
                header[64:]=bytes([165]*64)
                struct.pack_into('<3h3H',header,0,*camera,base['root'],base['streams']['nodes']['offset'],base['streams']['triangles']['offset'])
                struct.pack_into('<h',header,12,cosine)
                struct.pack_into('<h',header,38,sine)
                struct.pack_into('<H',header,42,640)
                struct.pack_into('<HH',header,50,len(faces),len(nodes))
                struct.pack_into('<HH',header,58,base['streams']['vertices']['offset'],len(vertices))
                header[127]=1
                inputs.append(header+struct.pack('<H',len(faces)))
                order=[]
                def visit(index):
                    if index==65535:
                        return
                    nx,ny,nz,d,front,back,first,count=nodes[index]
                    side=nx*camera[0]+ny*camera[1]+nz*camera[2]>=d*16384
                    visit(front if side else back)
                    order.extend(range(first,first+count))
                    visit(back if side else front)
                visit(base['root'])
                for face in order:
                    cameras,screens,flags=[],[],[]
                    for vertex in faces[face][:3]:
                        dx,dy,dz=(p-c for p,c in zip(vertices[vertex][:3],camera))
                        depth=(dx*cosine+dy*sine)//16384
                        lateral=(dy*cosine-dx*sine)//16384
                        assert all(-32768<=n<=32767 for n in (dx,dy,dz,depth,lateral))
                        near=int(depth<128)
                        cameras.append(struct.pack('<3h',depth,lateral,dz))
                        values=(0,0) if near else tuple((1 if n>=0 else -1)*(abs(n)*640//depth) for n in (lateral,dz))
                        screens.append(b''.join((n&0xFFFFFF).to_bytes(3,'little') for n in values))
                        flags.append(near)
                    expected.append(struct.pack('<H',face)+b''.join(cameras+screens)+bytes(flags)+struct.pack('<H',faces[face][3]))
    (BUILD/'integrated-walks.bin').write_bytes(b''.join(inputs))
    (BUILD/'integrated-expected.bin').write_bytes(b''.join(expected))
    with (BUILD/'base_fixtures.inc').open('a') as output:
        output.write(f'BASE_INTEGRATED_COUNT = {len(inputs)}\n')
    return len(inputs),len(expected)


def main():
    subprocess.run([sys.executable, '-I', str(ROOT/'tools/assets/pack_base_geometry.py'),
                    '--output', str(BUILD)], check=True)
    cases = fixtures()
    point_count = source_points()
    world_count = world_points()
    clip_count = clip_edges()
    triangle_count = triangles()
    source_count,source_frames = source_triangles()
    walk_count,walk_faces=walks()
    copy_count=copies()
    wide_count=wide_projections()
    prepare_count=prepared_faces()
    integrated_count,integrated_faces=integrated_walks()
    subprocess.run([sys.executable, str(ROOT/'tools/build.py'), '--base-test'], check=True)
    runtime = ROOT/'tools-local/mesen-base-runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime/path.name).exists():
            shutil.copy2(path, runtime/path.name)
    config = json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    (runtime/'settings.json').write_text(json.dumps(config), encoding='utf-8')
    debug = (BUILD/'haloce.dbg').read_text()
    names = ['base_test', 'base_test_done', 'base_stream_value', 'base_math_value',
             'base_invalid_value', 'base_invalid_window', 'base_get8', 'base_project_case', 'base_project_value',
             'base_world_case', 'base_world_value', 'base_clip_case', 'base_clip_value', 'base_math_case',
             'base_triangle_case', 'base_triangle_value', 'base_source_case', 'base_source_value',
             'base_walk_case', 'base_walk_value', 'base_walk_emit', 'base_fixed_restored',
             'base_copy_case', 'base_copy_value', 'base_wide_case', 'base_wide_value',
             'base_prepare_case', 'base_prepare_value', 'base_prepare_miss', 'base_integrated_case',
             'base_integrated_value', 'base_walk_prepared']
    syms = {}
    for name in names:
        match = re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('missing runtime test symbol '+name)
        syms[name] = int(match[1],16)
    rom = BUILD/'haloce_bases.nes'
    manifest = json.loads(rom.with_suffix('.build.json').read_text())
    if (manifest['rom_sha256'] != hashlib.sha256(rom.read_bytes()).hexdigest()
            or manifest['debug_sha256'] != hashlib.sha256((BUILD/'haloce.dbg').read_bytes()).hexdigest()):
        raise RuntimeError('runtime test ROM/debug mismatch')
    env = dict(os.environ, BASE_OUT=BUILD.as_posix(), BASE_ROM=rom.as_posix(),
               BASE_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()))
    (BUILD/'runtime-check.json').unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'), '--testRunner',
        (ROOT/'tools/test_base_runtime.lua').as_posix(), rom.as_posix(), '--timeout=180'],
        env=env, check=True, timeout=210)
    result = json.loads((BUILD/'runtime-check.json').read_text())
    result.update(rom_sha256=manifest['rom_sha256'],debug_sha256=manifest['debug_sha256'],
        geometry_sha256=hashlib.sha256((BUILD/'base_geometry.bin').read_bytes()).hexdigest())
    (BUILD/'runtime-check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
    assert result['geometry_bytes'] == len((BUILD/'base_geometry.bin').read_bytes())
    assert result['math_cases'] == len(cases)
    assert result['invalid_cases'] == 2
    assert result['source_points'] == point_count
    assert result['world_points'] == world_count
    assert result['clip_edges'] == clip_count
    assert result['triangles'] == triangle_count
    assert result['source_triangles'] == source_count
    assert result['source_frames'] == source_frames
    assert result['walk_cases'] == walk_count and result['walk_faces'] == walk_faces
    assert result['copy_cases'] == copy_count
    assert result['wide_cases'] == wide_count and result['prepared_faces'] == prepare_count
    assert result['prepare_misses']>0 and result['prepare_misses']<prepare_count*3
    assert result['integrated_cases']==integrated_count and result['integrated_faces']==integrated_faces
    assert result['nmis'] > 0 and result['dmc_frames'] > 0
    assert result['failures'] == 0
    source_previews()


if __name__ == '__main__':
    main()
