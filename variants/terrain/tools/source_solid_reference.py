"""Independent continuous-segment oracle over the complete local source slabs."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import json,math
from test_terrain_game import load_structures

ROOT=Path(__file__).resolve().parents[1]

class SourceSolids:
    def __init__(self,build):
        self.metadata=json.loads((build/'terrain-game-source.json').read_text())
        self.structures=load_structures(build,self.metadata['structures'])
        name=self.metadata['map']
        self.source=ROOT/('build/terrain-walk' if name=='bloodgulch' else 'build/terrain-walk-'+name)
        self.fields=b''.join((self.source/f'field-{i}.bin').read_bytes() for i in range(4))

    def intervals(self,x,y):
        if not(0<=x<16384 and 0<=y<16384):return [(0,256)]
        for base,columns in self.structures:
            ox,oy=base['quarter_field_origin'];cx,cy=x//32-ox,y//32-oy
            if 0<=cx<base['size'][0] and 0<=cy<base['size'][1]:
                spans=columns[cy][cx]
                if spans:return [(s[0],s[1]) for s in spans]
                break
        h=self.fields[((y//128)*128+x//128)*2]
        return [(0,256 if h==255 else h)]

    def occupied(self,x,y,z):
        return int(any(lo<=z<hi for lo,hi in self.intervals(x,y)))

    def sight(self,a,b):
        eye=self.metadata['eye_height']
        return self.segment((*a[:2],a[2]+eye),(*b[:2],b[2]+eye))

    def segment(self,a,b):
        # Partition the actual segment at source column planes, then intersect
        # its continuous height range with each owned [lo,hi) solid interval.
        za,zb=a[2],b[2];times={0.,1.}
        for start,end in zip(a[:2],b[:2]):
            if start==end:continue
            for boundary in range((min(start,end)//32+1)*32,max(start,end)+1,32):
                t=(boundary-start)/(end-start)
                if 0<t<1:times.add(t)
        times=sorted(times)
        for left,right in zip(times,times[1:]):
            middle=(left+right)/2
            x=math.floor(a[0]+(b[0]-a[0])*middle);y=math.floor(a[1]+(b[1]-a[1])*middle)
            zl=za+(zb-za)*left;zr=za+(zb-za)*right
            for lo,hi in self.intervals(x,y):
                if (lo<=zl<hi if zl==zr else max(zl,zr)>lo and min(zl,zr)<hi):return 1
        return 0
