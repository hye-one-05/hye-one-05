import io,json,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from fastapi.testclient import TestClient
import app
from eyes import accounts,admin_store,product_db
from eyes.privacy import retention_scope,write_cache


class GuestAndAdminTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.patches=[patch.object(accounts,'LOCAL',self.root),patch.object(admin_store,'LOCAL',self.root),patch.object(app,'_sessions',{}),patch.object(app,'_ended_guests',{})]
        for item in self.patches:item.start()
        self.client=TestClient(app.app);image=io.BytesIO();Image.new('RGB',(80,80),'white').save(image,format='PNG');self.photo=image.getvalue()

    def tearDown(self):
        for item in reversed(self.patches):item.stop()
        self.tmp.cleanup()

    def account(self,name,admin=False):
        client=TestClient(app.app);r=client.post('/api/account/register',json={'username':name,'display_name':'시험','password':'qa-account-password-123'})
        self.assertEqual(r.status_code,200);user=r.json()['user']
        if admin:
            with accounts.database() as db:db.execute("INSERT INTO account_controls VALUES (?,'admin',0)",(user['id'],))
        return client,user

    def fake_analyze(self,*args,**kwargs):
        write_cache(self.root/'private_photo_result.json','private image and OCR text')
        return {'analysis_id':uuid.uuid4().hex,'source_mode':'capture_request','speech':'표시 촬영 필요','images':[]},[{'image_id':'test'}]

    def upload(self,client,token=None):
        with patch.object(app,'analyze',side_effect=self.fake_analyze):
            return client.post('/api/analyze',headers={'X-Eyes-Guest':token} if token else {},files={'image':('photo.png',self.photo,'image/png')},data={'profile':json.dumps({'allergens':['우유']})})

    def test_guest_does_not_write_photo_or_ocr_cache(self):
        result=self.upload(self.client,'a'*32);self.assertEqual(result.status_code,200)
        self.assertFalse((self.root/'private_photo_result.json').exists())
        rows=admin_store.totals();self.assertEqual(sum(x['count'] for x in rows),1)
        self.assertEqual(set(rows[0]),{'day','status','source','count','average_seconds'})

    def test_signed_in_analysis_can_retain_cache(self):
        client,_=self.account('signed_in');self.assertEqual(self.upload(client).status_code,200)
        self.assertTrue((self.root/'private_photo_result.json').exists())

    def test_guest_owner_isolation_and_end_removes_memory(self):
        r=self.upload(self.client,'a'*32);analysis_id=r.json()['analysis_id'];url=f'/api/images/{analysis_id}/0'
        self.assertEqual(self.client.get(url,headers={'X-Eyes-Guest':'a'*32}).status_code,200)
        self.assertEqual(self.client.get(url,headers={'X-Eyes-Guest':'b'*32}).status_code,404)
        self.assertTrue(self.client.post('/api/guest/end',headers={'X-Eyes-Guest':'a'*32}).json()['ended'])
        self.assertEqual(self.client.get(url,headers={'X-Eyes-Guest':'a'*32}).status_code,404)
        self.assertEqual(self.upload(self.client,'a'*32).status_code,410)

    def test_retention_context_does_not_leak_after_guest(self):
        p=self.root/'cache.json'
        with retention_scope(False):self.assertFalse(write_cache(p,'guest'))
        self.assertFalse(p.exists());self.assertTrue(write_cache(p,'normal'));self.assertEqual(p.read_text(),'normal')

    def test_guest_cleanup_still_works_after_logging_in(self):
        r=self.upload(self.client,'c'*32);analysis_id=r.json()['analysis_id']
        self.client.post('/api/account/register',json={'username':'later_login','display_name':'시험','password':'qa-account-password-123'})
        self.client.post('/api/guest/end',headers={'X-Eyes-Guest':'c'*32})
        self.assertNotIn(analysis_id,app._sessions)

    def test_profile_update_preserves_admin_role(self):
        admin,user=self.account('admin_user',admin=True)
        result=admin.put('/api/account/profile',json={'account_id':user['id'],'display_name':'관리자','preferences':{'allergens':['우유'],'profile_configured':True}})
        self.assertEqual(result.status_code,200);self.assertEqual(result.json()['user']['role'],'admin')
        self.assertTrue(result.json()['user']['preferences']['profile_configured'])
        bad=admin.put('/api/account/profile',json={'account_id':user['id'],'display_name':'관리자','preferences':{'sugar_limit_g_per_100g':101}})
        self.assertEqual(bad.status_code,422);self.assertIn('당류',bad.json()['detail'])

    def test_admin_requires_authorized_account(self):
        self.assertEqual(self.client.get('/api/admin/overview').status_code,401)
        member,_=self.account('member');self.assertEqual(member.get('/api/admin/overview').status_code,403)
        admin,_=self.account('admin_user',admin=True);self.assertEqual(admin.get('/api/admin/overview').status_code,200)
        self.assertNotIn('password',json.dumps(admin.get('/api/admin/members').json()))

    def test_member_disable_revokes_login_and_can_be_reversed(self):
        admin,actor=self.account('admin_user',admin=True);member,user=self.account('member')
        self.assertEqual(admin.put('/api/admin/members/'+user['id'],json={'disabled':True}).status_code,200)
        self.assertIsNone(member.get('/api/account/me').json()['user'])
        self.assertEqual(member.post('/api/account/login',json={'username':'member','password':'qa-account-password-123'}).status_code,401)
        self.assertEqual(admin.put('/api/admin/members/'+user['id'],json={'disabled':False}).status_code,200)
        self.assertEqual(member.post('/api/account/login',json={'username':'member','password':'qa-account-password-123'}).status_code,200)
        self.assertEqual(admin.put('/api/admin/members/'+actor['id'],json={'disabled':True}).status_code,409)

    def test_product_pause_changes_lookup_without_overwriting_evidence(self):
        admin,_=self.account('admin_user',admin=True);original=product_db.SEED_PATH.read_bytes();product=product_db.load_products()[0]
        r=admin.put('/api/admin/products/'+product.id,json={'disabled':True,'note':'현재 포장 재검토'})
        self.assertEqual(r.status_code,200);self.assertNotIn(product.id,[p.id for p in product_db.load_products()])
        self.assertIn(product.id,[p.id for p in product_db.load_products(include_disabled=True)])
        self.assertEqual(original,product_db.SEED_PATH.read_bytes())
        self.assertEqual(admin.put('/api/admin/products/'+product.id,json={'disabled':False,'note':''}).status_code,200)
        self.assertIn(product.id,[p.id for p in product_db.load_products()])

    def test_role_and_food_claim_changes_cannot_be_injected(self):
        admin,_=self.account('admin_user',admin=True);product=product_db.load_products()[0]
        self.assertEqual(admin.put('/api/admin/products/'+product.id,json={'disabled':False,'ingredients':'새 내용'}).status_code,422)
        self.assertEqual(self.client.post('/api/account/register',json={'username':'intruder','display_name':'시험','password':'qa-account-password-123','role':'admin'}).status_code,422)


if __name__=='__main__':unittest.main()
