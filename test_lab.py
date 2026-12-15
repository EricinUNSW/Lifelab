import unittest,tempfile,random
from unittest.mock import patch
import store
from engine import *
from lab import status,page
from audit import objects as audit_object

class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path=Path(self.tmp.name)
        p=patch.multiple(store,DATA=path,DB=path/'test.sqlite')
        p.start();self.addCleanup(p.stop)
        self.c=open_db();self.addCleanup(self.c.close)
    def test_kernels(self):
        rng=random.Random(179)
        for i in range(32):
            x={(rng.randrange(-8,8),rng.randrange(-8,8)) for _ in range(65)}
            y=x
            for _ in range(i):y=oracle(y)
            self.assertEqual(advance(x,i),y)
    def test_phase(self):
        for x in variants(G):
            for f in cycle(frozenset(x))[0]:
                self.assertEqual(canonical(cycle(shift(f,8,-11)))[0],'xq4_153')
    def test_parts(self):
        cells=frozenset(read_rle('3o5b3o!'))
        self.assertEqual(audit_object(('test',rle(cells)))[2],'xp2_7 xp2_7')
        p=cycle(cells);self.assertEqual(len(split(p)),2)
        self.assertEqual(len(split(cycle(G))),1)
    def test_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.c:scout(self.c);raise RuntimeError()
        self.assertEqual(status(self.c)['soups'],0)
    def test_contact(self):
        total,get=collision_plan()
        for i in range(total):
            rid,job=experiment(*get(i))
            if not job:continue
            res=calculate(job,160)
            if res and 'result' in res:
                self.assertTrue(verify(res))
                with self.c:record(self.c,rid,res,'test','fusion')
                self.assertTrue(page(self.c,{}))
                res['result']['generation']=1
                self.assertFalse(verify(res))
                return
        self.fail('no verified collision')
    def test_empty(self):
        for k in ['objects','units','chains','absorbers','loops','reactions','candidates']:
            self.assertEqual(page(self.c,{'group':k}),[])
    def test_breakpoint(self):
        with self.c:
            for _ in range(5):collide(self.c)
        with closing(open_db()) as c:
            self.assertEqual(c.execute("select cursor from material where code='fusion'").fetchone()[0],5)
from contextlib import closing
if __name__=='__main__':unittest.main()
