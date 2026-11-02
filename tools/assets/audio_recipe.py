"""Encode non-musical source cues for concurrent pulse/noise playback.

The menu soundtrack always uses the separate whole-waveform DMC transport.
These hardware-limited effects follow source amplitude and measured waveform
period in real time; they do not accept notes, melodies, cached banks or songs.
"""
import hashlib
import json
from pathlib import Path
import wave
import sys, site
if site.getusersitepackages() not in sys.path:sys.path.append(site.getusersitepackages())
import numpy as np

MISSING_CAPABILITY = 'missing-source-capability: fresh extraction receipt and source waveforms are required'
CUES = [
 ('SFX_NAV','ui-nav',0,2),('SFX_CONFIRM','ui-confirm',0,3),('SFX_BACK','ui-back',0,3),
 ('SFX_SHIELD_CHARGE','shield-charge',0,5),('SFX_SHIELD_DEPLETED','shield-depleted',3,6),
 ('SFX_SHIELD_LOW','shield-low',0,4),('SFX_PICKUP','pickup-ammo',0,3),
 ('SFX_FOOTSTEP','footstep',3,1),('SFX_LAND','land',3,2),('SFX_LAND_THUD','land',3,2),
 ('SFX_EMPTY','ar-dryfire',3,2),('SFX_RELOAD','ar-reload',3,3),
 ('SFX_COUNTDOWN','countdown',0,3),('SFX_COUNTDOWN_END','countdown-end',0,4),
 ('SFX_SHIELD_HIT','shield-hit',3,5),('SFX_WEAPON_READY','pistol-ready',3,3),
 ('SFX_WEAPON_VENT','plasma-pistol-vent',3,4),('SFX_CHARGE_HOLD','plasma-charge-start',0,3)]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_wave(root,label):
    manifest=root/'private/audio-src/manifest.json'
    if not manifest.is_file() or manifest.stat().st_size>1<<20:raise ValueError(MISSING_CAPABILITY)
    rows=json.loads(manifest.read_text())['sounds']
    matches=[r for r in rows if r['label']==label]
    if len(matches)!=1:raise ValueError('Missing or duplicate source sound '+label)
    row=matches[0];path=root/'private/audio-src'/(label+'.wav')
    if sha(path)!=row['sha256']:raise ValueError('Source PCM changed: '+label)
    source=Path(__import__('os').environ['HALO_NES_XBOX_MAPS'])/row['source']
    if source.name!=row['source'] or sha(source)!=row['source_sha256']:
        raise ValueError('Source cache changed: '+label)
    return row

def require_source_audio(root=None):
    root=root or Path(__file__).resolve().parents[2]
    for label in sorted({r[1] for r in CUES}):verify_wave(root,label)
    return True

def load_songs(path):
    raise ValueError('missing-source-capability: note-song inputs are unsupported; source waveform music is required')

def _records(x,sr,channel,step):
    cpu=1789772.727;fps=60.0988
    peak=max(float(np.max(np.abs(x))),1.0)
    records=[]
    for first in range(0,int(np.ceil(len(x)*fps/sr)),step):
        a=int(first*sr/fps);b=min(len(x),int((first+step)*sr/fps))
        frame=x[a:b]
        if not len(frame):continue
        volume=min(15,int(round(15*np.sqrt(np.mean(frame*frame))/peak*2)))
        # Direct, continuous waveform period measurement for effects only.
        # No FFT, scale/note fitting or song construction is performed.
        window=x[max(0,a-sr//100):min(len(x),b+sr//100)]
        edges=np.flatnonzero((window[:-1]<=0)&(window[1:]>0))
        period=float(np.median(np.diff(edges))) if len(edges)>1 else len(frame)
        hz=sr/max(period,1)
        if channel==3:
            periods=np.array([4,8,16,32,64,96,128,160,202,254,380,508,762,1016,2034,4068])
            lo=int(np.argmin(np.abs(cpu/periods-hz)));hi=0
            reg=0x30|volume
        else:
            timer=max(8,min(2047,int(round(cpu/(16*hz)-1))))
            lo=timer&255;hi=(timer>>8)|0xF8;reg=0x70|volume
        frames=min(step,int(np.ceil(len(x)*fps/sr))-first)
        rec=(frames,reg,lo,hi)
        if records and records[-1][1:]==rec[1:] and records[-1][0]+frames<=255:
            records[-1]=(records[-1][0]+frames,*rec[1:])
        else:records.append(rec)
    return records

def sfx_list(root):
    decoded={};provenance={}
    for _,label,_,_ in CUES:
        if label in decoded:continue
        provenance[label]=verify_wave(root,label)
        with wave.open(str(root/'private/audio-src'/(label+'.wav'))) as w:
            if w.getnchannels()!=1 or w.getsampwidth()!=2 or not 0<w.getnframes()<=w.getframerate()*20:
                raise ValueError('Unsupported source cue PCM')
            decoded[label]=(np.frombuffer(w.readframes(w.getnframes()),'<i2').astype(float),w.getframerate())
            if not np.any(decoded[label][0]):raise ValueError('Source cue contains no audible PCM')
    # Bounded fixed-space register streams; preserve entire source duration.
    # Temporal precision is reported, never represented as exact PCM playback.
    for step in (1,2,4,8,16,32,64):
        result=[(name,ch,prio,_records(*decoded[label],ch,step),False) for name,label,ch,prio in CUES]
        if sum(4*len(r[3])+1 for r in result)<=1536:break
    else:raise ValueError('Source cue register streams exceed fixed-code space')
    receipt=[]
    for row,(_,label,_,_) in zip(result,CUES):
        receipt.append(dict(name=row[0],source=label,source_pcm_sha256=provenance[label]['sha256'],
            source_sha256=provenance[label]['source_sha256'],tag=provenance[label]['tag'],
            frames=sum(r[0] for r in row[3]),quantum_frames=step,records=len(row[3]),
            register_stream_sha256=hashlib.sha256(bytes(v for rec in row[3] for v in rec)+b'\x00').hexdigest(),
            approximation='source envelope and raw waveform period on pulse/noise; not lossless PCM'))
    return result,receipt
