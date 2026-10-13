"""Install into a NEW database only. Admin credentials come from libpq/PG*.

Creates random-password restricted demo logins. Writes a private config.
Never resets an existing database or overwrites an existing config.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import uuid
import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
DATABASE_DIR = ROOT / 'database'
PEOPLE = {'claimant':1, 'second_claimant':2, 'cafe_member':10,
          'event_member':11, 'unit_member':12, 'suspended':13}


def create_demo(config_path, database=None, admin_options=None):
    config_path = Path(config_path)
    if config_path.exists(): raise ValueError('Config already exists. Use a new file name.')
    options = dict(admin_options or {})
    options.setdefault('dbname', os.environ.get('PGDATABASE', 'postgres'))
    tag = 'csfd_' + uuid.uuid4().hex[:10]
    database = database or tag
    roles = []
    created = False
    with psycopg.connect(**options, autocommit=True) as admin:
        if admin.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,)).fetchone():
            raise ValueError('Database already exists. No changes made.')
        try:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database))); created = True
            db_options = dict(options, dbname=database)
            profiles = {}
            with psycopg.connect(**db_options, autocommit=True) as db:
                db.execute((DATABASE_DIR/'01_schema.sql').read_text(encoding='utf-8'))
                with db.transaction():
                    db.execute((DATABASE_DIR/'02_demo_data.sql').read_text(encoding='utf-8'))
                    for profile, user_id in PEOPLE.items():
                        role = tag+'_'+profile; password = secrets.token_urlsafe(24)
                        # SQL identifiers/literals are quoted, never string-interpolated.
                        db.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS').format(sql.Identifier(role),sql.Literal(password)))
                        db.execute(sql.SQL('GRANT campus_surplus_user TO {}').format(sql.Identifier(role)))
                        db.execute('UPDATE user_account SET login_name=%s WHERE user_id=%s',(role,user_id))
                        profiles[profile]={'user':role,'password':password}
                roles = [p['user'] for p in profiles.values()]
                counts = {t:db.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(t))).fetchone()[0]
                          for t in ('user_account','provider','provider_membership','pickup_location','food_source','food_batch','reservation','pickup_record','payment_record','batch_disposition')}
            config = {'connection':{'host':admin.info.host,'port':admin.info.port,'dbname':database},
                      'profiles':profiles,'synthetic':True,'initial_counts':counts}
            config_path.parent.mkdir(parents=True, exist_ok=True)
            with config_path.open('x', encoding='utf-8') as out: json.dump(config,out,indent=2)
            try: config_path.chmod(0o600)
            except OSError: pass
            return config
        except Exception:
            if created:
                admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(database)))
            for role in roles: admin.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
            raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=ROOT/'demo_config.json')
    parser.add_argument('--database',help='Optional NEW database name')
    args=parser.parse_args()
    config=create_demo(args.config,args.database)
    print('Created synthetic demo database:',config['connection']['dbname'])
    print('Private connection profiles:',args.config.resolve())
    print('Profiles:',', '.join(config['profiles']))
    print('Do not upload the private config or use these demo accounts in production.')
    print('Open batches expire three hours after installation. Create a fresh demo for a later presentation.')


if __name__=='__main__': main()
