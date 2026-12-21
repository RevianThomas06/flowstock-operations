from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest
from app import setup, dispatch, snapshot, BusinessError

class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/'test.db';setup(self.db)
    def do(self,action,**kw):
        return dispatch(self.db,dict(action=action,token=uuid4().hex,**kw))
    def item(self,n=2,sku='CAB-01',site='North'):
        return dict(sku=sku,site=site,qty=n)
    def stock(self,sku='CAB-01',site='North'):
        return next(x for x in snapshot(self.db)['stock'] if x['sku']==sku and x['site']==site)
    def tearDown(self): self.assertEqual(snapshot(self.db)['reconciliation'],[])
    def test_seed_and_idempotent_setup(self):
        old=snapshot(self.db);setup(self.db);self.assertEqual(old,snapshot(self.db))
    def test_purchase_partial_receipt_to_completion(self):
        a=self.stock()['on_hand']; p=self.do('purchase',party='vendor',lines=[self.item(5)])['id']
        self.assertEqual(self.do('receive',id=p,lines=[self.item()])['status'],'partial')
        self.assertEqual(self.stock()['on_hand'],a+2)
        with self.assertRaises(BusinessError): self.do('receive',id=p,lines=[self.item(4)])
        self.assertEqual(self.do('receive',id=p,lines=[self.item(3)])['status'],'received')
        self.assertEqual(self.stock()['on_hand'],a+5)
    def test_receipt_rolls_back_all_lines(self):
        p=self.do('purchase',party='vendor',lines=[self.item(3),self.item(3,site='West')])['id']
        old=snapshot(self.db)
        with self.assertRaises(BusinessError):self.do('receive',id=p,lines=[self.item(2),self.item(4,site='West')])
        self.assertEqual(old,snapshot(self.db))
    def test_fulfillment_and_return_dispositions(self):
        a=self.stock()['on_hand']; o=self.do('order',party='buyer',lines=[self.item(4)])['id']
        self.assertEqual(self.stock()['reserved'],4)
        self.assertEqual(self.stock()['available'],a-4)
        self.assertEqual(self.do('ship',id=o)['status'],'shipped')
        self.assertEqual(self.stock()['on_hand'],a-4)
        with self.assertRaises(BusinessError):self.do('ship',id=o)
        self.assertEqual(self.do('return',id=o,lines=[self.item()],restock=False)['status'],'part_return')
        self.assertEqual(self.stock()['on_hand'],a-4)
        with self.assertRaises(BusinessError): self.do('return',id=o,lines=[self.item(3)],restock=True)
        self.assertEqual(self.do('return',id=o,lines=[self.item()],restock=True)['status'],'returned')
        self.assertEqual(self.stock()['on_hand'],a-2)
    def test_cancel_releases_reservation(self):
        a=self.stock()['available'];o=self.do('order',party='buyer',lines=[self.item()])['id']
        self.assertEqual(self.do('cancel',id=o)['status'],'cancelled')
        self.assertEqual(self.stock()['available'],a)
        with self.assertRaises(BusinessError):self.do('ship',id=o)
    def test_transfer_is_atomic_and_preserves_total(self):
        self.do('order',party='buyer',lines=[self.item(4)])
        a=self.stock()['on_hand']; d=self.stock(site='West')['on_hand']
        with self.assertRaises(BusinessError):
            self.do('transfer',sku='CAB-01',source='North',dest='West',qty=a-3)
        self.assertEqual(self.stock()['on_hand'],a)
        self.assertEqual(self.stock(site='West')['on_hand'],d)
        self.assertEqual(self.do('transfer',sku='CAB-01',source='North',dest='West',qty=2)['status'],'transferred')
        self.assertEqual(self.stock()['on_hand']+self.stock(site='West')['on_hand'],a+d)
    def test_idempotency_and_conflicting_replay(self):
        b=dict(token='repeat-token-001',action='order',party='buyer',lines=[self.item()])
        ans=dispatch(self.db,b); old=snapshot(self.db)
        self.assertEqual(dispatch(self.db,b),ans);self.assertEqual(snapshot(self.db),old)
        with self.assertRaises(BusinessError):dispatch(self.db,{**b,'party':'other'})
    def test_parallel_orders_cannot_oversell(self):
        n=self.stock()['available']-1
        def submit(_):
            try: self.do('order',party='buyer',lines=[self.item(n)]);return True
            except BusinessError:return False
        with ThreadPoolExecutor(2) as pool: self.assertEqual(sorted(pool.map(submit,[0,1])),[False,True])
        self.assertEqual(self.stock()['available'],1)
    def test_bad_second_line_rolls_back_reservation(self):
        before=snapshot(self.db)
        with self.assertRaises(BusinessError):
            self.do('order',party='buyer',lines=[self.item(2),self.item(500,site='West')])
        self.assertEqual(snapshot(self.db),before)
    def test_invalid_quantity(self):
        for n in (0,-1,1.1,True,'2'):
            with self.assertRaises(BusinessError): self.do('order',party='buyer',lines=[self.item(n)])
if __name__=='__main__':unittest.main()


class ProjectedStock(unittest.TestCase):
    def test_receipts_not_double_counted(self):
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"flow.db"
            setup(db)
            s=snapshot(db)
            row=next(r for r in s["stock"] if r["sku"]=="CAB-01" and r["site"]=="South")
            self.assertEqual((row["available"],row["incoming"],row["projected"]),(12,16,28))
            self.assertEqual(sum(r["incoming"] for r in s["stock"]),s["kpis"]["inbound"])
            for r in s["stock"]:
                self.assertEqual(r["projected"],r["on_hand"]-r["reserved"]+r["incoming"])
