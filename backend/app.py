"""Campus Surplus Food: restricted PostgreSQL CLI. Python 3.10+.

All user input is bound as parameters. One API call is one transaction.
Money and portions use Decimal, never binary floats. No administrator login
is embedded in the application. See README.md for setup and examples.
"""
import argparse
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import getpass
import json
import os
from pathlib import Path
import shlex
import sys

import psycopg
from psycopg.rows import dict_row


def decimal_value(value):
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("Use a decimal number, for example 4.50") from exc
    if not result.is_finite():
        raise argparse.ArgumentTypeError("Use a finite decimal number")
    return result


def timestamp(value):
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use ISO time with offset, e.g. 2026-10-25T14:00:00+11:00") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise argparse.ArgumentTypeError("Include a timezone offset")
    return result


def build_parser(parser_class=argparse.ArgumentParser):
    p = parser_class(description=__doc__)
    p.add_argument('--config', type=Path, help='Private JSON connection profiles from setup_demo.py')
    p.add_argument('--profile', default='claimant')
    p.add_argument('--json', action='store_true', help='Machine-readable results')
    p.add_argument('--compact', action='store_true', help='Compact terminal table. Omit for all collection details.')
    commands = p.add_subparsers(dest='command', required=True)
    for name in ('browse', 'mine', 'outcomes', 'context', 'menu'):
        commands.add_parser(name)
    q = commands.add_parser('allowance'); q.add_argument('day', type=date.fromisoformat)
    q = commands.add_parser('reserve'); q.add_argument('batch', type=int); q.add_argument('quantity', type=decimal_value)
    q = commands.add_parser('cancel'); q.add_argument('reservation', type=int)
    q = commands.add_parser('collect'); q.add_argument('reservation', type=int)
    q.add_argument('--amount', type=decimal_value); q.add_argument('--method', choices=['CASH', 'CARD'])
    for name in ('close', 'withdraw'):
        q = commands.add_parser(name); q.add_argument('batch', type=int)
    q = commands.add_parser('dispose'); q.add_argument('batch', type=int); q.add_argument('quantity', type=decimal_value)
    q.add_argument('method', choices=['DONATED_OTHER', 'COMPOSTED', 'DISPOSED', 'UNKNOWN'])
    q = commands.add_parser('publish')
    for name in ('source', 'location'): q.add_argument('--'+name, type=int, required=True)
    q.add_argument('--title', required=True); q.add_argument('--portions', type=decimal_value, required=True)
    q.add_argument('--price', type=decimal_value, required=True); q.add_argument('--reference', type=decimal_value)
    for name in ('start', 'end', 'safe'): q.add_argument('--'+name, type=timestamp, required=True)
    q.add_argument('--notes', required=True)
    return p


def connection_args(args):
    if args.config:
        config = json.loads(args.config.read_text(encoding='utf-8'))
        if args.profile not in config['profiles']:
            raise ValueError('Unknown profile: '+args.profile)
        return dict(config['connection'], **config['profiles'][args.profile])
    # libpq reads PGHOST, PGPORT, PGDATABASE, PGUSER and .pgpass.
    options = {}
    if os.environ.get('CSF_ASK_PASSWORD') == '1':
        options['password'] = getpass.getpass('Database password: ')
    return options


def execute(conn, args):
    calls = {
        'browse': ('SELECT * FROM public.csf_available_batches()', ()),
        'mine': ('SELECT * FROM public.csf_my_reservations()', ()),
        'outcomes': ('SELECT * FROM public.csf_outcome_report()', ()),
        'context': ('SELECT public.csf_context() AS context', ()),
    }
    command = args.command
    if command == 'allowance': calls[command] = ('SELECT * FROM public.csf_daily_allowance(%s::date)', (args.day,))
    elif command == 'reserve': calls[command] = ('SELECT public.csf_reserve(%s::bigint,%s::numeric) AS reservation_id', (args.batch, args.quantity))
    elif command == 'cancel': calls[command] = ('SELECT public.csf_cancel(%s::bigint)', (args.reservation,))
    elif command == 'collect': calls[command] = ('SELECT public.csf_collect(%s::bigint,%s::numeric,%s::text)', (args.reservation, args.amount, args.method))
    elif command in ('close', 'withdraw'):
        calls[command] = ('SELECT public.csf_'+('close_batch' if command == 'close' else 'withdraw')+'(%s::bigint)', (args.batch,))
    elif command == 'dispose': calls[command] = ('SELECT public.csf_dispose(%s::bigint,%s::numeric,%s::text) AS disposition_id', (args.batch, args.quantity, args.method))
    elif command == 'publish':
        calls[command] = ('SELECT public.csf_publish_batch(%s::bigint,%s::bigint,%s::text,%s::numeric,%s::numeric,%s::numeric,%s::timestamptz,%s::timestamptz,%s::timestamptz,%s::text) AS batch_id',
                         (args.source, args.location, args.title, args.portions, args.price, args.reference, args.start, args.end, args.safe, args.notes))
    query, params = calls[command]
    # Autocommit is on between operations. This block starts BEGIN and commits
    # only on success. Any DB exception rolls back the entire function call.
    with conn.transaction():
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    if command in ('cancel', 'collect', 'close', 'withdraw'):
        return [{'operation': command, 'result': 'COMMITTED'}]
    return rows


def display(rows, as_json=False, compact=False):
    if as_json:
        print(json.dumps(rows, default=str, ensure_ascii=False))
        return
    if compact and rows:
        keys = list(rows[0])
        if 'available_portions' in keys:
            keys = ['batch_id','title','source_kind','unit_price','available_portions']
        elif 'reservation_id' in keys and 'status' in keys:
            keys = ['reservation_id','batch_id','quantity','status','unit_price']
        elif 'unaccounted_portions' in keys:
            keys = ['batch_id','total_portions','collected_portions','disposition_portions','recorded_unknown_portions','unaccounted_portions']
        labels={'batch_id':'Batch','reservation_id':'Reservation','source_kind':'Source','unit_price':'AUD',
                'available_portions':'Available','total_portions':'Total','collected_portions':'Collected',
                'disposition_portions':'Destination','recorded_unknown_portions':'Unknown','unaccounted_portions':'Unaccounted'}
        headers=[labels.get(k,k.replace('_',' ').title()) for k in keys]
        values=[['-' if row[k] is None else str(row[k]) for k in keys] for row in rows]
        widths=[max(len(headers[i]),*(len(row[i]) for row in values)) for i in range(len(keys))]
        print(' | '.join(v.ljust(w) for v,w in zip(headers,widths)))
        print('-+-'.join('-'*w for w in widths))
        for row in values: print(' | '.join(v.ljust(w) for v,w in zip(row,widths)))
        return
    if not rows:
        print('No matching records.')
    for index, row in enumerate(rows, 1):
        print(f'--- Record {index} ---')
        for key, value in row.items():
            print(f'{key}: {"(not applicable)" if value is None else value}')


def report_error(exc):
    if isinstance(exc, psycopg.Error):
        msg = exc.diag.message_primary or str(exc)
        print(f'REJECTED [{exc.sqlstate or "connection"}]: {msg}', file=sys.stderr)
        if not exc.sqlstate or exc.sqlstate.startswith('08') or exc.sqlstate in ('57P01','57P02','57P03'):
            print('Connection interrupted. The outcome may be unknown. Reconnect and check the reservation before retrying.', file=sys.stderr)
        else:
            print('No changes from this operation were committed.', file=sys.stderr)
    else:
        print(f'ERROR: {exc}', file=sys.stderr)


def main(argv=None):
    parser = build_parser(); args = parser.parse_args(argv)
    try:
        with psycopg.connect(**connection_args(args), autocommit=True, application_name='campus_surplus_cli') as conn:
            conn.execute("SET TIME ZONE 'Australia/Sydney'")
            conn.execute("SET default_transaction_isolation TO 'read committed'")
            conn.execute("SET statement_timeout TO '15s'")
            if args.command != 'menu':
                display(execute(conn, args), args.json, args.compact); return 0
            print('Campus Surplus Food | PostgreSQL prototype')
            print('context | browse | allowance YYYY-MM-DD | reserve BATCH QTY | mine | cancel RESERVATION')
            print('publish --help | collect RESERVATION [--amount AUD --method CASH|CARD]')
            print('close BATCH | withdraw BATCH | dispose BATCH QTY METHOD | outcomes | quit')
            print('Every command uses your authenticated database identity. Times use Australia/Sydney.')
            while True:
                try:
                    line = input('csf> ').strip()
                    if line in ('quit', 'exit'): break
                    if not line: continue
                    command_args = parser.parse_args(shlex.split(line))
                    if command_args.command == 'menu':
                        print('Already in menu.'); continue
                    display(execute(conn, command_args), args.json, args.compact)
                except (EOFError, KeyboardInterrupt): break
                except SystemExit: continue  # invalid input/help does not close the menu
                except (psycopg.Error, ValueError) as exc: report_error(exc)
        return 0
    except (psycopg.Error, ValueError, OSError, KeyError) as exc:
        report_error(exc); return 1


if __name__ == '__main__':
    sys.exit(main())
