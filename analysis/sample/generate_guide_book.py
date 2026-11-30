#!/usr/bin/env python3
"""Make the PROgressive Attribution guide's illustrative book as a CRM export.  Broad Eye Solutions · Signals and Attribution Blueprint · MIT License

SYNTHETIC DATA. An invented lead book: no real company, lead or person is in it.

    python3 analysis/sample/generate_guide_book.py
    python3 analysis/progressive.py analysis/sample/guide_book/crm_export.csv --column-map analysis/sample/guide_book/column_map.csv \\
        --maps analysis/sample/guide_book/maps --out report_guide/

It writes analysis/sample/guide_book/: the export (13,140 records), its column map, a copy of maps/ with the rows this
book needs (its tracking numbers, its event form, its event capture method), and answer.json, the guide's numbers as the
tool's own fields report them. What the run shows, and where:

    13,140 records = 12,000 leads + 540 duplicates + 120 tests + 260 spam + 220 existing customers     coverage.csv
    the lead source field empty on 4,950 records (it is read by nothing: the one field old reports lean on)
                                                                                                field_inventory.csv
    Brand 10,800 and Non-Brand 1,200; Web 7,200 and Non-Web 4,800                              pro_view.csv
    on the website, paid: meta 3,000 and google 2,400 (Advertising), 1,800 more with no ad behind them
    off the website: Inbound Call 1,800, Event 240, List 360; Direct Sales 600 inside Brand     pro_view.csv
    zNAA where the trail stops: 200 paid web leads with no medium, 160 more with no campaign,
    400 calls on the main line, which has no tracking number                     pro_view_detail.csv, leads_resolved.csv
    1,753 submissions and 1,200 approvals; paid web leads submit at 10%, events at 35%          leads_resolved.csv

The guide's layer names (Marketing, Sales, Online, Offline, Ad Spend ...) are sums of these fields. The tool reports
the fields; it doesn't build the layers.
"""
import csv
import json
import os
import shutil
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
COLUMNS = ['Record ID', 'Contact ID', 'Created Date', 'First Name', 'Email', 'Lead Source', 'Brand', 'Page URL', 'Referrer',
           'Conversion Point ID', 'Created By', 'UTM Source', 'UTM Medium', 'UTM Campaign', 'GCLID', 'FBCLID', 'User Agent',
           'IP Address', 'Lead Status', 'Submitted Date', 'Approved Date']
UA_FB = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [FBAN/FBIOS;FBAV/470.0.0.40.98]'
UA_IG = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 330.0.0.40.92'
UA_DESK = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36'

# each line's leads by the raw lead source value they arrived with (the CRM's lead source field), then the records that
# aren't leads by the same value: the guide's book
RAW = {
    'Facebook / fb / Meta Ads': {'OOS': 180, 'META': 2000},
    'Google': {'OOS': 130, 'GOOGLE': 1500},
    'Organic': {'OOS': 110, 'WEB_ORGANIC': 1000, 'CALL_WEBSITE': 300},
    'Phone': {'OOS': 150, 'CALL_GOOGLE': 600, 'CALL_WEBSITE': 500, 'CALL_MAIN': 200},
    'Referral': {'OOS': 40, 'SALES_REFERRAL': 480},
    'Manual': {'OOS': 60, 'SALES_MANUAL': 120, 'EVENTS': 240, 'NB_MANUAL': 180},
    'List Import': {'OOS': 40, 'LIST': 360},
    '': {'OOS': 430, 'META': 1000, 'GOOGLE': 900, 'WEB_SITE': 800, 'CALL_MAIN': 200, 'BRAND_ZNAA': 600, 'NB': 1020},
}
FB_SPELLINGS = [('Facebook', 1000), ('fb', 680), ('Meta Ads', 500)]   # 2,180 records between them
# submissions and approvals by line (the guide's rates)
STAGES = {'AD': (540, 360), 'WEB': (180, 120), 'CALL': (396, 270), 'EVENTS': (84, 60), 'LIST': (43, 30),
          'SALES': (150, 90), 'BRAND_ZNAA': (120, 90), 'NB': (240, 180)}
LINE = {'META': 'AD', 'GOOGLE': 'AD', 'WEB_ORGANIC': 'WEB', 'WEB_SITE': 'WEB', 'CALL_WEBSITE': 'CALL', 'CALL_GOOGLE': 'CALL',
        'CALL_MAIN': 'CALL', 'EVENTS': 'EVENTS', 'LIST': 'LIST', 'SALES_REFERRAL': 'SALES', 'SALES_MANUAL': 'SALES',
        'BRAND_ZNAA': 'BRAND_ZNAA', 'NB': 'NB', 'NB_MANUAL': 'NB'}
OOS_LABELS = [('duplicate', 540), ('test', 120), ('spam', 260), ('out_of_scope', 220)]
# where the trail stops inside the paid web leads: no medium, or a medium and no campaign
ZNAA_MEDIUM = {'META': 140, 'GOOGLE': 60}
ZNAA_CAMPAIGN = {('META', 'facebook'): 60, ('META', 'instagram'): 40, ('GOOGLE', 'cpc'): 40, ('GOOGLE', 'pmax'): 20}

EXTRA_MAPS = {
    'MAP_FORM.csv': [
        {'form_id': 'TN-0101', 'form_name': 'Website phone number', 'brand': 'EX', 'page': '(call tracking)', 'capture_method': 'phone_call',
         'built_for_source': 'website', 'built_for_category': 'Organic', 'notes': 'The number shown on the website'},
        {'form_id': 'TN-0201', 'form_name': 'Google call ads number', 'brand': 'EX', 'page': '(call tracking)', 'capture_method': 'phone_call',
         'built_for_source': 'google', 'built_for_medium': 'call', 'built_for_category': 'Advertising', 'notes': 'Only in Google call ads'},
        {'form_id': 'EV-0001', 'form_name': 'Trade show badge scans', 'brand': 'EX', 'page': '(event)', 'capture_method': 'event_scan',
         'built_for_source': 'trade_show', 'built_for_category': 'Advertising', 'notes': 'The booth at the industry shows'}],
    'MAP_CAPTURE.csv': [{'raw_value': 'event_scan', 'pro_capture_method': 'Event', 'capture_group': 'Non-Web', 'notes': 'Badge scans from a booth'}],
}


def generate(out_dir=os.path.join(HERE, 'guide_book')):
    os.makedirs(out_dir, exist_ok=True)
    maps = os.path.join(out_dir, 'maps')
    if os.path.isdir(maps):
        shutil.rmtree(maps)
    shutil.copytree(os.path.join(ROOT, 'maps'), maps, ignore=shutil.ignore_patterns('_backup'))
    for name, add in EXTRA_MAPS.items():
        path = os.path.join(maps, name)
        with open(path, newline='', encoding='utf-8') as f:
            cols = next(csv.reader(f))
        with open(path, 'a', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
            for r in add:
                w.writerow({**{c: '' for c in cols}, 'status': 'verified', 'first_seen': '2026-11-29', **r})

    start = datetime(2025, 1, 1)
    rows, n = [], 0
    counters = {}
    fb_left = [s for s, k in FB_SPELLINGS for _ in range(k)]

    def lead_fields(kind, i, oos=False):
        r = {}
        ck = kind + ('#oos' if oos else '')   # records that aren't leads keep their own count
        k = counters.get(ck, 0)
        counters[ck] = k + 1
        if kind in ('META', 'GOOGLE'):
            plat = kind
            if plat == 'META':
                med = 'instagram' if k % 3 == 2 else 'facebook'
                camp = 'lead-gen-revenue-2611' if k % 2 else 'lead-gen-broad-2611'
                r.update({'UTM Source': 'meta', 'FBCLID': 'IwAR%08d' % i, 'User Agent': UA_IG if med == 'instagram' else UA_FB,
                          'Conversion Point ID': 'WF-0001', 'Page URL': 'https://example.com/apply/'})
            else:
                med = 'pmax' if k % 4 == 3 else 'cpc'
                camp = 'pmax-all' if med == 'pmax' else ('search-brand' if k % 2 else 'search-funding')
                r.update({'UTM Source': 'google', 'GCLID': 'Cj0K%010d' % i, 'User Agent': UA_DESK,
                          'Conversion Point ID': 'WF-0002', 'Page URL': 'https://example.com/get-started/'})
            if not oos:
                zm = ZNAA_MEDIUM[plat]
                if k < zm:                                   # no medium anywhere: the trail stops at the platform
                    med = ''
                    r['User Agent'] = UA_DESK
                    r['Conversion Point ID'] = 'WF-0003'     # the contact form carries no default medium
                    r['Page URL'] = 'https://example.com/contact/'
                else:
                    za = sum(v for (p, m), v in ZNAA_CAMPAIGN.items() if p == plat and m == med)
                    seen = counters.setdefault((kind, med), 0)
                    counters[(kind, med)] = seen + 1
                    if seen < za:
                        camp = ''                            # a medium and no campaign
            r.update({'UTM Medium': med, 'UTM Campaign': camp, 'Created By': 'web_form'})
            q = '&'.join(f'{a}={b}' for a, b in (('utm_source', r['UTM Source']), ('utm_medium', med), ('utm_campaign', camp)) if b)
            r['Page URL'] += '?' + q
            r['IP Address'] = '203.0.113.%d' % (i % 250 + 1)
        elif kind in ('WEB_ORGANIC', 'WEB_SITE'):
            r.update({'Page URL': 'https://example.com/contact/', 'Conversion Point ID': 'WF-0003', 'Created By': 'web_form',
                      'User Agent': UA_DESK, 'IP Address': '203.0.113.%d' % (i % 250 + 1)})
            if kind == 'WEB_ORGANIC':
                r['Referrer'] = 'https://www.google.com/'
        elif kind.startswith('CALL'):
            r.update({'Created By': 'phone_call', 'Brand': 'EX',
                      'Conversion Point ID': {'CALL_WEBSITE': 'TN-0101', 'CALL_GOOGLE': 'TN-0201', 'CALL_MAIN': ''}[kind]})
        elif kind == 'EVENTS':
            r.update({'Created By': 'event_scan', 'Brand': 'EX', 'Conversion Point ID': 'EV-0001'})
        elif kind == 'LIST':
            r.update({'Created By': 'import', 'Brand': 'EX'})
        elif kind.startswith('SALES'):
            r.update({'Created By': 'manual', 'Brand': 'EX'})
        elif kind == 'BRAND_ZNAA':
            r.update({'Brand': 'EX'})                        # the brand's own inbox: nothing says who brought it
        elif kind == 'NB_MANUAL':
            r.update({'Created By': 'manual', 'Brand': 'SB'})
        elif kind == 'NB':
            r.update({'Brand': 'SB'})
        return r

    oos_shape = {'Facebook / fb / Meta Ads': 'META', 'Google': 'GOOGLE', 'Organic': 'WEB_ORGANIC', 'Phone': 'CALL_WEBSITE',
                 'Referral': 'SALES_REFERRAL', 'Manual': 'SALES_MANUAL', 'List Import': 'LIST', '': 'WEB_SITE'}
    oos_left = [lab for lab, k in OOS_LABELS for _ in range(k)]
    staged = {line: [0, 0] for line in STAGES}
    for raw, parts in RAW.items():
        for kind, count in parts.items():
            for _ in range(count):
                n += 1
                when = start + timedelta(minutes=(n * 7919) % (365 * 24 * 60))
                r = {c: '' for c in COLUMNS}
                r.update({'Record ID': f'R{n:06d}', 'Contact ID': f'P{n:06d}', 'Created Date': when.strftime('%Y-%m-%d %H:%M'),
                          'First Name': f'Person{n:05d}', 'Email': f'person{n:05d}@example.net', 'Lead Status': 'new_lead'})
                r['Lead Source'] = (fb_left.pop() if raw.startswith('Facebook') else raw)
                if kind == 'OOS':
                    r.update(lead_fields(oos_shape[raw], n, oos=True))
                    r['Lead Status'] = oos_left.pop()
                else:
                    r.update(lead_fields(kind, n))
                    line = LINE[kind]
                    sub, appr = STAGES[line]
                    if staged[line][0] < sub:
                        staged[line][0] += 1
                        r['Submitted Date'] = (when + timedelta(days=12)).strftime('%Y-%m-%d')
                        if staged[line][1] < appr:
                            staged[line][1] += 1
                            r['Approved Date'] = (when + timedelta(days=30)).strftime('%Y-%m-%d')
                rows.append(r)
    assert not fb_left and not oos_left and n == 13140
    rows.sort(key=lambda r: r['Created Date'])
    with open(os.path.join(out_dir, 'crm_export.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    cmap = [('Record ID', 'lead_id', ''), ('Contact ID', 'person_id', ''), ('Created Date', 'received_at', ''),
            ('Lead Source', '', 'The one field most reports read. Left out on purpose: every other field is the evidence'),
            ('Brand', 'brand', 'Hard-coded on the brand\'s phone lines, events, lists and reps'), ('Page URL', 'capture_url', ''),
            ('Referrer', 'referral_url', ''), ('Conversion Point ID', 'form_id', 'The form ID, or the tracking number dialed'),
            ('Created By', 'capture_method', 'Who or what created the record'), ('UTM Source', 'utm_source', ''),
            ('UTM Medium', 'utm_medium', ''), ('UTM Campaign', 'utm_campaign', ''), ('GCLID', 'gclid', ''), ('FBCLID', 'fbclid', ''),
            ('User Agent', 'user_agent', ''), ('IP Address', 'ip_address', 'Read as present or not'), ('Lead Status', 'lead_status', ''),
            ('Submitted Date', 'submitted_at', ''), ('Approved Date', 'approved_at', '')]
    with open(os.path.join(out_dir, 'column_map.csv'), 'w', newline='', encoding='utf-8') as f:
        csv.writer(f).writerows([('export_column', 'field', 'notes')] + cmap)
    answer = {
        'records': 13140, 'labels': {'Lead': 12000, 'Duplicate': 540, 'Test': 120, 'Spam': 260, 'OoS': 220},
        'lead_source_blank': 4950,
        'brand': {'Brand': 10800, 'Non-Brand': 1200}, 'capture_group': {'Web': 7200, 'Non-Web': 4800},
        'web_advertising_by_source': {'meta': 3000, 'google': 2400}, 'web_not_advertising': 1800,
        'capture_method_non_web': {'Inbound Call': 1800, 'Event': 240, 'List': 360},
        'brand_direct_sales': 600,
        'znaa': {'web_ad_no_medium': 200, 'web_ad_no_campaign': 160, 'calls_no_tracking_number': 400},
        'submitted': 1753, 'approved': 1200, 'web_advertising_submitted': 540, 'events_submitted': 84,
    }
    with open(os.path.join(out_dir, 'answer.json'), 'w', encoding='utf-8') as f:
        json.dump(answer, f, indent=1)
    return answer


if __name__ == '__main__':
    generate()
    print('wrote analysis/sample/guide_book/: crm_export.csv (13,140 records), column_map.csv, maps/ and answer.json')
