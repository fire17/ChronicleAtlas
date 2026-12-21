"""Do two sets of distinct harmonics each persist across bands and phase advances?

These are acoustic descriptors, never identities. Use the existing transform.
Two previous frames suffice. A packet boundary must not reset phase history.
"""
import numpy as np
from .harmonics import DIFF,FREQ,_dot

# Avoid claiming evidence from a bin which both candidate fundamentals predict.
NEAR=np.maximum(0.,1.-(DIFF/23.)**2)
SUB=np.array([100.,440.,900.,1700.,3100.],np.float32)
MASK=((FREQ[:,None]>=SUB[:-1]) & (FREQ[:,None]<SUB[1:])).astype(np.float32)


class Persistence:
    dims=22

    def __init__(self,*,phase=True):
        self.dims=22 if phase else 12
        self.phase=phase
        self.previous=np.zeros((2,len(FREQ)),dtype=np.complex64)

    def __call__(self,spec,weights,first,second):
        a,b=NEAR[first],NEAR[second]
        primary=weights*a*(1.-b)
        alternate=weights*b*(1.-a)
        u,v=primary@MASK,alternate@MASK
        values=[u,v,np.column_stack([u.sum(1),v.sum(1),np.minimum(u,v).sum(1),
                                    (weights*a*b).sum(1)])]
        if self.phase:
            # Zero angular acceleration gives a positive real product even
            # when a sinusoid falls between FFT bins. Reduce support if either
            # adjacent frame has much weaker amplitude at the same frequency.
            frames=np.concatenate((self.previous,spec.astype(np.complex64)))
            self.previous=frames[-2:].copy()
            power=frames.real**2+frames.imag**2
            r=frames[1:]*frames[:-1].conj()
            norm=(power[:-2]+2.*power[1:-1]+power[2:])*.25
            persistence=(r[1:]*r[:-1].conj()).real/np.maximum(norm**2,1.e-14)
            for support in (primary,alternate):
                values.extend([(persistence*support)@MASK,_dot(persistence,support)[:,None]])
        return np.concatenate(values,axis=1).astype(np.float32)
