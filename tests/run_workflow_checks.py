"""Create an isolated test database and restricted LOGINs, test R1-R12, then clean up.
Requires an administrative PGUSER on a local test PostgreSQL instance.
Never targets an existing database. Set PGHOST/PGPORT/PGUSER and optionally PG_BIN.
"""
from pathlib import Path
import subprocess, os, json, uuid, time, hashlib, shutil, secrets
from datetime import datetime, timezone

HERE=Path(__file__).resolve().parent
PSQL_NAME='psql.exe' if os.name=='nt' else 'psql'
PSQL=str(Path(os.environ['PG_BIN'])/PSQL_NAME) if os.environ.get('PG_BIN') else shutil.which(PSQL_NAME)
if not PSQL:
    raise SystemExit('PostgreSQL psql was not found. Add it to PATH or set PG_BIN to its directory.')
HOST=os.environ.get('PGHOST','127.0.0.1'); PORT=os.environ.get('PGPORT','5432')
ADMIN=os.environ.get('PGUSER','postgres')
TAG='csft_'+uuid.uuid4().hex[:9]; DB=TAG
USERS=[1,2,10,11,12,13,14,15,16,17]
ROLES={u:f'{TAG}_u{u}' for u in USERS}
ROLE_PASSWORDS={role:secrets.token_urlsafe(24) for role in ROLES.values()}
RESULTS=[]; created_roles=[]; database_created=False
REPORT=HERE/'Workflow_Check_Results.json'
SERVER_VERSION=None

def write_report(status,error=None):
    files=[HERE.parent/'database/01_schema.sql',Path(__file__).resolve(),
           *sorted(HERE.glob('*.sql'))]
    stamp=datetime.now(timezone.utc)
    report={'checked_on':stamp.date().isoformat(),'generated_at_utc':stamp.isoformat(),
            'status':status,'database_engine':'PostgreSQL','server_version':SERVER_VERSION,'passed':len(RESULTS),
            'results':RESULTS,'error':error,
            'sha256':{p.relative_to(HERE.parent).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
            'scope':'Restricted LOGIN workflow API. Owner/admin fixtures are trusted setup.'}
    REPORT.write_text(json.dumps(report,indent=2),encoding='utf-8')

def command(user=ADMIN,db=DB):
    return [PSQL,'-h',HOST,'-p',PORT,'-U',str(user),'-d',db,
            '-w','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-v','VERBOSITY=verbose']

def connection_env(user):
    env=os.environ.copy()
    if user in ROLE_PASSWORDS:
        env['PGPASSWORD']=ROLE_PASSWORDS[user]
    return env
def run(sql,user=ADMIN,db=DB,ok=True):
    p=subprocess.run(command(user,db),input=sql,text=True,encoding='utf-8',capture_output=True,timeout=25,env=connection_env(user))
    if ok and p.returncode:raise AssertionError(p.stderr+'\nSQL: '+sql[:1000])
    return p
def scalar(sql):return run(sql).stdout.strip().splitlines()[-1]
def fixture():
    run('DROP TRIGGER IF EXISTS csf_test_fail ON public.reservation; '
        'TRUNCATE public.user_account,public.provider,public.provider_membership,public.pickup_location,'
        'public.food_source,public.food_batch,public.reservation,public.pickup_record,'
        'public.payment_record,public.batch_disposition RESTART IDENTITY CASCADE;\n'
        +(HERE/'04_Workflow_Fixtures.sql').read_text(encoding='utf-8'))
    run('\n'.join(f"UPDATE public.user_account SET login_name='{role}' WHERE user_id={u};" for u,role in ROLES.items()))
def test(name,actor,sql,error=None,contains=None,verify=None,prepare=None,output_check=None):
    fixture()
    if prepare:run(prepare)
    p=run(sql,ROLES[actor],ok=False)
    if error:
        assert p.returncode!=0 and error in p.stderr,(name,p.stdout,p.stderr)
        if contains:assert contains in p.stderr,(name,p.stderr)
    else:assert p.returncode==0,(name,p.stderr)
    if verify:assert scalar(verify)=='t',(name,scalar(verify))
    if output_check:assert output_check(p.stdout.strip()),(name,p.stdout)
    RESULTS.append({'test':name,'result':'PASS','rejected':bool(error)})
def parallel(name,actor1,actor2,sql1,sql2,error,verify):
    fixture()
    run('TRUNCATE public.reservation,public.pickup_record,public.payment_record,public.batch_disposition RESTART IDENTITY CASCADE;')
    if name=='quota race':
        # Batches 8, 1 and 2 share the same timestamp expression in the fixture.
        # Batch 7 is deliberately in the future and can cross the Sydney midnight.
        run("INSERT INTO public.reservation(user_id,batch_id,quantity) VALUES (1,8,1);")
        assert scalar("SELECT count(DISTINCT (pickup_start AT TIME ZONE 'Australia/Sydney')::date)=1 FROM food_batch WHERE batch_id IN (8,1,2);")=='t'
    if name=='disposition race':
        run('UPDATE public.food_batch SET total_portions=1 WHERE batch_id=5;')
    if name=='withdrawal cutoff race':
        run("UPDATE food_batch SET pickup_end=clock_timestamp()+interval '2 seconds' WHERE batch_id=1;")
    env=connection_env(ROLES[actor1]);env['PGAPPNAME']=TAG+'_first'
    first=subprocess.Popen(command(ROLES[actor1]),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           text=True,encoding='utf-8',env=env)
    first.stdin.write('BEGIN; '+sql1+';\n');first.stdin.flush()
    second=None
    try:
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if scalar(f"SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE application_name='{TAG}_first' AND state='idle in transaction');")=='t':break
            if first.poll() is not None:raise AssertionError(first.communicate())
            time.sleep(.03)
        else:raise AssertionError('First transaction did not reach its controlled hold')
        env2=connection_env(ROLES[actor2]);env2['PGAPPNAME']=TAG+'_second'
        second=subprocess.Popen(command(ROLES[actor2]),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                text=True,encoding='utf-8',env=env2)
        second.stdin.write(sql2+';\n');second.stdin.close();second.stdin=None
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            blocked=scalar(f"SELECT EXISTS(SELECT 1 FROM pg_stat_activity s CROSS JOIN pg_stat_activity f WHERE s.application_name='{TAG}_second' AND f.application_name='{TAG}_first' AND s.wait_event_type='Lock' AND f.pid=ANY(pg_blocking_pids(s.pid)));")
            if blocked=='t':break
            if second.poll() is not None:raise AssertionError((name,'second never waited on first',second.communicate()))
            time.sleep(.03)
        else:raise AssertionError((name,'did not observe second blocked by first'))
        if name=='withdrawal cutoff race':
            deadline=time.monotonic()+5
            while scalar('SELECT clock_timestamp()>=pickup_end FROM food_batch WHERE batch_id=1;')!='t':
                if time.monotonic()>deadline:raise AssertionError('Cutoff not reached')
                time.sleep(.02)
        first.stdin.write('COMMIT;\n');first.stdin.close();first.stdin=None
        stdout,stderr=first.communicate(timeout=10)
        second_stdout,second_stderr=second.communicate(timeout=10)
        assert first.returncode==0,(name,stderr)
        assert second.returncode!=0 and error in second_stderr,(name,second_stdout,second_stderr)
        assert scalar(verify)=='t',(name,scalar(verify))
        RESULTS.append({'test':name,'result':'PASS','rejected':True,'sessions':2,'lock_wait_observed':True})
    finally:
        if second is not None and second.poll() is None:second.terminate();second.wait(timeout=10)
        if first.poll() is None:first.terminate();first.wait(timeout=10)

write_report('RUNNING')
try:
    run(f'CREATE DATABASE {DB};',db='postgres');database_created=True
    SERVER_VERSION=scalar('SHOW server_version;')
    run((HERE.parent/'database/01_schema.sql').read_text(encoding='utf-8'))
    for role in ROLES.values():
        # token_urlsafe produces only SQL-literal-safe letters, digits, '-' and '_'.
        # Pass the generated password through stdin, never a command-line argument.
        run(f"CREATE ROLE {role} LOGIN PASSWORD '{ROLE_PASSWORDS[role]}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;")
        created_roles.append(role)
        run(f'GRANT campus_surplus_user TO {role};')

    # Existing DDL and read-query checks remain useful, using historical administrator fixtures.
    run((HERE/'01_Synthetic_Data.sql').read_text(encoding='utf-8'))
    run((HERE/'02_Constraint_Checks.sql').read_text(encoding='utf-8'))
    p=run((HERE/'03_Read_Query_Checks.sql').read_text(encoding='utf-8'))
    lines=p.stdout.strip().splitlines()
    assert len(lines)==3,lines
    q1=lines[0].split('|')
    assert q1[0]=='40' and q1[2]=='EVENT' and q1[-1]=='5',lines
    assert lines[1]=='2|0' and lines[2]=='42|Closed event meals|10|6|3|0|1',lines
    RESULTS.append({'test':'21 declarative negative checks and Q1/Q2/Q5 historical reads','result':'PASS'})

    # Trusted setup inserts locations. Test CHECKs as owner so permission errors
    # cannot masquerade as successful validation of these text requirements.
    for field in ('building_name','room_or_spot','directions'):
        for kind,literal in [('empty',"''"),('spaces',"'   '"),('tabs and newline',"E'\\t\\n'")]:
            values=[literal if column==field else "'Valid location detail'" for column in ('building_name','room_or_spot','directions')]
            p=run('INSERT INTO public.pickup_location(building_name,room_or_spot,directions) VALUES ('+','.join(values)+');',ok=False)
            assert p.returncode!=0 and '23514' in p.stderr,(field,kind,p.stderr)
            RESULTS.append({'test':f'D1 location {field} rejects {kind}','result':'PASS','rejected':True})

    for table,field in [('user_account','display_name'),('provider','name'),('user_account','email')]:
        assert scalar(f'SELECT count(*)>0 FROM public.{table};')=='t'
        for kind,literal in [('empty',"''"),('tab',"E'\\t'"),('newline',"E'\\n'")]:
            p=run(f'UPDATE public.{table} SET {field}={literal};',ok=False)
            assert p.returncode!=0 and '23514' in p.stderr,(table,field,kind,p.stderr)
            RESULTS.append({'test':f'D1 {table}.{field} rejects {kind}','result':'PASS','rejected':True})

    test('valid reservation and bound identity',2,"SET app.user_id='1'; SELECT public.csf_reserve(1,1);",
         verify="SELECT EXISTS(SELECT 1 FROM reservation WHERE user_id=2 AND batch_id=1) AND (SELECT count(*) FROM reservation WHERE user_id=1)=1;")
    test('valid free publication',10,"SELECT public.csf_publish_batch(1,1,'New free food',2,0,NULL,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",
         verify="SELECT EXISTS(SELECT 1 FROM food_batch WHERE title='New free food' AND unit_price=0);")
    test('valid paid publication',10,"SELECT public.csf_publish_batch(2,1,'New discounted food',2,4,10,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",
         verify="SELECT count(*)=1 AND bool_and(source_id=2 AND total_portions=2 AND unit_price=4 AND reference_price=10 AND handling_notes='Keep chilled') FROM food_batch WHERE title='New discounted food';")
    test('documented prototype permits eligible staff self-collection',10,'SELECT public.csf_reserve(1,1); SELECT public.csf_collect(7);',
         verify="SELECT EXISTS(SELECT 1 FROM reservation r JOIN pickup_record k USING(reservation_id) WHERE r.reservation_id=7 AND r.user_id=10 AND k.confirmed_by=10 AND r.status='COLLECTED');")
    test('documented event times do not impose a fixed pickup delay',10,"SELECT public.csf_publish_batch(1,1,'Later pickup',1,0,NULL,now()+interval '10 days',now()+interval '10 days 1 hour',now()+interval '10 days 2 hours','Provider-assessed synthetic example');",
         verify="SELECT count(*)=1 AND bool_and(pickup_start>=(now()+interval '9 days')) FROM food_batch WHERE title='Later pickup';")
    test('valid cancellation releases quota',1,"SELECT public.csf_cancel(1);",
         verify="SELECT status='CANCELLED' AND public.csf_used(1,(SELECT (pickup_start AT TIME ZONE 'Australia/Sydney')::date FROM food_batch WHERE batch_id=1))=0 FROM reservation WHERE reservation_id=1;")
    test('valid free collection',10,"SELECT public.csf_collect(1);",
         verify="SELECT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=1) AND NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=1) AND (SELECT status='COLLECTED' FROM reservation WHERE reservation_id=1);")
    test('valid paid collection',10,"SELECT public.csf_collect(2,4,'CARD');",
         verify="SELECT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=2 AND amount_paid=4 AND recorded_by=10) AND EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=2) AND (SELECT status='COLLECTED' FROM reservation WHERE reservation_id=2);")
    test('whole-booking payment fits legal unit-price range',10,"SELECT public.csf_collect(2,120000000,'CARD');",
         prepare='UPDATE food_batch SET unit_price=60000000,reference_price=70000000 WHERE batch_id=2; UPDATE reservation SET quantity=2 WHERE reservation_id=2;',
         verify="SELECT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=2 AND amount_paid=120000000) AND EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=2) AND (SELECT status='COLLECTED' FROM reservation WHERE reservation_id=2);")
    test('withdrawal cancels pending and preserves collected history',10,"SELECT public.csf_withdraw(1);",
         prepare="INSERT INTO reservation(reservation_id,user_id,batch_id,quantity,status) VALUES(102,10,1,1,'COLLECTED'); INSERT INTO pickup_record VALUES(102,10,now());",
         verify="SELECT (SELECT status='WITHDRAWN' FROM food_batch WHERE batch_id=1) AND (SELECT status='CANCELLED' FROM reservation WHERE reservation_id=1) AND (SELECT status='COLLECTED' FROM reservation WHERE reservation_id=102) AND EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=102);")
    test('expiry produces NO_SHOW and keeps quota',10,"SELECT public.csf_close_batch(3);",
         verify="SELECT (SELECT status='NO_SHOW' FROM reservation WHERE reservation_id=4) AND (SELECT status='CLOSED' FROM food_batch WHERE batch_id=3) AND public.csf_used(15,(SELECT (pickup_start AT TIME ZONE 'Australia/Sydney')::date FROM food_batch WHERE batch_id=3))>=1;")
    test('valid disposition and exact balance',10,"SELECT public.csf_dispose(5,2,'DONATED_OTHER');",
         verify="SELECT sum(quantity)=2 FROM batch_disposition WHERE batch_id=5;")
    test('unknown recorded separately from unaccounted',10,"DO $$ BEGIN PERFORM public.csf_dispose(5,1,'UNKNOWN'); END $$; SELECT batch_id,total_portions,collected_portions,disposition_portions,recorded_unknown_portions,unaccounted_portions FROM public.csf_outcome_report() WHERE batch_id=5;",
         output_check=lambda s:s=='5|4|2|1|1|1')

    test('R1 missing location',10,"SELECT public.csf_publish_batch(1,999,'x',1,0,NULL,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",'23503')
    test('R2 suspended claimant',12,'SELECT public.csf_reserve(1,1);','42501')
    test('R2 ineligible claimant',13,'SELECT public.csf_reserve(1,1);','42501')
    test('R2 other-provider pickup',11,'SELECT public.csf_collect(1);','42501')
    test('R2 suspended staff pickup',10,'SELECT public.csf_collect(1);','42501',prepare="UPDATE user_account SET account_status='SUSPENDED' WHERE user_id=10;")
    test('R2 other-provider publication',11,"SELECT public.csf_publish_batch(1,1,'x',1,0,NULL,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",'42501')
    test('R2 other-provider disposition',11,"SELECT public.csf_dispose(5,1,'COMPOSTED');",'42501')
    test('R2 other-provider withdrawal',11,'SELECT public.csf_withdraw(1);','42501')
    test('R2 other-provider closure',11,'SELECT public.csf_close_batch(3);','42501',
         verify="SELECT (SELECT status='OPEN' FROM food_batch WHERE batch_id=3) AND (SELECT status='CONFIRMED' FROM reservation WHERE reservation_id=4);")
    test('R2 unbound login',1,'SELECT public.csf_reserve(1,1);','42501',prepare='UPDATE user_account SET login_name=NULL WHERE user_id=1;')
    test('R3 fractional quantity',2,'SELECT public.csf_reserve(1,1.5);','22023')
    test('R3 zero quantity',2,'SELECT public.csf_reserve(1,0);','22023')
    test('R3 invalid publication time',10,"SELECT public.csf_publish_batch(1,1,'x',1,0,NULL,now()-interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",'23514')
    test('R3 blank batch title rejected',10,"SELECT public.csf_publish_batch(1,1,E' \\t\\n',1,0,NULL,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",'23514')
    test('R3 blank handling notes rejected',10,"SELECT public.csf_publish_batch(1,1,'Meal',1,0,NULL,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours',E' \\t\\n');",'23514')
    test('R4 invalid discounted price',10,"SELECT public.csf_publish_batch(2,1,'x',1,10,10,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",'23514')
    test('R4 non-cent price rejected before rounding',10,"SELECT public.csf_publish_batch(2,1,'x',1,4.001,10,now()+interval '1 hour',now()+interval '2 hours',now()+interval '3 hours','Keep chilled');",'22023')
    test('R6 cross-provider quota',1,'SELECT public.csf_reserve(2,2);','23514',contains='R6:')
    test('R7 sold-out batch',2,'SELECT public.csf_reserve(8,1);','23514',contains='R7:')
    for bid,label in [(3,'expired'),(4,'withdrawn'),(5,'closed'),(6,'unpublished')]:
        test('R7 '+label+' batch',2,f'SELECT public.csf_reserve({bid},1);','23514',contains='R7:')
    test('R8 duplicate reservation',1,'SELECT public.csf_reserve(1,1);','23505')
    test('R8 cancelled cannot rebook same batch',1,'SELECT public.csf_cancel(1); SELECT public.csf_reserve(1,1);','23505')
    test('R8 NO_SHOW counts toward quota',1,'SELECT public.csf_reserve(2,1);','23514',contains='R6:',prepare="UPDATE reservation SET status='NO_SHOW',quantity=2 WHERE reservation_id=1;")
    test('R9 expired cancellation',15,'SELECT public.csf_cancel(4);','23514')
    test('R9 collected cancellation',16,'SELECT public.csf_cancel(6);','23514')
    test('R9 other-user cancellation',2,'SELECT public.csf_cancel(1);','42501')
    test('R9 premature expiry',10,'SELECT public.csf_close_batch(1);','23514')
    test('R10 wrong payment amount',10,"SELECT public.csf_collect(2,1,'CASH');",'23514')
    test('R10 missing paid amount',10,'SELECT public.csf_collect(2);','23514')
    test('R10 free payment rejected',10,"SELECT public.csf_collect(1,1,'CASH');",'23514')
    test('R10 invalid payment method',10,"SELECT public.csf_collect(2,4,'WIRE');",'23514')
    test('R10 early pickup',10,'SELECT public.csf_collect(5);','23514')
    test('R10 late pickup',10,'SELECT public.csf_collect(4);','23514')
    test('R10 duplicate pickup',10,'SELECT public.csf_collect(6);','23514')
    test('R11 withdrawn blocks pickup',10,'SELECT public.csf_withdraw(1); SELECT public.csf_collect(1);','23514')
    test('R9 expired withdrawal cannot release allowance',10,'SELECT public.csf_withdraw(3);','23514',contains='R9/R11:',
         prepare='DELETE FROM reservation WHERE reservation_id=5;',
         verify="SELECT (SELECT status='OPEN' FROM food_batch WHERE batch_id=3) AND (SELECT status='CONFIRMED' FROM reservation WHERE reservation_id=4) AND public.csf_used(15,(SELECT (pickup_start AT TIME ZONE 'Australia/Sydney')::date FROM food_batch WHERE batch_id=3))=1;")
    test('R11 closed batch with disposition cannot be withdrawn',10,'SELECT public.csf_withdraw(5);','23514',contains='R11:',
         prepare="INSERT INTO batch_disposition(batch_id,quantity,method,recorded_by) VALUES(5,1,'COMPOSTED',10);",
         verify="SELECT (SELECT status='CLOSED' FROM food_batch WHERE batch_id=5) AND (SELECT sum(quantity)=1 FROM batch_disposition WHERE batch_id=5);")
    test('R11 repeated withdrawal rejected',10,'SELECT public.csf_withdraw(1); SELECT public.csf_withdraw(1);','23514',contains='R11:',
         verify="SELECT (SELECT status='WITHDRAWN' FROM food_batch WHERE batch_id=1) AND (SELECT status='CANCELLED' FROM reservation WHERE reservation_id=1);")
    test('R9 repeated closure rejected',10,'SELECT public.csf_close_batch(3); SELECT public.csf_close_batch(3);','23514',contains='R9/R11:',
         verify="SELECT (SELECT status='CLOSED' FROM food_batch WHERE batch_id=3) AND (SELECT status='NO_SHOW' FROM reservation WHERE reservation_id=4);")
    test('R9 closed NO_SHOW cannot be cancelled by withdrawal',10,'SELECT public.csf_close_batch(3); SELECT public.csf_withdraw(3);','23514',contains='R11:',
         prepare='DELETE FROM reservation WHERE reservation_id=5;',
         verify="SELECT (SELECT status='CLOSED' FROM food_batch WHERE batch_id=3) AND (SELECT status='NO_SHOW' FROM reservation WHERE reservation_id=4) AND public.csf_used(15,(SELECT (pickup_start AT TIME ZONE 'Australia/Sydney')::date FROM food_batch WHERE batch_id=3))=1;")
    test('R11 withdrawn is terminal even for close operation',10,'SELECT public.csf_close_batch(4);','23514',contains='R9/R11:',
         verify="SELECT status='WITHDRAWN' FROM food_batch WHERE batch_id=4;")
    test('R2 MANAGER has same workflow permission as STAFF',10,'SELECT public.csf_withdraw(1);',
         prepare="UPDATE provider_membership SET member_role='MANAGER' WHERE provider_id=1 AND user_id=10;",
         verify="SELECT status='WITHDRAWN' FROM food_batch WHERE batch_id=1;")
    test('R12 too many disposition portions',10,"SELECT public.csf_dispose(5,3,'COMPOSTED');",'23514')
    test('R12 open disposition',10,"SELECT public.csf_dispose(1,1,'COMPOSTED');",'23514')
    test('R12 pending disposition',10,"SELECT public.csf_dispose(5,1,'COMPOSTED');",'23514',prepare="INSERT INTO reservation(user_id,batch_id,quantity) VALUES(2,5,1);")
    test('R12 invalid destination',10,"SELECT public.csf_dispose(5,1,'INVALID');",'23514')

    for table in ['user_account','provider','provider_membership','pickup_location','food_source','food_batch','reservation','pickup_record','payment_record','batch_disposition']:
        test('direct DELETE denied on '+table,10,f'DELETE FROM public.{table};','42501')
    for column,value in [('unit_price','5'),('total_portions','7'),('source_id','2'),('pickup_end',"pickup_end+interval '5 minutes'")]:
        test('R5 direct change denied '+column,10,f'UPDATE public.food_batch SET {column}={value} WHERE batch_id=2;','42501')
    test('direct status forgery denied',10,"UPDATE public.reservation SET status='COLLECTED' WHERE reservation_id=1;",'42501')
    test('direct pickup forgery denied',10,'INSERT INTO public.pickup_record(reservation_id,confirmed_by) VALUES(1,10);','42501')
    test('private allowance helper denied',1,'SELECT public.csf_used(2,current_date);','42501')
    test('login mapping change denied',1,f"UPDATE public.user_account SET login_name='{ROLES[1]}' WHERE user_id=10;",'42501')
    test('helper shadowing denied in public',1,"CREATE FUNCTION public.evil() RETURNS int LANGUAGE sql AS 'SELECT 1';",'42501')
    test('unsupported isolation rejected',2,'BEGIN ISOLATION LEVEL REPEATABLE READ; SELECT public.csf_reserve(1,1); COMMIT;','25000')
    test('temporary table cannot shadow protected data',2,"CREATE TEMP TABLE food_batch(batch_id bigint); SELECT public.csf_reserve(1,1);",
         verify='SELECT EXISTS(SELECT 1 FROM reservation WHERE user_id=2 AND batch_id=1);')

    injection="""CREATE OR REPLACE FUNCTION public.csf_test_failure() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'injected status failure'; END $$;
    CREATE TRIGGER csf_test_fail BEFORE UPDATE ON public.reservation FOR EACH ROW
    WHEN (NEW.status='COLLECTED') EXECUTE FUNCTION public.csf_test_failure();"""
    test('atomic rollback after payment and pickup inserts',10,"SELECT public.csf_collect(2,4,'CASH');",'P0001',prepare=injection,
         verify="SELECT NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=2) AND NOT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=2) AND (SELECT status='CONFIRMED' FROM reservation WHERE reservation_id=2);")
    test('outer transaction rollback restores collection',10,"BEGIN; SELECT public.csf_collect(2,4,'CASH'); ROLLBACK;",
         verify="SELECT NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=2) AND NOT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=2) AND (SELECT status='CONFIRMED' FROM reservation WHERE reservation_id=2);")
    test('Q1 available batch IDs and stock',2,'SELECT batch_id,available_portions FROM public.csf_available_batches() ORDER BY batch_id;',output_check=lambda s:s.splitlines()==['1|3','2|3','7|3'])
    test('Q1 provides handling and pickup details without direct table reads',2,"SELECT directions,handling_notes,safe_until>=pickup_end,reference_price FROM public.csf_available_batches() WHERE batch_id=2;",output_check=lambda s:s=='Synthetic only|Synthetic handling|t|10.00')
    test('own reservations hide other users',2,'SELECT reservation_id FROM public.csf_my_reservations();',output_check=lambda s:s=='2')
    test('R2 revoked eligibility retains own reservation access',2,'SELECT reservation_id FROM public.csf_my_reservations();',
         prepare='UPDATE user_account SET can_claim=false WHERE user_id=2;',output_check=lambda s:s=='2')
    test('R2 revoked eligibility permits timely own cancellation',1,'SELECT public.csf_cancel(1);',
         prepare='UPDATE user_account SET can_claim=false WHERE user_id=1;',
         verify="SELECT status='CANCELLED' FROM reservation WHERE reservation_id=1;")
    test('sold-out booking retains pickup details through own API',2,
         "SELECT count(*) FROM public.csf_available_batches() WHERE batch_id=2; SELECT directions,handling_notes,safe_until>=pickup_end,unit_price,reference_price FROM public.csf_my_reservations() WHERE reservation_id=2;",
         prepare='UPDATE food_batch SET total_portions=1 WHERE batch_id=2;',
         output_check=lambda s:s.splitlines()==['0','Synthetic only|Synthetic handling|t|4.00|10.00'])
    test('Q2 own quota query',1,"SELECT * FROM public.csf_daily_allowance((SELECT (pickup_start AT TIME ZONE 'Australia/Sydney')::date FROM public.csf_my_reservations() WHERE reservation_id=1));",output_check=lambda s:s=='1|1')
    test('different Sydney pickup dates have separate allowances in UTC session',2,"SET TIME ZONE 'UTC'; SELECT public.csf_reserve(1,2); SELECT public.csf_reserve(2,2);",
         prepare="TRUNCATE reservation,pickup_record,payment_record RESTART IDENTITY CASCADE; UPDATE food_batch SET pickup_start=(((now() AT TIME ZONE 'Australia/Sydney')::date+batch_id::integer)+TIME '12:00') AT TIME ZONE 'Australia/Sydney',pickup_end=(((now() AT TIME ZONE 'Australia/Sydney')::date+batch_id::integer)+TIME '13:00') AT TIME ZONE 'Australia/Sydney',safe_until=(((now() AT TIME ZONE 'Australia/Sydney')::date+batch_id::integer)+TIME '14:00') AT TIME ZONE 'Australia/Sydney' WHERE batch_id IN (1,2);",
         verify="SELECT count(*)=2 AND bool_and(public.csf_used(2,d)=2) FROM (SELECT DISTINCT (b.pickup_start AT TIME ZONE 'Australia/Sydney')::date d FROM reservation r JOIN food_batch b USING(batch_id) WHERE r.user_id=2) days;")
    test('Q5 provider-scope report',11,'SELECT * FROM public.csf_outcome_report();',output_check=lambda s:s=='')
    test('Q5 correct balance',10,'SELECT batch_id,total_portions,collected_portions,disposition_portions,recorded_unknown_portions,unaccounted_portions FROM public.csf_outcome_report() ORDER BY batch_id;',output_check=lambda s:s.splitlines()==['4|4|0|0|0|4','5|4|2|0|0|2'])

    parallel('stock race',1,2,'SELECT public.csf_reserve(8,1)','SELECT public.csf_reserve(8,1)','R7:',
             'SELECT count(*)=1 AND sum(quantity)=1 FROM reservation WHERE batch_id=8;')
    parallel('quota race',1,1,'SELECT public.csf_reserve(1,1)','SELECT public.csf_reserve(2,1)','R6:',
             'SELECT sum(quantity)=2 FROM reservation WHERE user_id=1;')
    parallel('disposition race',10,17,"SELECT public.csf_dispose(5,1,'COMPOSTED')","SELECT public.csf_dispose(5,1,'COMPOSTED')",'R12:',
             'SELECT count(*)=1 AND sum(quantity)=1 FROM batch_disposition WHERE batch_id=5;')
    parallel('withdrawal cutoff race',1,10,'SELECT public.csf_reserve(1,1)','SELECT public.csf_withdraw(1)','R9/R11:',
             "SELECT (SELECT status='OPEN' FROM food_batch WHERE batch_id=1) AND (SELECT count(*)=1 AND bool_and(status='CONFIRMED') FROM reservation WHERE batch_id=1);")
except BaseException as exc:
    write_report('FAIL',str(exc))
    raise
finally:
    cleanup_errors=[]
    for stmt in ([f'DROP DATABASE {DB} WITH (FORCE);'] if database_created else [])+[f'DROP ROLE {role};' for role in created_roles]:
        p=run(stmt,db='postgres',ok=False)
        if p.returncode:cleanup_errors.append(p.stderr)
    if cleanup_errors:
        write_report('FAIL','Test cleanup failed: '+'\n'.join(cleanup_errors))
        raise RuntimeError('Test cleanup failed')
write_report('PASS')
print(json.dumps({'passed':len(RESULTS),'concurrency_scenarios':sum(r.get('sessions')==2 for r in RESULTS),'rollback_scenarios':2,'lock_waits_observed':sum(r.get('lock_wait_observed',False) for r in RESULTS)}))
