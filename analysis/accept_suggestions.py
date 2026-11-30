#!/usr/bin/env python3
"""Add the map suggestions you agreed with to the maps.  Broad Eye Solutions · Signals and Attribution Blueprint · MIT License

    python3 analysis/accept_suggestions.py report/map_suggestions.csv [--maps maps]            # show what would be added
    python3 analysis/accept_suggestions.py report/map_suggestions.csv [--maps maps] --write    # back up, then add

Open map_suggestions.csv, put yes in the accept column of each row you agree with (edit its set column first if the
readable name or the stage should be different), save it, and run this. Rows without yes are left alone.

Rules it keeps, the same as update_maps.py:
    - It only appends. Existing rows are never changed or reordered, and a value already in its map is skipped.
    - Campaign keys are minted once and never reused (C00001, C00002 ...).
    - With --write it copies the current maps to maps/_backup/<time>/ first.
"""
import argparse
import csv
import os
import shutil
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KEY = {'MAP_CAMPAIGN': 'campaign_name', 'MAP_STATUS': 'raw_value', 'MAP_MEDIUM': 'raw_value', 'MAP_SOURCE': 'raw_value', 'MAP_BRAND': 'raw_value'}
YES = {'yes', 'y', 'x', '1', 'true'}


def pairs(s):
    out = {}
    for part in (s or '').split(';'):
        if '=' in part:
            k, v = part.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def plan(rows, maps_folder, today=None):
    """Return {map file: [rows to append]} for the accepted suggestions."""
    today = today or date.today().isoformat()
    add = {}
    for s in rows:
        if (s.get('accept') or '').strip().lower() not in YES or s.get('map') not in KEY:
            continue
        name = s['map'] + '.csv'
        path = os.path.join(maps_folder, name)
        with open(path, newline='', encoding='utf-8') as f:
            rd = csv.DictReader(f)
            cols, have = rd.fieldnames, list(rd)
        match = pairs(s.get('match_on'))
        def same(r):
            return r.get(KEY[s['map']], '').strip().lower() == s['raw_value'].strip().lower() and all(
                (r.get(k) or '').strip().lower() == v.lower() for k, v in match.items())
        if any(same(r) for r in have + add.get(name, [])):
            continue
        row = {c: '' for c in cols}
        row.update(match)
        row.update(pairs(s.get('set')))
        row[KEY[s['map']]] = s['raw_value']
        row.update({'status': 'verified', 'first_seen': today, 'notes': 'Accepted suggestion: ' + (s.get('why') or '')})
        if s['map'] == 'MAP_CAMPAIGN':
            used = [int(r['campaign_key'][1:]) for r in have + add.get(name, []) if (r.get('campaign_key') or '')[1:].isdigit()]
            row['campaign_key'] = 'C%05d' % (max(used or [0]) + 1)
        add.setdefault(name, []).append({c: row.get(c, '') for c in cols})
    return add


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('suggestions')
    ap.add_argument('--maps', default=os.path.join(ROOT, 'maps'))
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    with open(a.suggestions, newline='', encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    add = plan(rows, a.maps)
    if not add:
        print('Nothing to add: no row has yes in its accept column, or every accepted value is already in its map.')
        return 0
    for name, new in add.items():
        print(f'{name}: {len(new)} row(s)')
        for r in new:
            print('   ' + ', '.join(f'{k}={v}' for k, v in r.items() if v and k not in ('notes', 'first_seen', 'status')))
    if not a.write:
        print('\nNothing written. Run again with --write to back up the maps and add these rows.')
        return 0
    back = os.path.join(a.maps, '_backup', datetime.now().strftime('%Y%m%d_%H%M%S'))
    os.makedirs(back, exist_ok=True)
    for name, new in add.items():
        path = os.path.join(a.maps, name)
        shutil.copy2(path, back)
        with open(path, newline='', encoding='utf-8') as f:
            cols = next(csv.reader(f))
        with open(path, 'rb') as f:
            f.seek(0, 2)
            ends = f.tell() == 0 or (f.seek(-1, 2) is not None and f.read(1) in (b'\n', b'\r'))
        with open(path, 'a', newline='', encoding='utf-8') as f:
            if not ends:
                f.write('\n')
            csv.DictWriter(f, fieldnames=cols).writerows(new)
    print(f'\nAdded. The maps as they were are in {back}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
