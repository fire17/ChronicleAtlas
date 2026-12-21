import unittest
import numpy as np
from acoustics.patterns import CONTEXT,forward,gradient,features,Stream,init


class Tests(unittest.TestCase):
    def test_gradient(self):
        rng=np.random.default_rng(321)
        params=[w.astype(np.float64) for w in init(rng,5,width=6)]
        x=rng.normal(size=(2,CONTEXT+11,5))
        cache=[]
        p=forward(params,x,cache=cache)
        p[:,:,1]-=1
        grad=gradient(params,cache,p)
        def cost():return -np.log(forward(params,x)[:,:,1]).sum()
        for g,v in zip(grad,params):
            for i in [0,v.size//2,v.size-1]:
                old=v.flat[i]
                v.flat[i]=old+1.e-5
                hi=cost()
                v.flat[i]=old-1.e-5
                lo=cost()
                v.flat[i]=old
                self.assertAlmostEqual((hi-lo)/2.e-5,g.flat[i],places=6)

    def test_arbitrary_packets_and_fixed_memory(self):
        rng=np.random.default_rng(322)
        x=rng.normal(size=39000).astype(np.float32)
        data=features(x)
        self.assertEqual(data.shape[1],66)
        mean=data.mean(axis=0)
        scale=np.maximum(.001,data.std(axis=0))
        z=np.pad(np.clip((data-mean)/scale,-6,6),((CONTEXT,0),(0,0)))
        params=init(rng,len(mean))
        expected=forward(params,z[None])[0]
        for step in (320,721,1280,5109):
            s=Stream(params,mean,scale)
            actual=np.concatenate([s.feed(x[i:i+step]) for i in range(0,len(x),step)])
            np.testing.assert_allclose(actual,expected,atol=.0001)
            self.assertEqual(s.history.shape,(CONTEXT,len(mean)))
            self.assertLess(len(s.audio.tail),1024)
