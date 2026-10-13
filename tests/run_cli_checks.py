"""Fresh demo installation and real Python CLI/driver integration checks.
Requires a disposable PostgreSQL instance and admin PG* settings.
Creates only a new random database and logins, then removes those objects.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.setup_demo import create_demo

RESULTS=[]
report=Path(__file__).with_name('CLI_Check_Results.json')
config=None
admin_options={'dbname':os.environ.get('PGDATABASE','postgres')}


def check(name, condition):
    assert condition,name
    RESULTS.append({'test':name,'result':'PASS'})


with tempfile.TemporaryDirectory(prefix='csf_cli_') as temp:
    config_path=Path(temp)/'connection.json'
    status='FAILED'; error=None
    try:
        check('all documented Python module entry points start',all(
            subprocess.run([sys.executable,'-m',module,'--help'],cwd=ROOT,
                           capture_output=True,timeout=25).returncode == 0
            for module in ('backend.app','backend.web_app','backend.setup_demo')))
        config=create_demo(config_path,admin_options=admin_options)
        def cli(profile,command,ok=True,expected=None,stdin=None):
            result=subprocess.run([sys.executable,'-m','backend.app','--config',str(config_path),'--profile',profile,'--json',*command],
                                  cwd=ROOT,input=stdin,text=True,encoding='utf-8',capture_output=True,timeout=25)
            if ok: assert result.returncode==0,(command,result.stderr)
            else:
                assert result.returncode!=0,(command,result.stdout)
                if expected: assert expected in result.stderr,(command,result.stderr)
            return result
        def rows(profile,command):return json.loads(cli(profile,command).stdout)
        with psycopg.connect(dbname=config['connection']['dbname'],autocommit=True) as db:
            check('fresh setup populates all ten tables',len(config['initial_counts'])==10 and all(config['initial_counts'].values()))
            try: create_demo(config_path,admin_options=admin_options)
            except ValueError: check('setup refuses existing config',True)
            else: raise AssertionError('Existing config was overwritten')
            try: create_demo(Path(temp)/'another.json',database=config['connection']['dbname'],admin_options=admin_options)
            except ValueError: check('setup refuses existing database',True)
            else: raise AssertionError('Existing DB was overwritten')
            available=rows('claimant',['browse'])
            context=rows('claimant',['context'])[0]['context']
            check('context exposes claimant sources without provider workspace',context['memberships']==[] and len(context['sources'])==4 and context['batches']==[])
            context=rows('cafe_member',['context'])[0]['context']
            check('context scopes provider batch list to owned sources',len(context['batches'])==4 and all(b['source_id'] in (1,4) for b in context['batches']))
            check('browse includes outlets and events with directions and safety notes',
                  {r['source_kind'] for r in available}=={'OUTLET','EVENT'} and all(r['directions'] and r['handling_notes'] for r in available))
            day=str(db.execute("SELECT (pickup_start AT TIME ZONE 'Australia/Sydney')::date FROM food_batch WHERE batch_id=1").fetchone()[0])
            check('initial daily allowance is two',rows('claimant',['allowance',day])[0]['remaining_portions']==2)
            paid=rows('claimant',['reserve','1','1'])[0]['reservation_id']
            free=rows('claimant',['reserve','2','1'])[0]['reservation_id']
            check('Decimal quantity binds to real reservation function',isinstance(paid,int) and isinstance(free,int))
            cli('claimant',['reserve','3','1'],False,'R6')
            check('cross-provider free and paid reservations share quota',rows('claimant',['allowance',day])[0]['remaining_portions']==0)
            cli('cafe_member',['collect',str(paid),'--amount','4.49','--method','CARD'],False,'R10')
            check('wrong amount has no payment or pickup',db.execute('SELECT NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=%s) AND NOT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=%s)',(paid,paid)).fetchone()[0])
            cli('event_member',['collect',str(paid),'--amount','4.50','--method','CARD'],False,'R2')
            check('other provider cannot collect',True)
            # Fail after payment and pickup inserts, at the reservation update.
            db.execute("CREATE FUNCTION csf_cli_inject() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'injected CLI rollback'; END $$;")
            db.execute('CREATE TRIGGER csf_cli_inject BEFORE UPDATE ON reservation FOR EACH ROW EXECUTE FUNCTION csf_cli_inject()')
            cli('cafe_member',['collect',str(paid),'--amount','4.50','--method','CARD'],False,'injected CLI rollback')
            check('driver rolls back payment, pickup and status after injected late failure',db.execute("SELECT r.status='CONFIRMED' AND NOT EXISTS(SELECT 1 FROM payment_record p WHERE p.reservation_id=r.reservation_id) AND NOT EXISTS(SELECT 1 FROM pickup_record k WHERE k.reservation_id=r.reservation_id) FROM reservation r WHERE r.reservation_id=%s",(paid,)).fetchone()[0])
            db.execute('DROP TRIGGER csf_cli_inject ON reservation'); db.execute('DROP FUNCTION csf_cli_inject()')
            cli('cafe_member',['collect',str(paid),'--amount','4.50','--method','CARD'])
            check('exact Decimal payment commits all three records',db.execute("SELECT r.status='COLLECTED' AND p.amount_paid=4.50 FROM reservation r JOIN pickup_record k USING(reservation_id) JOIN payment_record p USING(reservation_id) WHERE reservation_id=%s",(paid,)).fetchone()[0])
            cli('event_member',['collect',str(free)])
            check('free collection creates no payment',db.execute('SELECT EXISTS(SELECT 1 FROM pickup_record WHERE reservation_id=%s) AND NOT EXISTS(SELECT 1 FROM payment_record WHERE reservation_id=%s)',(free,free)).fetchone()[0])
            check('mine contains both collected bookings',all(r['status']=='COLLECTED' for r in rows('claimant',['mine']) if r['reservation_id'] in (paid,free)))
            cancelled=rows('second_claimant',['reserve','3','1'])[0]['reservation_id']
            cli('second_claimant',['cancel',str(cancelled)])
            check('cancellation releases quota',rows('second_claimant',['allowance',day])[0]['remaining_portions']==2)
            cli('second_claimant',['reserve','3','1'],False,'R8'); check('cancelled history prevents duplicate rebooking',True)
            cli('second_claimant',['reserve','8','1'])
            cli('cafe_member',['withdraw','8'])
            check('withdrawal cancels pending reservation',db.execute("SELECT r.status='CANCELLED' AND b.status='WITHDRAWN' FROM reservation r JOIN food_batch b USING(batch_id) WHERE r.user_id=2 AND b.batch_id=8").fetchone()[0])
            cli('cafe_member',['withdraw','8'],False,'R11'); check('repeated withdrawal rejected',True)
            cli('event_member',['withdraw','4'],False,'cutoff'); check('expired withdrawal rejected',True)
            cli('cafe_member',['close','4'],False,'R2'); check('other provider cannot close batch',True)
            cli('event_member',['close','4'])
            check('expired close produces NO_SHOW',db.execute("SELECT status='NO_SHOW' FROM reservation WHERE reservation_id=1").fetchone()[0])
            before=rows('unit_member',['outcomes'])
            check('outcome aggregation preserves UNKNOWN and unaccounted separately',len(before)==1 and before[0]['unaccounted_portions']==3 and before[0]['recorded_unknown_portions']==1)
            cli('unit_member',['dispose','5','3','DONATED_OTHER'])
            check('fully accounted batch leaves outstanding report',rows('unit_member',['outcomes'])==[])
            cli('unit_member',['dispose','5','1','DISPOSED'],False,'R12'); check('over-disposition rejected',True)
            start=datetime.now(timezone.utc)+timedelta(minutes=10)
            publish=['publish','--source','1','--location','1','--title',"Demo ' quoted lunch",'--portions','3','--price','0.10','--reference','1.00',
                     '--start',start.isoformat(),'--end',(start+timedelta(hours=1)).isoformat(),'--safe',(start+timedelta(hours=2)).isoformat(),'--notes','Synthetic example']
            new=rows('cafe_member',publish)[0]['batch_id']
            check('publish binds quoted text and exact 0.10 Decimal',db.execute("SELECT title=%s AND unit_price=0.10 FROM food_batch WHERE batch_id=%s",("Demo ' quoted lunch",new)).fetchone()[0])
            cli('event_member',publish,False,'R2'); check('other provider cannot publish',True)
            fractional=publish.copy(); fractional[fractional.index('--portions')+1]='1.5'
            cli('cafe_member',fractional,False,'positive integer'); check('fractional portions rejected without truncation',True)
            overprecise=publish.copy(); overprecise[overprecise.index('--price')+1]='0.101'
            cli('cafe_member',overprecise,False,'two decimals'); check('overprecise price rejected without rounding',True)
            invalid=publish.copy(); invalid[invalid.index('--price')+1]='NaN'
            cli('cafe_member',invalid,False,'finite'); check('nonfinite amount rejected at CLI input',True)
            invalid=publish.copy(); invalid[invalid.index('--start')+1]='2026-10-25T12:00'
            cli('cafe_member',invalid,False,'timezone'); check('ambiguous local time rejected',True)
            cli('suspended',['browse'],False,'R2'); check('suspended login rejected',True)
            with psycopg.connect(**config['connection'],**config['profiles']['claimant'],autocommit=True) as restricted:
                try: restricted.execute("UPDATE food_batch SET unit_price=0")
                except psycopg.errors.InsufficientPrivilege: check('application login has no direct table DML',True)
                else: raise AssertionError('Direct DML permitted')
            menu=cli('second_claimant',['menu'],stdin='reserve 3 1\nmine\nquit\n')
            check('interactive menu recovers after rejected transaction', 'R8' in menu.stderr and 'CANCELLED' in menu.stdout)
        status='PASS'
    except Exception as exc:
        error=str(exc); raise
    finally:
        if config:
            with psycopg.connect(**admin_options,autocommit=True) as admin:
                admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(config['connection']['dbname'])))
                for profile in config['profiles'].values(): admin.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(profile['user'])))
        files=[ROOT/'backend/app.py',ROOT/'backend/setup_demo.py',ROOT/'database/01_schema.sql',ROOT/'database/02_demo_data.sql',Path(__file__)]
        report.write_text(json.dumps({'status':status,'generated_at_utc':datetime.now(timezone.utc).isoformat(),
                          'passed':len(RESULTS),'results':RESULTS,'error':error,
                          'sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}},indent=2),encoding='utf-8')
print(f'{len(RESULTS)} CLI integration checks PASS')
