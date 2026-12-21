import unittest
import numpy as np
from .separate import Separator,Split,assign,consistency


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
