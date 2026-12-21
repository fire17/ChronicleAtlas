import unittest
import numpy as np
from acoustics.harmonics import FREQ,HOP,N
from acoustics.patterns import features,Features
from acoustics.persistence import Persistence


class Tests(unittest.TestCase):
    def test_known_phase_motion(self):
        x=np.arange(12)[:,None]
        spectra=np.exp(1j*x*.43)*np.ones((1,len(FREQ)))
        weights=np.full(spectra.shape,1/len(FREQ),np.float32)
        a,b=np.zeros(12,int)+21,np.zeros(12,int)+88
        stable=Persistence()(spectra,weights,a,b)
        self.assertGreater(stable[:,8:10].min(),.03)
        self.assertTrue((stable[:2,12:]==0).all())
        np.testing.assert_allclose(stable[2:,:4],stable[2:,12:16],atol=1.e-6)
        np.testing.assert_allclose(stable[2:,4:8],stable[2:,17:21],atol=1.e-6)
        flip=Persistence()(spectra*np.exp(.5j*np.pi*x*x),weights,a,b)
        np.testing.assert_allclose(stable[2:,12:],-flip[2:,12:],atol=1.e-6)

    def test_no_change_to_prior_scores(self):
        x=np.random.default_rng(13).standard_normal(2*16000).astype(np.float32)*.02
        expected=features(x,Persistence())
        self.assertEqual(expected.shape[1],88)
        np.testing.assert_allclose(expected[:,:66],features(x),atol=1.e-5)
        np.testing.assert_allclose(expected[:,:78],features(x,Persistence(phase=False)),atol=1.e-5)
        for step in [127,4*HOP,8199]:
            live=Features(Persistence())
            got=np.concatenate([live.feed(x[i:i+step]) for i in range(0,len(x),step)])
            np.testing.assert_allclose(got,expected,atol=.0001)
            self.assertEqual(live.extra.previous.shape,(2,len(FREQ)))
            self.assertLess(len(live.tail),N)

    def test_silence_has_no_support(self):
        self.assertFalse(features(np.zeros(6000,np.float32),Persistence())[:,66:].any())
