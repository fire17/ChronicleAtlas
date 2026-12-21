import unittest
import numpy as np
from acoustics.harmonics import N,HOP,BLOCK,RATE,Tracker,scan,stable


def tone(pitch):
    t=np.arange(RATE*2,dtype=np.float32)/RATE
    return sum(np.sin(2*np.pi*t*pitch*k+.7*k*k)/16 for k in range(1,15))


class Tests(unittest.TestCase):
    def test_stream(self):
        x=tone(124)+tone(183)
        expected=scan(x)
        for step in (1,113,641,HOP*BLOCK):
            tracker=Tracker()
            items=[]
            for i in range(0,len(x),step):
                items.append(tracker.feed(x[i:i+step]))
                self.assertLess(len(tracker.tail),N)
            np.testing.assert_allclose(np.concatenate(items),expected,atol=2e-6)
        self.assertEqual(len(expected),1+(len(x)-N)//HOP)
        self.assertGreater(float(np.median(stable(expected))),.10)
        self.assertLess(float(np.median(stable(scan(tone(124))))),.04)

    def test_nodata(self):
        t=Tracker()
        for bad in ([[2,3]],np.ones(HOP*BLOCK+1),[np.nan]):
            with self.assertRaises(ValueError):t.feed(bad)
        self.assertFalse(np.any(stable(scan(np.zeros(RATE)))))
        self.assertEqual(len(stable(scan(np.zeros(40)))),0)
