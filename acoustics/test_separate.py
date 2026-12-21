import unittest
import numpy as np
from .separate import Separator,Split,assign,consistency,calibrate


class TestSplit(unittest.TestCase):
    def test_alignment(self):
        t=np.arange(8000)
        x=np.stack([np.sin(t),np.cos(t)])
        order,s=consistency(x,x[::-1]*.1)
        self.assertEqual(order,[1,0])
        np.testing.assert_allclose(s,[1.,1.],atol=1e-5)
        self.assertTrue(Split(x,x,s,0.,.2,.1).usable())
        self.assertFalse(Split(x,x,s,.5,.2,.1).usable())
        self.assertFalse(Split(x,x,s,0.,.001,.1).usable())
        with self.assertRaises(ValueError):
            Separator(b"")

    def test_negative_gain(self):
        rng=np.random.default_rng(57)
        x=rng.standard_normal((2,16000)).astype("float32")
        pair=x*np.array([[-.5],[.05]],dtype="float32")
        np.testing.assert_allclose(calibrate(x.sum(0),pair),x,atol=.0001)
        order,score=consistency(x,pair[::-1])
        self.assertEqual(order,[1,0])
        self.assertLess(score[0],-.99)
        self.assertGreater(score[1],.99)
        self.assertFalse(np.any(calibrate(x.sum(0),x[[0,0]])))
        pair[0].reshape(-1,1600)[::2]*=-1
        self.assertFalse(np.any(calibrate(x.sum(0),pair)))

    def test_consensus(self):
        profiles=[np.eye(3)]*2
        speakers=np.stack([np.eye(3)[:2]]*2)
        self.assertEqual(assign(profiles,[speakers,speakers]),[0,1])
        self.assertEqual(assign(profiles,[speakers,speakers[:,::-1]]),[-1,-1])
        self.assertEqual(assign([a[[0,2]] for a in profiles],[speakers,speakers]),[0,-1])
        same=speakers[:,[0,0]]
        self.assertEqual(assign(profiles,[same,same]),[-1,-1])
        with self.assertRaises(ValueError):
            assign(profiles,[speakers,speakers*0])
