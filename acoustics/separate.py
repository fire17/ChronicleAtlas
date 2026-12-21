"""Optional, ephemeral two-voice separation with an independent context consistency check.

A two-output net always supplies two channels. It cannot determine the number of
speakers. No isolated waveform or token is treated as original evidence.
"""
from __future__ import annotations
import hashlib
from dataclasses import dataclass
import numpy as np

REVISION="291614c7539242b840e9662f18f8b2d551255461"
NAME="mossformer2_ss_16k.onnx"
URL=f"https://huggingface.co/iazShadow/mossformer2-ss-16k-onnx/resolve/{REVISION}/{NAME}"
SIZE=228294331
SHA256="4eee2e8b4bbff1f2af598755a9743b177f5852743abf3b7c0e807948df59e7ff"


# Runner-only comparisons. Both smaller exports are CC-BY-SA-4.0.
MODELS={
    "moss": (NAME,URL,SIZE,SHA256),
    "clean": ("convtasnet_16k.onnx",
        "https://huggingface.co/welcomyou/convtasnet-libri2mix-16k-onnx/resolve/"
        "da50e0fa7789356790994bc898290134fef5d42d/convtasnet_16k.onnx",
        20154131,"22185d8e13bf5251c0eeab09e52099ac76c063cd9a5e5df1f5c242f535f6f151"),
    "noisy": ("convtasnet_sepnoisy_16k.onnx",
        "https://huggingface.co/iamdgarcia/ConvTasNet_Libri2Mix_sepnoisy_16k-onnx/resolve/"
        "da34e6715813c8825f2b238977b35ebdf21e3c7e/convtasnet_sepnoisy_16k.onnx",
        20166704,"3fa85c7bb2537ced4bb7acb2ea91255c7d6b222fd3d0fae5088e8a3999a963fd"),
}


def normalized(x):
    x=np.asarray(x,dtype="float32")
    centered=x-x.mean(axis=-1,keepdims=True)
    return centered/np.maximum(1.e-9,np.linalg.norm(centered,axis=-1,keepdims=True))


def consistency(left,right):
    """Find a permutation only. Retain opposite-polarity ambiguity in the signed match score."""
    table=normalized(left)@normalized(right).T
    if table.shape!=(2,2):
        raise ValueError("Expected two aligned pairs")
    if np.trace(abs(table[:,::-1]))>np.trace(abs(table)):
        return [1,0],table[:,::-1].diagonal().copy()
    return [0,1],table.diagonal().copy()


def calibrate(mix,separated):
    """Remove sign and scale ambiguity by projection on the observed mixture.

    Fit two disjoint sets of 100 ms blocks and refuse inconsistent coefficients.
    This never accesses the clean target signals.
    """
    x=np.asarray(mix,dtype=np.float32)
    pair=np.asarray(separated,dtype=np.float32)
    if x.ndim!=1 or pair.shape!=(2,len(x)) or len(x)<8000:
        raise ValueError("Expected a mono recording with two matching channels")
    count=len(x)//3200
    weights=[]
    for i in (0,1):
        sig=pair[:,:count*3200].reshape(2,count,2,1600)[:,:,i,:].reshape(2,-1)
        target=x[:count*3200].reshape(count,2,1600)[:,i,:].reshape(-1)
        gram=sig@sig.T
        if np.linalg.det(gram)<=1e-7*np.trace(gram)**2:
            return np.zeros_like(pair)
        weights.append(np.linalg.solve(gram,sig@target))
    a,b=weights
    if (a*b<=0).any() or (np.abs(a-b)>.45*np.maximum(abs(a),abs(b))).any():
        return np.zeros_like(pair)
    return pair*((a+b)*.5)[:,None]


@dataclass
class Split:
    a:np.ndarray
    b:np.ndarray
    stability:np.ndarray
    cross:float
    relative_level:float
    residual:float

    def usable(self):
        return (min(self.stability)>.8 and abs(self.cross)<.22 and
                self.relative_level>.115 and self.residual<.55)


class Separator:
    def __init__(self,blob,threads=1,*,model="moss"):
        import onnxruntime as rt
        _,_,size,sha=MODELS[model]
        self.calibrated=model in ("clean","moss")
        self.input="mix" if model=="moss" else "mixture"
        if not isinstance(blob,bytes) or len(blob)!=size or hashlib.sha256(blob).hexdigest()!=sha:
            raise ValueError("Unexpected model")
        options=rt.SessionOptions()
        options.intra_op_num_threads=max(1,min(threads,6))
        options.inter_op_num_threads=1
        options.enable_mem_pattern=False
        options.enable_cpu_mem_arena=False
        options.add_session_config_entry("session.intra_op.allow_spinning","0")
        self.net=rt.InferenceSession(blob,options,providers=["CPUExecutionProvider"])
        if [v.name for v in self.net.get_inputs()]!=[self.input] or len(self.net.get_outputs())!=1:
            raise ValueError("Unexpected model interface")

    def separate(self,mix,*,left=0,right=0):
        mix=np.asarray(mix,dtype=np.float32)
        if mix.ndim!=1 or not np.isfinite(mix).all() or not 8000<=len(mix)<=16_000*12:
            raise ValueError("Expected between 0.5 and 12 seconds of mono 16 kHz PCM")
        if not 0<=left<=16000 or not 0<=right<=16000:
            raise ValueError("Invalid padding")
        tail=right+(-(len(mix)+left+right-8))%2048
        gain=min(30.,.90/max(1e-6,float(np.max(abs(mix)))))
        x=np.pad(mix*gain,(left,tail))[None,:]
        raw=self.net.run(None,{self.input:x})[0]
        if raw.shape!=(1,2,x.shape[-1]) or not np.isfinite(raw).all():
            raise ValueError("Invalid separation output")
        pair=raw[0,:,left:left+len(mix)].copy()/gain
        return calibrate(mix,pair) if self.calibrated else pair

    def compare(self,mix):
        """Test stability to a sub-frame shift with different surrounding silence."""
        mix=np.asarray(mix,dtype=np.float32)
        a=self.separate(mix)
        b=self.separate(mix,left=2843,right=1935)
        order,stability=consistency(a,b)
        b=b[order]
        rms=np.sqrt(np.mean(a*a,axis=1))
        cross=float(np.prod(normalized(a),axis=0).sum())
        relative=float(rms.min()/max(1e-7,float(rms.max())))
        residual=float(np.linalg.norm(a.sum(0)-mix)/max(1e-7,float(np.linalg.norm(mix))))
        return Split(a,b,stability,cross,relative,residual)


def assign(profiles,speech,*,minimum=.43,margin=.105):
    """Require matching open-set nearest neighbors for two encoders and two passes.

    profiles has one array per encoder, with a row per enrolled voice. speech
    has the same encoders, each with [view, channel, dimension]. Unit vectors
    only. A channel may remain unassigned even when the opposite one is known.
    """
    if len(profiles)!=len(speech) or len(profiles)<2:
        raise ValueError("Expected matching independent encoders")
    decisions=[[],[]]
    for a,b in zip(profiles,speech):
        x,y=np.asarray(a),np.asarray(b)
        if (x.ndim!=2 or len(x)<2 or y.shape!=(2,2,x.shape[1]) or
            not all(np.isfinite(v).all() and np.allclose(np.linalg.norm(v,axis=-1),1,atol=.002) for v in (x,y))):
            raise ValueError("Invalid voiceprint dimensions or norm")
        table=y@x.T
        for ch in range(2):
            for scores in table[:,ch]:
                i,j=np.argsort(-scores)[:2]
                decisions[ch].append(int(i) if scores[i]>=minimum and scores[i]-scores[j]>=margin else -1)
    out=[v[0] if len(set(v))==1 else -1 for v in decisions]
    return [-1,-1] if out[0]==out[1] else out
