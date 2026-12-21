import unittest

import numpy as np

from .corroborate import Evidence, MULTIPLE, UNKNOWN, select


class CorroborationTests(unittest.TestCase):
    def setUp(self):
        self.x=np.zeros((100,3))
        self.x[:,0]=.96
        self.y=self.x[:,::-1].copy()
        self.z=np.zeros(100)

    def make(self):
        return Evidence(self.x,self.y,[0,1,UNKNOWN],[UNKNOWN,1,0],self.z)

    def test_remap_and_short_words(self):
        c=self.make()
        self.assertEqual(c.at(300,520,prior=0).reason,"consistent")
        self.assertEqual(c.at(300,520).reason,"additional")
        self.assertEqual(c.at(300,410).proposed,UNKNOWN)
        self.assertEqual(c.at(300,520,prior=1).reason,"conflict")
        self.assertEqual(c.at(300,520,veto=True).proposed,UNKNOWN)
        self.assertEqual(c.at(300,520,prior=MULTIPLE).proposed,MULTIPLE)
        for a,b in [(-1,100),(900,1001),(10,10),(14,12)]:
            self.assertEqual(c.at(a,b).reason,"timing")

    def test_dont_promote_weak_or_adjacent_overlap(self):
        self.x[35:37,1]=.35
        c=self.make()
        self.assertEqual(c.at(300,500).proposed,MULTIPLE)
        self.assertEqual(c.at(0,600).reason,"boundary")
        self.assertEqual(c.at(370,550).reason,"additional")
        self.z[51]=1.
        self.assertEqual(self.make().at(410,620,prior=0).proposed,MULTIPLE)

    def test_other_context_and_unknown(self):
        self.y[51]=[0,1,0]
        self.assertEqual(self.make().at(400,610).reason,"conflict")
        self.y[:]=[1,0,0]
        self.assertEqual(self.make().at(400,610,prior=0).reason,"weak")
        self.x[2,0]=np.inf
        with self.assertRaises(ValueError):
            self.make()

    def test_no_rescue_from_one_stream(self):
        p=[[10,0],[2,0],[0,10],[9,1],[9,4],[9,0]]
        q=[[20,0],[20,0],[10,0],[18,2],[8,0],[9,0]]
        e=[[12,1],[5,0],[0,10],[1,7],[0,0],[0,0]]
        s=select(p,q,e)
        self.assertEqual([r.masked for r in s],["","sparse","mixed","profile_conflict","mixed",""])
        self.assertEqual([r.candidate for r in s],[0,-1,-1,-1,-1,0])
        with self.assertRaises(ValueError):
            select([[1,np.nan]],[[2,1]])
