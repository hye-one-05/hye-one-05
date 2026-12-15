from pathlib import Path
import hashlib
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as webapp
from eyes import accounts


class AccountsTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.local=patch.object(accounts,'LOCAL',Path(self.folder.name));self.local.start()
        self.client=TestClient(webapp.app)

    def tearDown(self):self.local.stop();self.folder.cleanup()

    def register(self,client=None,name='tester',display='혜원',preferences=None):
        return (client or self.client).post('/api/account/register',json={'username':name,'display_name':display,'password':'test-password-123','preferences':preferences or {'allergens':['땅콩']}})

    def test_register_hashed_secrets_and_http_only_cookie(self):
        response=self.register();self.assertEqual(response.status_code,200)
        self.assertNotIn('password',response.text);cookie=response.headers['set-cookie']
        self.assertIn('HttpOnly',cookie);self.assertIn('SameSite=lax',cookie)
        token=self.client.cookies.get(accounts.COOKIE_NAME)
        with accounts.database() as db:
            row=db.execute('SELECT * FROM users').fetchone();session=db.execute('SELECT * FROM auth_sessions').fetchone()
            self.assertNotIn('test-password-123',row['password_hash']);self.assertTrue(accounts.verify_password('test-password-123',row['password_hash']))
            self.assertEqual(session['token_hash'],hashlib.sha256(token.encode()).hexdigest());self.assertNotEqual(token,session['token_hash'])
        self.assertEqual(self.client.get('/api/account/me').json()['user']['display_name'],'혜원')

    def test_profile_persists_across_login_and_is_separate(self):
        first=self.register().json()['user'];b=TestClient(webapp.app);second=self.register(b,'other_user','친구',{'allergens':['우유']}).json()['user']
        payload={'account_id':first['id'],'display_name':'수정이름','preferences':{'allergens':['밀'],'auto_voice':True,'avoid_ingredients':['카페인']}}
        self.assertEqual(self.client.put('/api/account/profile',json=payload).status_code,200)
        self.assertEqual(b.put('/api/account/profile',json=payload).status_code,409)
        self.assertEqual(b.get('/api/account/me').json()['user']['preferences']['allergens'],['우유'])
        self.client.post('/api/account/logout');self.assertIsNone(self.client.get('/api/account/me').json()['user'])
        self.assertEqual(self.client.put('/api/account/profile',json=payload).status_code,401)
        self.assertEqual(self.client.post('/api/account/login',json={'username':'TESTER','password':'test-password-123'}).status_code,200)
        current=self.client.get('/api/account/me').json()['user'];self.assertEqual(current['display_name'],'수정이름');self.assertTrue(current['preferences']['auto_voice']);self.assertNotEqual(first['id'],second['id'])

    def test_session_rotation_expiry_and_logout(self):
        self.register();old=self.client.cookies.get(accounts.COOKIE_NAME)
        self.client.post('/api/account/login',json={'username':'tester','password':'test-password-123'})
        self.assertIsNone(accounts.get_session(old))
        new=self.client.cookies.get(accounts.COOKIE_NAME)
        with accounts.database() as db:db.execute('UPDATE auth_sessions SET expires=?',(time.time()-1,))
        self.assertIsNone(accounts.get_session(new));self.assertIsNone(self.client.get('/api/account/me').json()['user'])

    def test_bad_login_throttled_without_echoing_password(self):
        self.register()
        for _ in range(5):
            response=self.client.post('/api/account/login',json={'username':'tester','password':'bad-secret'});self.assertEqual(response.status_code,401);self.assertNotIn('bad-secret',response.text)
        self.assertEqual(self.client.post('/api/account/login',json={'username':'tester','password':'test-password-123'}).status_code,429)

    def test_validation_redacts_sensitive_inputs(self):
        response=self.client.post('/api/account/register',json={'username':'new','display_name':'신규','password':'secret'})
        self.assertEqual(response.status_code,422);self.assertNotIn('secret',response.text)
        self.assertEqual(self.register().status_code,200);self.assertEqual(self.register().status_code,409)
        self.assertEqual(self.register(name='invalid space').status_code,400)

    def test_cross_site_write_and_fetch_metadata_blocked(self):
        self.assertEqual(self.client.put('/api/account/profile',headers={'Origin':'https://other.test'},json={}).status_code,403)
        self.assertEqual(self.client.post('/api/account/logout',headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)

    def test_account_analysis_images_are_session_private(self):
        self.register();context=accounts.get_session(self.client.cookies.get(accounts.COOKIE_NAME))
        webapp.remember_session('account-private-test',[],[b'private-image'],owner=context['session_id'])
        try:
            self.assertEqual(self.client.get('/api/images/account-private-test/0').status_code,200)
            other=TestClient(webapp.app);self.register(other,'friend','친구')
            self.assertEqual(other.get('/api/images/account-private-test/0').status_code,404)
            self.assertEqual(TestClient(webapp.app).get('/api/images/account-private-test/0').status_code,404)
            self.client.post('/api/account/logout');self.assertNotIn('account-private-test',webapp._sessions)
        finally:webapp._sessions.pop('account-private-test',None)

    def test_unknown_allergen_rejected_and_https_cookie_secure(self):
        self.assertEqual(self.register(preferences={'allergens':['무효항목']}).status_code,422)
        secure=TestClient(webapp.app,base_url='https://testserver');self.assertIn('Secure',self.register(secure).headers['set-cookie'])


if __name__=='__main__':unittest.main()
