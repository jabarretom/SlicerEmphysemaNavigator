"""Synthetic tests, no patient data. Run with PythonSlicer."""
import unittest
import numpy as np
from fissure_surface import interface_mesh, summarize, classify

class SurfaceTests(unittest.TestCase):
    def test_exact_area(self):
        mask=np.zeros((22,22,22),np.uint8)
        mask[1:11,1:21,1:21]=1;mask[11:21,1:21,1:21]=2
        v,f,a,n,valid,qc=interface_mesh(mask,[1],[2],np.ones(3))
        self.assertAlmostEqual(a.sum(),400.)
        self.assertTrue(valid.all())
        self.assertEqual(qc["nonmanifold_edges"],0)
        for pct in (0,50,80,95,100):
            st=np.full(len(a),2,np.uint8);st[:int(len(a)*pct/100)]=1
            r=summarize(a,st)
            for k in ("estimate_pct","min_pct","max_pct"):self.assertAlmostEqual(r[k],pct)
        st=np.full(len(a),3,np.uint8);r=summarize(a,st)
        self.assertIsNone(r["estimate_pct"]);self.assertEqual(r["min_pct"],0);self.assertEqual(r["max_pct"],100)
    def test_weight_not_count(self):
        r=summarize(np.array([5.,1.,4.]),np.array([1,2,3]))
        self.assertAlmostEqual(r["estimate_pct"],100*5/6)
        self.assertEqual(r["min_pct"],50);self.assertEqual(r["max_pct"],90)
    def test_lamina_vs_no_lamina(self):
        shape=(40,40,40);mask=np.ones(shape,np.uint8);mask[20:]=2
        grid=np.array(np.meshgrid(np.arange(8,32),np.arange(8,32),indexing="ij")).reshape(2,-1).T
        centers=np.c_[np.full(len(grid),19.5),grid]
        normals=np.tile([1.,0.,0.],(len(grid),1))
        for pct in (0,50,100):
            ct=np.full(shape,-900.,np.float32)
            # Lamina centered within offset window; transition region is not ground truth for detector.
            if pct:ct[20,:(40*pct//100),:]=-350
            state,_=classify(ct,mask,np.ones(3),centers,normals,np.ones(len(grid),bool))
            r=summarize(np.ones(len(grid)),state)
            print("Synthetic lamina",pct,"=>",r)
            if pct==0:self.assertGreater((state==2).mean(),.95)
            if pct==100:self.assertGreater((state==1).mean(),.95)
            if pct==50:self.assertLess(abs((state==1).mean()-.5),.15)

if __name__=="__main__":unittest.main()
