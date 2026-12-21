import unittest
import numpy as np
from .target import check
from .separate import Split

class TargetTests(unittest.TestCase):
    def setUp(self):
        self.p=np.random.default_rng(4242).normal(size=(2,64000)).astype("float32")
        self.q=self.p.copy()
    def at(self,start=24000,end=36000):
        return check(Split(self.p,self.q,np.ones(2),0.,1.,0.),self.p.sum(0),start,end)
    def test_stable(self):
        self.assertTrue(self.at().accepted)
    def test_short_swap(self):
        self.q[:,24000:36000]=self.p[::-1,24000:36000]
        self.assertEqual(self.at().reason,"cross")
    def test_one_missing(self):
        self.q[1,24000:36000]=0
        self.assertEqual(self.at().reason,"weak")
    def test_adjacent_speech_is_not_overlap(self):
        for v in [self.p,self.q]:
            v[0,24000:30000]=0
            v[1,30000:36000]=0
        self.assertEqual(self.at().reason,"sparse")
    def test_bad_input(self):
        with self.assertRaises(ValueError): self.at(end=99999)
        self.q[0,0]=np.nan
        with self.assertRaises(ValueError): self.at()
