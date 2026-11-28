"""Source-surface symmetry diagnostics + Classic world-camera contract (not ROM proof).

Preserve original residuals, pivots, flags, tessellation and lighting. BC fitting
is diagnostic: a failed fit is not an asymmetry proof. Native remains untested.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import json
import math
import site
sys.path.append(site.getusersitepackages())
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'tools/assets'))
from visual_source import Scene
from base_visual_profiles import source_structures
from test_base_art_readability import check_layout, digest_parts, ray_depth
from test_base_lod import world_pose


def triangles(structure):
    return np.concatenate([p['xyz'][p['tris']] for p in structure['parts']])


def surface_samples(tris, count=768):
    # Deterministic area-weighted samples, independent of vertex/triangle counts.
    areas = np.linalg.norm(np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0]),axis=1)/2
    index = np.searchsorted(np.cumsum(areas),(np.arange(count)+.5)*areas.sum()/count)
    u = np.sqrt((np.arange(count)*.618033988749895+.5)%1)
    v = (np.arange(count)*.414213562373095+.5)%1
    weights = np.stack((1-u,u*(1-v),u*v),axis=1)
    return (tris[index]*weights[:,:,None]).sum(1)


def nearest_surface(points, tris):
    """Exact point-to-triangle projections, not nearest-tessellation-vertex errors."""
    output = []
    a,b,c = tris[:,0],tris[:,1],tris[:,2]
    ab,ac = b-a,c-a
    normals = np.cross(ab,ac)
    n2 = (normals*normals).sum(1)
    for start in range(0,len(points),64):
        p = points[start:start+64,None,:]
        plane = p-(((p-a)*normals).sum(2)/np.maximum(n2,1e-30))[...,None]*normals
        delta = plane-a
        aa,bb,cc = (ab*ab).sum(1),(ab*ac).sum(1),(ac*ac).sum(1)
        da,dc = (delta*ab).sum(2),(delta*ac).sum(2)
        denom = np.maximum(aa*cc-bb*bb,1e-30)
        u,v = (da*cc-dc*bb)/denom,(dc*aa-da*bb)/denom
        inside = (u>=0)&(v>=0)&(u+v<=1)&(n2>1e-20)
        candidates = [plane]
        for x,y in ((a,b),(b,c),(c,a)):
            edge = y-x
            t = np.clip(((p-x)*edge).sum(2)/np.maximum((edge*edge).sum(1),1e-30),0,1)
            candidates.append(x+t[...,None]*edge)
        candidates = np.stack(candidates,axis=2)
        distances = ((candidates-p[:,:,None,:])**2).sum(3)
        distances[:,:,0] = np.where(inside,distances[:,:,0],np.inf)
        flat = distances.reshape(len(p),-1).argmin(1)
        output.extend(candidates.reshape(len(p),-1,3)[np.arange(len(p)),flat])
    return np.array(output)


def fit_bc(structures):
    """Rigid XY fit initialized at half-turn; no scale/shear or source mutation."""
    blue,red = map(triangles,structures)
    a,b = surface_samples(blue),surface_samples(red)
    rotation = -np.eye(2)
    shift = (red.reshape(-1,3).min(0)+red.reshape(-1,3).max(0))/2
    centre = (blue.reshape(-1,3).min(0)+blue.reshape(-1,3).max(0))/2
    shift[:2] -= centre[:2]@rotation.T; shift[2] -= centre[2]
    for _ in range(12):
        transformed = a.copy(); transformed[:,:2] = a[:,:2]@rotation.T; transformed += shift
        target = nearest_surface(transformed,red)
        ac,bc = a[:,:2].mean(0),target[:,:2].mean(0)
        u,_,vt = np.linalg.svd((a[:,:2]-ac).T@(target[:,:2]-bc))
        row_rotation = u@vt
        if np.linalg.det(row_rotation)<0:
            u[:,-1] *= -1; row_rotation = u@vt
        rotation = row_rotation.T
        shift[:2] = bc-ac@row_rotation
        shift[2] = np.median(target[:,2]-a[:,2])
    transformed = a.copy(); transformed[:,:2] = a[:,:2]@rotation.T; transformed += shift
    inv = b-shift; inv[:,:2] = inv[:,:2]@rotation
    errors = np.concatenate((np.linalg.norm(transformed-nearest_surface(transformed,red),axis=1),
                             np.linalg.norm(inv-nearest_surface(inv,blue),axis=1)))
    # Explicit source-unit criterion, not a post-hoc relaxed visual pixel bound.
    tolerance = .02
    # Probe roof, external envelope and entrance-height recesses using independent rays.
    envelope = []
    for z in (.35,1.,2.,2.85):
        for direction in range(32):
            angle = direction*2*math.pi/32
            camera = centre+np.array([14*math.cos(angle),14*math.sin(angle),0.]); camera[2]=z
            ray = np.array([-math.cos(angle),-math.sin(angle),0.])
            paired = camera.copy(); paired[:2] = camera[:2]@rotation.T; paired += shift
            paired_ray = ray.copy(); paired_ray[:2] = ray[:2]@rotation.T
            x,y = ray_depth(structures[0]['parts'],camera,ray),ray_depth(structures[1]['parts'],paired,paired_ray)
            envelope.append(abs(x-y) if np.isfinite(x) and np.isfinite(y) else (0. if x==y else None))
    finite = [v for v in envelope if v is not None]
    return dict(status='unverified; sampled rigid fit is not a physical-symmetry proof',
        rotation_xy=rotation.tolist(),translation=shift.tolist(),tolerance_source_units=tolerance,
        area_samples_per_side=len(a),bidirectional_surface_error_max=float(errors.max()),
        bidirectional_surface_error_p95=float(np.percentile(errors,95)),
        fraction_within_tolerance=float((errors<=tolerance).mean()),
        envelope_rays=len(envelope),envelope_hit_mismatches=envelope.count(None),
        envelope_depth_error_max=max(finite),
        sampled_fit_within_tolerance=bool(errors.max()<=tolerance and None not in envelope and max(finite)<=tolerance),
        limits='Local ICP may find a local minimum. Recess/roof probes sample rather than exhaust surfaces; no mesh edits or asymmetry conclusion.')


def classic_contract(structures):
    path = ROOT/'build/base-lod-architectural-v2-fit-game/base_geometry.json'
    if not path.exists():
        return dict(status='not run; explicit candidate packed manifest missing')
    packed = json.loads(path.read_text())
    assert packed['capture_style']=='architectural'
    cell = packed['grid_frame']['cell']; x0,y0 = packed['grid_frame']['origin']
    def grid(p):
        return [round((p[0]-x0)/cell*256),round((y0-p[1])/cell*256)]
    for s,b in zip(structures,packed['bases']):
        assert grid(s['anchor'])==b['grid_q8']
    matrix = np.diag([-1.,-1.,1.]); shift = np.array([135.67621994018555,-238.63236236572266,0.])
    cases = 0; max_direction_step_error = 0
    # Actual source transformed cameras, not reflecting screenshot pixels or team colours.
    for distance in (8.,12.,24.):
        for d in range(32):
            angle = d*2*math.pi/32
            a = structures[0]['centre']+np.array([distance*math.cos(angle),distance*math.sin(angle),0.])
            b = matrix@a+shift
            poses = []
            for team,p,yaw in ((0,a,(128-d*8)&255),(1,b,(-d*8)&255)):
                gx,gy = grid(p)
                pose = world_pose((team,gx,gy,yaw,0,0),packed['bases'])
                assert pose is not None
                # Direction is the source camera azimuth: grid Y must flip exactly once.
                expected = (d+team*16)%32
                error = abs((pose[4]-expected+16)%32-16)
                assert error<=1  # real flag residual retained; never snap it away
                max_direction_step_error = max(max_direction_step_error,error)
                assert pose[6]==team*96+pose[5]*32+pose[4]
                poses.append(pose)
            residual = structures[1]['anchor']-(matrix@structures[0]['anchor']+shift)
            q8_bound = math.ceil(np.linalg.norm(residual[:2])/cell*256)+4
            assert poses[0][0]>0 and poses[1][0]>0, 'yaw half-turn points away from base'
            assert abs(poses[0][0]-poses[1][0])<=q8_bound
            assert abs(poses[0][1]-poses[1][1])<=q8_bound
            cases += 1
    return dict(status='host contract checked against existing Classic coordinate reference, NOT executed 6502 proof',
        paired_world_camera_cases=cases,max_direction_step_error=max_direction_step_error,
        native_consumer='outstanding; must independently consume transform, source pivots/anchors and yaw half-turn')


def main():
    reports = {}
    for name in ('bloodgulch','beavercreek'):
        scene = Scene(name); before = digest_parts(scene.parts)
        _,structures = source_structures(scene)
        report = dict(source_sha256=scene.input_sha256,
            source_geometry_sha256=[s['source_geometry_sha256'] for s in structures])
        if name=='bloodgulch':
            report['source_halfturn'] = check_layout(name,structures)
            report['classic_coordinate_contract'] = classic_contract(structures)
        else:
            report['surface_fit'] = fit_bc(structures)
        assert digest_parts(scene.parts)==before
        scene.verify_input(); reports[name]=report
    out = ROOT/'build/previews/base-symmetry'; out.mkdir(parents=True,exist_ok=True)
    (out/'checks.json').write_text(json.dumps(reports,indent=2)+'\n')
    print(json.dumps(reports))
    print('Source checks only. Both-ROM symmetry acceptance NOT established.')


if __name__=='__main__':
    main()
