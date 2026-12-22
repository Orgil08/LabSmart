import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime, timedelta, timezone


class LabSmartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / 'labsmart-test.db'
        cls.env = dict(os.environ, LAB_DB=str(cls.db_path))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            cls.port = sock.getsockname()[1]
        cls.base = f'http://127.0.0.1:{cls.port}'
        cls.proc = None
        cls.start()

    @classmethod
    def start(cls):
        cls.proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name('server.py')), '--demo', '--port', str(cls.port)],
            env=cls.env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(80):
            try:
                urllib.request.urlopen(cls.base, timeout=.2)
                return
            except Exception:
                time.sleep(.1)
        raise RuntimeError('Server failed to start')

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        cls.tmp.cleanup()

    def setUp(self):
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = ''

    def req(self, path, method='GET', data=None, headers=None):
        hdrs = {'Accept': 'application/json'}
        if data is not None:
            hdrs['Content-Type'] = 'application/json'
        if self.csrf:
            hdrs['X-CSRF-Token'] = self.csrf
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(
            self.base + '/api' + path,
            data=json.dumps(data).encode() if data is not None else None,
            method=method,
            headers=hdrs,
        )
        try:
            with self.client.open(req) as res:
                ct = res.headers.get('content-type', '')
                body = res.read()
                return res.status, (json.loads(body) if 'json' in ct else body.decode('utf-8-sig'))
        except urllib.error.HTTPError as err:
            body = err.read()
            ct = err.headers.get('content-type', '')
            return err.code, (json.loads(body) if 'json' in ct else body.decode('utf-8-sig'))

    def login(self, identity='admin', password='LabAdmin2026!'):
        code, data = self.req('/login', 'POST', {'email': identity, 'password': password})
        self.assertEqual(code, 200)
        self.csrf = data['csrf']
        return data

    def equipment_payload(self, code='TEST-001'):
        return {
            'code': code,
            'name': 'Туршилтын төхөөрөмж',
            'category': 'Хэмжилт',
            'location': 'Лаборатори 201',
            'serial': 'T-001',
            'status': 'available',
            'notes': 'Test',
        }

    def test_01_public_catalog(self):
        code, rows = self.req('/public/equipment')
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(rows), 5)
        self.assertTrue(all(r['status'] != 'retired' for r in rows))

    def test_02_anonymous_is_blocked_from_private_api(self):
        self.assertEqual(self.req('/equipment')[0], 401)

    def test_03_bad_login(self):
        self.assertEqual(self.req('/login', 'POST', {'email': 'admin', 'password': 'wrong'})[0], 401)

    def test_04_student_registration_login_role(self):
        payload = {
            'first_name': 'Шинэ', 'last_name': 'Оюутан', 'email': 'new-student@example.com',
            'password': 'StrongPass123!', 'confirm': 'StrongPass123!', 'user_type': 'student',
            'organization': 'МУИС лаборатори',
        }
        code, result = self.req('/register', 'POST', payload)
        self.assertEqual(code, 201)
        self.assertIn('username', result)
        login = self.req('/login', 'POST', {'email': payload['email'], 'password': payload['password']})
        self.assertEqual(login[0], 200)
        self.csrf = login[1]['csrf']
        self.assertEqual(login[1]['role'], 'student')
        self.assertEqual(self.req('/equipment', 'POST', self.equipment_payload('STU-001'))[0], 403)

    def test_05_staff_requires_admin_approval(self):
        payload = {
            'first_name': 'Ажилтан', 'last_name': 'Демо', 'email': 'staff@example.com',
            'password': 'StrongPass123!', 'confirm': 'StrongPass123!', 'user_type': 'staff',
            'organization': 'МУИС лаборатори',
        }
        self.assertEqual(self.req('/register', 'POST', payload)[0], 201)
        code, data = self.req('/login', 'POST', {'email': payload['email'], 'password': payload['password']})
        self.assertEqual(code, 200)
        self.assertEqual(data['role'], 'student')  # Staff access requires admin approval.
        self.csrf = data['csrf']
        self.assertEqual(self.req('/maintenance')[0], 403)

    def test_06_admin_crud_and_history(self):
        self.login()
        code, result = self.req('/equipment', 'POST', self.equipment_payload('TEST-101'))
        self.assertEqual(code, 201)
        eid = result['id']
        update = dict(self.equipment_payload('TEST-101'), status='available', notes='Updated')
        self.assertEqual(self.req(f'/equipment/{eid}', 'PUT', update)[0], 200)
        detail_code, detail = self.req(f'/equipment/{eid}')
        self.assertEqual(detail_code, 200)
        self.assertEqual(detail['code'], 'TEST-101')
        hist_code, hist = self.req(f'/equipment/{eid}/history')
        self.assertEqual(hist_code, 200)
        self.assertGreaterEqual(len(hist['changes']), 2)

    def test_07_duplicate_and_validation(self):
        self.login()
        self.req('/equipment', 'POST', self.equipment_payload('DUP-001'))
        self.assertEqual(self.req('/equipment', 'POST', self.equipment_payload('DUP-001'))[0], 409)
        bad = self.equipment_payload('BAD-001'); bad['name'] = ' '
        self.assertEqual(self.req('/equipment', 'POST', bad)[0], 400)
        bad = self.equipment_payload('BAD-002'); bad['status'] = 'unknown'
        self.assertEqual(self.req('/equipment', 'POST', bad)[0], 400)

    def test_08_loan_flow(self):
        self.login()
        rows = self.req('/equipment?status=available')[1]
        eid = rows[0]['id']
        due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace('+00:00', 'Z')
        code, loan = self.req('/loans', 'POST', {'equipment_id': eid, 'due_at': due})
        self.assertEqual(code, 201)
        loans = self.req('/loans?mine=1')[1]
        self.assertTrue(any(x['id'] == loan['id'] for x in loans))
        self.assertEqual(self.req('/loans', 'POST', {'equipment_id': eid, 'due_at': due})[0], 409)
        self.assertEqual(self.req(f'/loans/{loan["id"]}/return', 'POST', {'return_condition': 'Сайн'})[0], 200)
        self.assertEqual(self.req(f'/equipment/{eid}')[1]['status'], 'available')

    def test_09_request_approval_qr_checkout_flow(self):
        self.login('viewer', 'LabViewer2026!')
        sessions = self.req('/sessions')[1]
        self.assertGreater(len(sessions), 0)
        session = sessions[-1]
        code, created = self.req('/requests', 'POST', {
            'session_id': session['id'],
            'equipment_name': 'Мультиметр',
            'requested_qty': 1,
        })
        self.assertEqual(code, 201)
        request_id = created['id']

        # Student cannot approve/reject a request.
        self.assertEqual(self.req(f'/requests/{request_id}/status', 'POST', {'status': 'approved', 'approved_qty': 1})[0], 403)

        # Staff/admin approves it.
        admin = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        def admin_req(path, method='GET', data=None):
            hdrs = {'Accept': 'application/json'}
            if data is not None:
                hdrs['Content-Type'] = 'application/json'
            req = urllib.request.Request(self.base + '/api' + path, data=json.dumps(data).encode() if data is not None else None, method=method, headers=hdrs)
            with admin.open(req) as res:
                body = res.read(); return res.status, json.loads(body)
        code, logged = admin_req('/login', 'POST', {'email': 'admin', 'password': 'LabAdmin2026!'})
        self.assertEqual(code, 200)
        admin_csrf = logged['csrf']
        code, approved = self.req('/requests', 'GET')
        self.assertEqual(code, 200)
        row = next(r for r in approved if r['id'] == request_id)
        self.assertEqual(row['status'], 'pending')
        req = urllib.request.Request(self.base + f'/api/requests/{request_id}/status', data=json.dumps({'status': 'approved', 'approved_qty': 1}).encode(), method='POST', headers={'Accept':'application/json','Content-Type':'application/json','X-CSRF-Token':admin_csrf})
        with admin.open(req) as res:
            self.assertEqual(res.status, 200)

        mine = self.req('/requests')[1]
        row = next(r for r in mine if r['id'] == request_id)
        self.assertEqual(row['status'], 'approved')

        # Checkout the approved request against a real available asset.
        equip = self.req('/equipment?q='+urllib.parse.quote('Мультиметр')+'&status=available')[1]
        self.assertGreater(len(equip), 0)
        due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace('+00:00', 'Z')
        code, loan = self.req('/loans', 'POST', {'equipment_id': equip[0]['id'], 'due_at': due, 'request_id': request_id})
        self.assertEqual(code, 201)
        self.assertGreaterEqual(self.req('/requests')[1][0]['issued_qty'] if len(self.req('/requests')[1]) == 1 else next(r['issued_qty'] for r in self.req('/requests')[1] if r['id']==request_id), 1)

    def test_10_student_role_restrictions(self):
        self.login('viewer', 'LabViewer2026!')
        self.assertEqual(self.req('/predictions')[0], 403)
        self.assertEqual(self.req('/recommendations')[0], 403)
        self.assertEqual(self.req('/reports')[0], 403)
        self.assertEqual(self.req('/maintenance')[0], 403)
        self.assertEqual(self.req('/users')[0], 403)
        self.assertEqual(self.req('/settings')[0], 403)

    def test_11_ml_batch_and_model_comparison(self):
        self.login()
        code, result = self.req('/ml/run', 'POST', {})
        self.assertEqual(code, 200)
        self.assertIn('model_name', result)
        self.assertIn('predictions', result)
        code, summary = self.req('/ml/summary')
        self.assertEqual(code, 200)
        model_names = {r['model_name'] for r in summary['runs']}
        self.assertTrue({'Rule baseline', 'Linear Regression', 'Random Forest Regressor'} & model_names)

    def test_12_reports_audit_notifications(self):
        self.login()
        self.assertEqual(self.req('/reports')[0], 200)
        export_code, export = self.req('/reports/export')
        self.assertEqual(export_code, 200)
        self.assertIn('Төхөөрөмж', export)
        self.assertEqual(self.req('/audit')[0], 200)
        self.assertEqual(self.req('/notifications')[0], 200)

    def test_13_maintenance_completion(self):
        self.login()
        eq = self.req('/equipment?status=available')[1][0]
        code, created = self.req('/maintenance', 'POST', {'equipment_id': eq['id'], 'issue': 'Туршилтын засвар', 'priority': 'medium'})
        self.assertEqual(code, 201)
        self.assertEqual(self.req(f'/maintenance/{created["id"]}', 'PUT', {'outcome': 'Шалгасан'})[0], 200)
        self.assertEqual(self.req(f'/equipment/{eq["id"]}')[1]['status'], 'available')

    def test_14_settings_and_notifications_admin(self):
        self.login()
        code, settings = self.req('/settings')
        self.assertEqual(code, 200)
        self.assertIn('default_loan_hours', settings)
        self.assertEqual(self.req('/settings', 'PUT', {'low_stock_threshold': 3})[0], 200)
        self.assertEqual(self.req('/notifications/read-all', 'POST', {})[0], 200)

    def test_15_admin_role_management(self):
        self.login()
        users = self.req('/users')[1]
        student = next((u for u in users if u['role'] == 'student' and u['username'] != 'viewer'), None)
        if student is None:
            payload = {'first_name':'Role','last_name':'Test','email':'role-test@example.com','password':'StrongPass123!','confirm':'StrongPass123!','user_type':'student','organization':'LabSmart'}
            self.assertEqual(self.req('/register', 'POST', payload)[0], 201)
            users = self.req('/users')[1]
            student = next(u for u in users if u['email'] == payload['email'])
        self.assertEqual(self.req(f'/users/{student["id"]}/role', 'POST', {'role':'staff'})[0], 200)
        self.assertEqual(next(u for u in self.req('/users')[1] if u['id']==student['id'])['role'], 'staff')

    def test_16_equipment_search_filters(self):
        self.login()
        all_rows = self.req('/equipment')[1]
        self.assertGreaterEqual(len(all_rows), 5)
        self.assertTrue(all('available' in self.req('/equipment?available=1')[1][i]['status'] for i in range(len(self.req('/equipment?available=1')[1]))))
        self.assertEqual(self.req('/equipment?q=LAB-001')[1][0]['code'], 'LAB-001')

    def test_17_profile_onboarding(self):
        self.login('viewer', 'LabViewer2026!')
        payload = {'first_name':'Оюутан','last_name':'Демо','organization':'LabSmart Lab','onboarded':True}
        self.assertEqual(self.req('/profile', 'PUT', payload)[0], 200)
        self.assertTrue(self.req('/me')[1]['onboarded'])

    def test_18_logout_requires_auth_afterward(self):
        self.login()
        self.assertEqual(self.req('/logout', 'POST', {})[0], 200)
        self.assertEqual(self.req('/me')[0], 401)

    def test_19_return_ownership_is_enforced(self):
        self.login('viewer', 'LabViewer2026!')
        rows = self.req('/loans?mine=1')[1]
        open_loans = [r for r in rows if not r['returned_at']]
        if not open_loans:
            eq = self.req('/equipment?status=available')[1][0]
            due = (datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace('+00:00','Z')
            _, loan = self.req('/loans','POST',{'equipment_id':eq['id'],'due_at':due})
            loan_id = loan['id']
        else:
            loan_id = open_loans[0]['id']
        self.assertEqual(self.req(f'/loans/{loan_id}/return','POST',{'return_condition':'Сайн'})[0], 200)

    def test_20_password_reset_request_is_generic(self):
        code, result = self.req('/password-reset', 'POST', {'email': 'admin@labsmart.local'})
        self.assertEqual(code, 200)
        self.assertIn('Хэрэв энэ и-мэйл бүртгэлтэй бол', result['message'])
        # Unknown emails get the same public response and do not reveal account existence.
        code2, result2 = self.req('/password-reset', 'POST', {'email': 'missing-account@example.com'})
        self.assertEqual(code2, 200)
        self.assertEqual(result['message'], result2['message'])

    def test_21_persistence_after_restart(self):
        self.login()
        code, result = self.req('/equipment', 'POST', self.equipment_payload('PERSIST-001'))
        self.assertEqual(code, 201)
        self.__class__.proc.terminate(); self.__class__.proc.wait(timeout=5)
        self.__class__.start()
        self.csrf = ''
        self.login()
        rows = self.req('/equipment?q=PERSIST-001')[1]
        self.assertEqual(len(rows), 1)

    # --- Regression tests for fixed bugs -------------------------------------------------

    def register_and_login(self, email, first_name='Бат', user_type='student'):
        payload = {
            'first_name': first_name, 'last_name': 'Тест', 'email': email,
            'password': 'StrongPass123!', 'confirm': 'StrongPass123!',
            'user_type': user_type, 'organization': 'LabSmart',
        }
        self.assertEqual(self.req('/register', 'POST', payload)[0], 201)
        self.csrf = ''
        return self.login(email, 'StrongPass123!')

    def due(self, days=1):
        return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat().replace('+00:00', 'Z')

    def test_22_students_only_see_their_own_loans(self):
        # Two students sharing a first name must not see each other's loans.
        self.register_and_login('same-name-a@example.com', first_name='Bold')
        eq = self.req('/equipment?status=available')[1][0]
        code, loan = self.req('/loans', 'POST', {'equipment_id': eq['id'], 'due_at': self.due()})
        self.assertEqual(code, 201)
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.register_and_login('same-name-b@example.com', first_name='Bold')
        self.assertFalse(any(r['id'] == loan['id'] for r in self.req('/loans')[1]))
        # And cannot return it either.
        self.assertEqual(self.req(f'/loans/{loan["id"]}/return', 'POST', {'return_condition': 'Сайн'})[0], 403)

    def test_23_student_cannot_read_audit_history(self):
        self.login('viewer', 'LabViewer2026!')
        eid = self.req('/equipment')[1][0]['id']
        self.assertEqual(self.req(f'/equipment/{eid}/history')[0], 403)
        self.assertEqual(self.req(f'/audit/{eid}')[0], 403)

    def test_24_repeated_ml_runs_do_not_duplicate_predictions(self):
        self.login()
        self.assertEqual(self.req('/ml/run', 'POST', {})[0], 200)
        first = self.req('/predictions')[1]
        self.assertEqual(self.req('/ml/run', 'POST', {})[0], 200)
        second = self.req('/predictions')[1]
        keys = [(p['session_id'], p['equipment_name']) for p in second]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(first), len(second))
        recs = self.req('/recommendations')[1]
        self.assertEqual(len(recs), len({r['prediction_id'] for r in recs}))
        self.assertEqual(len(recs), len(second))

    def test_25_maintenance_cannot_be_completed_twice(self):
        self.login()
        eq = self.req('/equipment?status=available')[1][0]
        _, created = self.req('/maintenance', 'POST', {'equipment_id': eq['id'], 'issue': 'Давхар шалгалт'})
        self.assertEqual(self.req(f'/maintenance/{created["id"]}', 'PUT', {'outcome': 'OK'})[0], 200)
        self.assertEqual(self.req(f'/maintenance/{created["id"]}', 'PUT', {'outcome': 'OK'})[0], 409)
        self.assertEqual(self.req('/maintenance', 'POST', {'equipment_id': eq['id'], 'issue': 'x', 'scheduled_at': 'not-a-date'})[0], 400)

    def test_26_status_changes_respect_open_loans(self):
        self.login()
        code, created = self.req('/equipment', 'POST', self.equipment_payload('LOANGUARD-1'))
        self.assertEqual(code, 201)
        eid = created['id']
        # in_use can only come from a real loan.
        self.assertEqual(self.req(f'/equipment/{eid}', 'PUT', dict(self.equipment_payload('LOANGUARD-1'), status='in_use'))[0], 400)
        _, loan = self.req('/loans', 'POST', {'equipment_id': eid, 'due_at': self.due()})
        # While loaned out, the asset cannot be flipped back to available or sent to maintenance.
        self.assertEqual(self.req(f'/equipment/{eid}', 'PUT', dict(self.equipment_payload('LOANGUARD-1'), status='available'))[0], 409)
        self.assertEqual(self.req('/maintenance', 'POST', {'equipment_id': eid, 'issue': 'x'})[0], 409)
        self.assertEqual(self.req(f'/loans/{loan["id"]}/return', 'POST', {'return_condition': 'Сайн'})[0], 200)

    def test_27_checkout_cannot_exceed_approved_qty(self):
        self.login('viewer', 'LabViewer2026!')
        session = self.req('/sessions')[1][-1]
        _, created = self.req('/requests', 'POST', {'session_id': session['id'], 'equipment_name': 'Микроскоп', 'requested_qty': 1})
        viewer_client, viewer_csrf = self.client, self.csrf
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = ''
        self.login()
        self.assertEqual(self.req(f'/requests/{created["id"]}/status', 'POST', {'status': 'approved', 'approved_qty': 1})[0], 200)
        # A second decision on the same request is rejected.
        self.assertEqual(self.req(f'/requests/{created["id"]}/status', 'POST', {'status': 'rejected'})[0], 409)
        # Two available assets for the student to try.
        ids = [self.req('/equipment', 'POST', dict(self.equipment_payload(f'APPR-{i}'), name='Микроскоп'))[1]['id'] for i in range(2)]
        self.client, self.csrf = viewer_client, viewer_csrf
        self.assertEqual(self.req('/loans', 'POST', {'equipment_id': ids[0], 'due_at': self.due(), 'request_id': created['id']})[0], 201)
        self.assertEqual(self.req('/loans', 'POST', {'equipment_id': ids[1], 'due_at': self.due(), 'request_id': created['id']})[0], 409)

    def test_28_unknown_paths_and_rate_limits(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base + '/favicon.ico', timeout=2)
        self.assertEqual(ctx.exception.code, 404)
        codes = [self.req('/password-reset', 'POST', {'email': f'spam{i}@example.com'})[0] for i in range(8)]
        self.assertIn(429, codes)



    def slot(self, room, days=33, hour=9):
        d = (datetime.now(timezone.utc)+timedelta(days=days)).replace(hour=hour,minute=0,second=0,microsecond=0)
        return dict(course='Туршилт',lab_no=room,start_at=d.isoformat(),end_at=(d+timedelta(hours=1)).isoformat(),
                    planned_teams=3,planned_students=9,semester_week=5)

    def test_29_schedule_permissions(self):
        self.login('viewer','LabViewer2026!')
        for path in ('/sessions','/sessions/1/cancel','/count'):
            self.assertEqual(self.req(path,'POST',self.slot('X'))[0],403)
        for path in ('/damage','/health-scores','/inventory.xlsx','/comparison'):
            self.assertEqual(self.req(path)[0],403)

    def test_30_schedule_transactions(self):
        self.login()
        row=self.slot('ROOM-A')
        self.assertEqual(self.req('/sessions','POST',{'rows':[row,row]})[0],409)
        code,result=self.req('/sessions','POST',row)
        self.assertEqual(code,201)
        path='/sessions/'+str(result['ids'][0])
        self.assertEqual(self.req('/sessions','POST',self.slot('room-a'))[0],409)
        self.assertEqual(self.req('/sessions','POST',self.slot('ROOM-A',hour=10))[0],201)
        self.assertEqual(self.req(path,'PUT',self.slot('ROOM-B'))[0],200)
        self.assertEqual(self.req(path+'/cancel','POST',{})[0],200)
        self.assertNotIn(result['ids'][0],[x['id'] for x in self.req('/sessions')[1]])
        self.assertEqual(self.req('/sessions','POST',dict(row,planned_teams=100))[0],400)

    def test_31_reservation_capacity_and_type(self):
        self.login()
        name='Тусгай багаж'
        eid=self.req('/equipment','POST',dict(self.equipment_payload('PLAN-01'),name=name))[1]['id']
        for room,expected in [('R1',200),('R2',409)]:
            sid=self.req('/sessions','POST',self.slot(room,days=2))[1]['ids'][0]
            rid=self.req('/requests','POST',dict(session_id=sid,equipment_name=name,requested_qty=1))[1]['id']
            self.assertEqual(self.req(f'/requests/{rid}/status','POST',dict(status='approved',approved_qty=1))[0],expected)
            if expected==200:
                first=rid
                self.assertEqual(self.req(f'/sessions/{sid}/cancel','POST',{})[0],409)
        other=self.req('/equipment','POST',self.equipment_payload('PLAN-02'))[1]['id']
        payload=dict(equipment_id=eid,due_at=self.slot('test',days=4)['end_at'])
        self.assertEqual(self.req('/loans','POST',payload)[0],409)
        self.assertEqual(self.req('/loans','POST',dict(payload,request_id=first,equipment_id=other))[0],409)
        self.assertEqual(self.req('/loans','POST',dict(payload,request_id=first))[0],201)

    def test_32_real_history_is_idempotent(self):
        import sqlite3
        self.login()
        sid=self.req('/sessions','POST',self.slot('REAL'))[1]['ids'][0]
        self.req('/requests','POST',dict(session_id=sid,equipment_name='Мультиметр',requested_qty=4))
        with sqlite3.connect(self.db_path) as db:
            row=self.slot('REAL',days=-2)
            db.execute('UPDATE lab_sessions SET start_at=?,end_at=? WHERE id=?',(row['start_at'],row['end_at'],sid))
        for _ in range(2):
            result=self.req('/ml/run','POST',{})
            self.assertEqual(result[0],200)
            self.assertEqual(self.req('/ml/summary')[1]['latest']['model_name'],result[1]['model_name'])
        with sqlite3.connect(self.db_path) as db:
            self.assertEqual(db.execute('SELECT requested_qty FROM demand_history WHERE source=?',('request:'+str(sid),)).fetchall(),[(4,)])

    def test_33_inventory_and_workbook(self):
        import base64, services
        self.login()
        row=self.slot('XLSX')
        xlsx=services.workbook(services.HEADERS,[[row[k] for k in services.HEADERS]])
        self.assertEqual(self.req('/sessions','POST',{'xlsx':base64.b64encode(xlsx).decode()})[0],201)
        with self.client.open(self.base+'/api/inventory.xlsx') as r:
            self.assertEqual(r.read(2),b'PK')
        item=self.req('/equipment')[1][0]
        self.assertIn('<svg',self.req('/label/'+str(item['id']))[1])
        self.assertEqual(self.req('/count','POST',{'code':item['code']})[0],200)
        self.assertEqual(self.req('/damage','POST',{'id':item['id'],'note':'Шалгах'})[0],201)
        self.assertEqual(self.req('/damage')[1][0]['note'],'Шалгах')
        self.assertTrue(self.req('/health-scores')[1])

    def test_34_email_token_is_single_use(self):
        import sqlite3, services
        from unittest.mock import patch
        from planning import PlanningError
        with sqlite3.connect(':memory:') as db:
            db.row_factory=sqlite3.Row
            db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,password TEXT)")
            db.execute("INSERT INTO users VALUES(1,'test@example.org','old')")
            services.setup(db)
            with patch.object(services,'mail_enabled',return_value=True):
                token=services.issue(db,1,'test@example.org','reset')
            db.commit()
            data={'token':token,'password':'new-password'}
            self.assertEqual(services.redeem(db,data,lambda p:'hashed'),(1,'reset'))
            db.commit()
            self.assertEqual(db.execute("SELECT password FROM users").fetchone()[0],'hashed')
            with self.assertRaises(PlanningError):
                services.redeem(db,data,lambda p:'hashed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
