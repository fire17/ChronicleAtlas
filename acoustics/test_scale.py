import unittest
import numpy as np
from acoustics.pattern_scale import relative,normalized


class TestScale(unittest.TestCase):
    def test_prefix_and_gain(self):
        x=np.random.default_rng(53).normal(size=(3019,66)).astype(np.float32)
        target=normalized(x)
        state=None
        blocks=[]
        for at in range(0,len(x),17):
            y,state=relative(x[at:at+17],state)
            blocks.append(y)
        np.testing.assert_allclose(np.concatenate(blocks),target,atol=.00001)
        x[:,:16]+=np.linspace(-3,5,16)
        np.testing.assert_allclose(normalized(x),target,atol=.00001)
        x[199:]=0
        np.testing.assert_allclose(normalized(x)[:199],target[:199],atol=.00001)
