import unittest
import numpy as np
from acoustics.projection import Pair,frames,synth


class Projection(unittest.TestCase):
    def setUp(self):
        rng=np.random.default_rng(42)
        t=np.arange(40000)*np.pi/8000
        self.a=np.sin(t*220)*.25+rng.normal(0,.008,len(t))
        self.b=np.sin(t*511)*.25+rng.normal(0,.008,len(t))

    def test_roundtrip_edges(self):
        for n in [1,13,131,160,511,512,2048,8192,9503]:
            a=self.a[:n]
            np.testing.assert_allclose(synth(frames(a),len(a)),a,atol=3e-6)

    def test_silence_and_ambiguous_references(self):
        zeros=np.zeros_like(self.a)
        for a,b in [(zeros,self.b),(self.a,self.a),(self.a[:1000],self.b)]:
            with self.assertRaises(ValueError):
                Pair.fit(a,b)
        pair=Pair.fit(self.a,self.b)
        for channel in pair.separate(zeros):
            self.assertEqual(np.count_nonzero(channel),0)

    def test_mixture_consistency_and_order(self):
        x=self.a*.75+self.b
        first,second=Pair.fit(self.a,self.b).separate(x)
        reverse=Pair.fit(self.b,self.a).separate(x)
        np.testing.assert_allclose(first+second,x,atol=1e-6)
        np.testing.assert_allclose(first,reverse[1],atol=1e-5)
        self.assertLess(np.std(first-self.a*.75),.3*np.std(self.a))

    def test_future_samples_after_frame_cannot_change_past(self):
        pair=Pair.fit(self.a,self.b)
        signal=self.a+self.b
        original=pair.separate(signal)[0]
        signal[18000:]*=-1.
        modified=pair.separate(signal)[0]
        np.testing.assert_allclose(original[:17488],modified[:17488],atol=1e-6)

    def test_disposable_pair_estimate(self):
        from acoustics.pair_score import Score
        model=Score.fit(self.a,self.b,n=144)
        self.assertGreater(float(np.median(model.predict(self.a))),.2)
        self.assertLess(float(np.median(model.predict(self.b))),-.2)
        self.assertAlmostEqual(float(np.max(np.abs(model.predict(np.zeros_like(self.a))))),0.)
        mix=self.a+self.b*.17
        np.testing.assert_allclose(model.predict(mix),model.predict(mix*.15),atol=2.e-3)
        with self.assertRaises(ValueError):
            Score.fit(self.a,self.a)
