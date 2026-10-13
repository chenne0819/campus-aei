"""Real HTTP and PostgreSQL checks. Creates and removes only its own demo DB."""
from pathlib import Path
import hashlib, json, os, sys, tempfile, threading
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.setup_demo import create_demo
from backend.web_app import Server

results=[];config=None;server=None;status='FAIL';error=None
def check(name, condition):
    assert condition,name
    results.append({'test':name,'result':'PASS'})

try:
    with tempfile.TemporaryDirectory(prefix='csf_web_') as folder:
        config=create_demo(Path(folder)/'private.json')
        server=Server(0,config)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin=server.origin
        def request(path, payload=None, token=True, request_origin=None, host=None):
            headers={}
            if payload is not None:
                headers={'Content-Type':'application/json','Origin':request_origin or origin}
                if token:headers['X-CSF-Token']=server.token
            if host:headers['Host']=host
            req=Request(origin+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
            try:
                with urlopen(req,timeout=25) as response:return response.status,response.read(),response.headers
            except HTTPError as exc:return exc.code,exc.read(),exc.headers
        def call(profile,command,fields=None,expected=200):
            code,body,_=request('/api/action',{'profile':profile,'command':command,'fields':fields or {}})
            data=json.loads(body)
            assert code==expected,(profile,command,code,data)
            return data
        code,html,headers=request('/')
        check('serves real HTML with CSP and no inline scripting',code==200 and b'/ui.js' in html and "script-src 'self'" in headers['Content-Security-Policy'])
        code,body,_=request('/api/bootstrap');bootstrap=json.loads(body)
        check('bootstrap exposes profile labels but no database credentials',code==200 and 'profiles' in bootstrap and 'password' not in str(bootstrap) and 'connection' not in bootstrap)
        check('private config path is not served',request('/demo_config.json')[0]==404)
        check('original local illustration served',request('/assets/shared-table.webp')[0]==200)
        check('all page photos and icon sprite served locally',all(request(path)[0]==200 for path in ['/assets/preparation.webp','/assets/collection.webp','/assets/icons.svg']))
        check('split frontend modules served',all(request(path)[0]==200 for path in ['/format.js','/presentation.js']))
        check('image provenance and license files are not public API',request('/assets/provenance.json')[0]==404 and request('/assets/TABLER-LICENSE.txt')[0]==404)
        check('asset traversal cannot read private config',request('/assets/../demo_config.json')[0]==404)
        check('frontend entry files resolve from the project layout',all(
            request(url)[1] == (ROOT/'frontend'/name).read_bytes()
            for url, name in [('/', 'index.html'), ('/ui.js', 'ui.js'), ('/style.css', 'style.css')]))
        check('backend and database source files stay outside the HTTP allowlist',all(
            request(path)[0] == 404 for path in [
                '/backend/app.py', '/backend/web_app.py', '/database/01_schema.sql',
                '/database/02_demo_data.sql', '/assets/../../backend/app.py',
                '/assets/../../database/01_schema.sql']))
        student=call('claimant','context')['rows'][0]['context']
        check('student has no provider capabilities or private workspace rows',student['can_claim'] and student['memberships']==[] and student['batches']==[] and student['pending']==[] and student['locations']==[])
        check('directory includes registered sources with no current offers',len(student['sources'])==4 and any(s['source_id']==3 for s in student['sources']))
        check('student cannot publish from any source',not any(s['can_manage'] for s in student['sources']))
        cafe=call('cafe_member','context')['rows'][0]['context']
        check('member capabilities derive from actual membership',len(cafe['memberships'])==1 and cafe['memberships'][0]['provider_id']==1)
        check('publication source choices limited to own provider',{s['source_id'] for s in cafe['sources'] if s['can_manage']}=={1,4})
        check('member batch list contains only owned source IDs',len(cafe['batches'])==4 and all(b['source_id'] in (1,4) for b in cafe['batches']))
        event=call('event_member','context')['rows'][0]['context']
        check('pending collections scoped to the provider',len(event['pending'])==1 and event['pending'][0]['batch_id']==4 and cafe['pending']==[])
        check('context never leaks login credentials or claimant email','login_name' not in str(event) and 'email' not in str(event) and 'password' not in str(event))
        check('suspended account cannot load identity or directory',call('suspended','context',expected=409)['code']=='42501')
        with psycopg.connect(dbname=config['connection']['dbname'],autocommit=True) as db:
            db.execute('DELETE FROM provider_membership WHERE user_id=10')
            revoked=call('cafe_member','context')['rows'][0]['context']
            check('membership revocation immediately removes management rows',revoked['memberships']==[] and revoked['batches']==[] and not any(s['can_manage'] for s in revoked['sources']))
            db.execute("INSERT INTO provider_membership VALUES(1,10,'MANAGER')")
            db.execute('UPDATE user_account SET can_claim=false WHERE user_id=10')
            staff=call('cafe_member','context')['rows'][0]['context']
            check('nonclaiming member keeps only owned sources and workspace',not staff['can_claim'] and len(staff['memberships'])==1 and {s['source_id'] for s in staff['sources']}=={1,4})
            db.execute('UPDATE user_account SET can_claim=true WHERE user_id=10')
            db.execute('UPDATE user_account SET can_claim=false WHERE user_id=2')
            revoked=call('second_claimant','context')['rows'][0]['context']
            check('revoked claimant keeps own history but not directory',revoked['sources']==[] and len(call('second_claimant','mine')['rows'])==2)
            db.execute('UPDATE user_account SET can_claim=true WHERE user_id=2')
        check('invalid Host rejected',request('/',host='attacker.example')[0]==403)
        payload={'profile':'claimant','command':'browse','fields':{}}
        check('missing CSRF token rejected',request('/api/action',payload,token=False)[0]==403)
        check('foreign Origin rejected',request('/api/action',payload,request_origin='https://example.invalid')[0]==403)
        check('unknown profile rejected',call('not_a_profile','browse',expected=400)['error'])
        check('unlisted command rejected',call('claimant','DROP TABLE',expected=400)['error'])
        check('unexpected identity field rejected',call('claimant','reserve',{'batch':'1','quantity':'1','user_id':'10'},400)['error'])
        data=call('claimant','browse')['rows']
        check('browse contains outlets, events, free and paid food with collection details',len(data)>=3 and {r['source_kind'] for r in data}=={'OUTLET','EVENT'} and all(r['directions'] and r['handling_notes'] for r in data))
        day=datetime.fromisoformat(data[0]['pickup_start']).date().isoformat()
        check('allowance reads real pickup-date quota',call('claimant','allowance',{'day':day})['rows'][0]['remaining_portions']==2)
        paid=call('claimant','reserve',{'batch':'1','quantity':'1'})['rows'][0]['reservation_id']
        free=call('claimant','reserve',{'batch':'2','quantity':'1'})['rows'][0]['reservation_id']
        check('reserves free and paid food via actual mapped login',paid!=free)
        check('quota rejection is a rolled-back HTTP conflict',call('claimant','reserve',{'batch':'3','quantity':'1'},409)['outcome']=='ROLLED_BACK')
        check('fractional portions rejected without integer coercion',call('second_claimant','reserve',{'batch':'3','quantity':'1.5'},409)['code']=='22023')
        check('binary JSON float is refused instead of converted',call('second_claimant','reserve',{'batch':'3','quantity':1.0},400)['error'])
        check('own reservations return full collection details',all(r['directions'] for r in call('claimant','mine')['rows']))
        check('other claimant cannot cancel reservation',call('second_claimant','cancel',{'reservation':str(paid)},409)['code']=='42501')
        check('wrong amount rejected',call('cafe_member','collect',{'reservation':str(paid),'amount':'4.49','method':'CARD'},409)['code']=='23514')
        check('other provider cannot collect',call('event_member','collect',{'reservation':str(paid),'amount':'4.50','method':'CARD'},409)['code']=='42501')
        with psycopg.connect(dbname=config['connection']['dbname'],autocommit=True) as db:
            db.execute("CREATE FUNCTION public.web_inject() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'injected web rollback'; END $$")
            db.execute('CREATE TRIGGER web_inject BEFORE UPDATE ON reservation FOR EACH ROW EXECUTE FUNCTION public.web_inject()')
            call('cafe_member','collect',{'reservation':str(paid),'amount':'4.50','method':'CARD'},409)
            check('HTTP collection rolls back earlier payment and pickup inserts on late failure',db.execute('SELECT NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=%s) AND NOT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=%s) AND (SELECT status=\'CONFIRMED\' FROM reservation WHERE reservation_id=%s)',(paid,paid,paid)).fetchone()[0])
            db.execute('DROP TRIGGER web_inject ON reservation');db.execute('DROP FUNCTION public.web_inject()')
            call('cafe_member','collect',{'reservation':str(paid),'amount':'4.50','method':'CARD'})
            check('successful paid collection atomically stores all three facts',db.execute("SELECT r.status='COLLECTED' AND p.amount_paid=4.50 FROM reservation r JOIN pickup_record k USING(reservation_id) JOIN payment_record p USING(reservation_id) WHERE r.reservation_id=%s",(paid,)).fetchone()[0])
            call('event_member','collect',{'reservation':str(free)})
            check('free collection has pickup and no payment',db.execute('SELECT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=%s) AND NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=%s)',(free,free)).fetchone()[0])
        check('repeat collection rejected',call('cafe_member','collect',{'reservation':str(paid),'amount':'4.50','method':'CARD'},409)['code']=='23514')
        booked=call('second_claimant','reserve',{'batch':'3','quantity':'1'})['rows'][0]['reservation_id']
        call('second_claimant','cancel',{'reservation':str(booked)})
        check('cancellation releases allowance',call('second_claimant','allowance',{'day':day})['rows'][0]['remaining_portions']==2)
        check('other provider cannot close a batch',call('cafe_member','close',{'batch':'4'},409)['code']=='42501')
        check('expired batch cannot be withdrawn',call('event_member','withdraw',{'batch':'4'},409)['code']=='23514')
        check('expired batch can be closed',call('event_member','close',{'batch':'4'})['committed'])
        check('closed batch cannot be withdrawn',call('event_member','withdraw',{'batch':'4'},409)['code']=='23514')
        check('open batch may be withdrawn before cutoff',call('cafe_member','withdraw',{'batch':'8'})['committed'])
        check('outcome report scoped to provider',call('unit_member','outcomes')['rows'][0]['batch_id']==5)
        check('destination exceeds balance rejected',call('unit_member','dispose',{'batch':'5','quantity':'4','method':'COMPOSTED'},409)['code']=='23514')
        call('unit_member','dispose',{'batch':'5','quantity':'3','method':'DONATED_OTHER'})
        check('recorded destination resolves reconciliation queue',call('unit_member','outcomes')['rows']==[])
        now=datetime.now(timezone.utc)
        fields={'source':'1','location':'1','title':"<script>alert('food')</script>",'portions':'2','price':'0.10','reference':'1.00','start':(now+timedelta(minutes=5)).isoformat(),'end':(now+timedelta(minutes=20)).isoformat(),'safe':(now+timedelta(minutes=30)).isoformat(),'notes':'Synthetic notes'}
        new=call('cafe_member','publish',fields)['rows'][0]['batch_id']
        found=next(r for r in call('claimant','browse')['rows'] if r['batch_id']==new)
        check('publication preserves exact decimal and treats markup as text',found['unit_price']=='0.10' and found['title']==fields['title'])
        fields['price']='0.101'
        check('overprecise price rejected by SQL',call('cafe_member','publish',fields,409)['code']=='22023')
        check('suspended profile cannot read food',call('suspended','browse',expected=409)['code']=='42501')
        fields['price']='0.10'
        for command, data in [
            ('publish',fields),('collect',{'reservation':str(paid),'amount':'4.50','method':'CARD'}),
            ('withdraw',{'batch':'1'}),('close',{'batch':'4'}),
            ('dispose',{'batch':'5','quantity':'1','method':'UNKNOWN'})]:
            check('student rejected by provider operation '+command,call('claimant',command,data,409)['code']=='42501')
        check('student outcome report exposes no provider records',call('claimant','outcomes')['rows']==[])
        for profile, provider in [('event_member',2),('cafe_member',1),('unit_member',3),('claimant',None),('second_claimant',None),('cafe_member',1),('claimant',None)]:
            context=call(profile,'context')['rows'][0]['context']
            check('repeated profile context stays scoped '+profile+' step '+str(len(results)),
                  [m['provider_id'] for m in context['memberships']]==([provider] if provider else [])
                  and (provider is not None or not context['batches'] and not context['pending']))
        with psycopg.connect(dbname=config['connection']['dbname'],autocommit=True) as db:
            db.execute('DELETE FROM provider_membership WHERE user_id=10')
            check('revoked member cannot publish with an old source',call('cafe_member','publish',fields,409)['code']=='42501')
            check('revoked member outcome data cleared',call('cafe_member','outcomes')['rows']==[])
            db.execute("INSERT INTO provider_membership VALUES(1,10,'STAFF')")
            check('STAFF regains same provider workflow scope as MANAGER',call('cafe_member','context')['rows'][0]['context']['memberships'][0]['member_role']=='STAFF')
        status='PASS'
except BaseException as exc:
    error=str(exc)
    raise
finally:
    if server:server.shutdown();server.server_close()
    if config:
        with psycopg.connect(dbname=os.environ.get('PGDATABASE','postgres'),autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(config['connection']['dbname'])))
            for profile in config['profiles'].values():admin.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(profile['user'])))
    files=[ROOT/'database/01_schema.sql',ROOT/'backend/app.py',ROOT/'backend/web_app.py',Path(__file__),*sorted(p for p in (ROOT/'frontend').rglob('*') if p.is_file())]
    report={'status':status,'generated_at_utc':datetime.now(timezone.utc).isoformat(),'passed':len(results),'results':results,'error':error,'sha256':{str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    Path(__file__).with_name('Web_Check_Results.json').write_text(json.dumps(report,indent=2))
print(json.dumps({'status':status,'passed':len(results)}))
