#!/usr/bin/env python3
"""Make a synthetic CRM export with a known answer, to try progressive.py on first.  Broad Eye Solutions · Signals and Attribution Blueprint · MIT License

SYNTHETIC DATA. No real company, lead or person is in it: the names, emails and phones are placeholders.

    python3 analysis/sample/generate_crm_export.py
    python3 analysis/progressive.py analysis/sample/crm_export.csv --column-map templates/column_map.csv --out report/

It writes analysis/sample/crm_export.csv, shaped like a real CRM export (its own column names, personal columns, a
column that looks like a form ID and isn't), and analysis/sample/crm_export_answer.json: what a correct run must find.
Every trap below is planted a known number of times, so the report can be checked against the answer:

    - people who submitted more than once (one person is one lead; the later records are duplicates)
    - records from the staging site (tests)
    - unfilled tracking text: {{site_source_name}} in the medium, the word gclid in the GCLID column
    - a store event written into the source tag, and the word none in the campaign
    - Meta ad IDs a spreadsheet rounded to 15 digits
    - several form IDs in one cell
    - tags that never reached their columns but are still in the page URL
    - web leads whose page URL was lost: their IP address and user agent still say they came through the website
    - one Google campaign under three spellings, a Meta campaign whose name was cut short, and numbered campaigns that
      must never be merged
    - statuses the starter status map doesn't know yet (Submitted - Underwriting, Funded, Fraud - Declined)
"""
import csv
import json
import os
import random
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
COLUMNS = ['Contact ID', 'Person ID', 'Created Date', 'First Name', 'Last Name', 'Email', 'Phone', 'Company', 'Page URL',
           'Referrer', 'Form ID', 'Form Entry #', 'UTM Source', 'UTM Medium', 'UTM Campaign', 'Ad ID', 'GCLID', 'FBCLID',
           'User Agent', 'IP Address', 'Lead Status', 'Submitted Date']
UA_FB = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [FBAN/FBIOS;FBAV/470.0.0.40.98]'
UA_IG = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 330.0.0.40.92'
UA_DESK = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36'
META_CAMPAIGNS = ['lead-gen-revenue-2611', 'lead-gen-broad-2611', 'lead-gen-lal-2612', 'retargeting-website-visitors']
GOOGLE_CAMPAIGNS = ['search-brand', 'search-funding', 'search-competitors']
TRAPS = {'macro_medium': 60, 'gclid_word': 40, 'store_event': 30, 'none_campaign': 25, 'rounded_ad_id': 80,
         'multi_form': 15, 'tags_only_in_url': 50, 'brand_spelled_Search_Brand': 18, 'brand_spelled_brand': 22,
         'campaign_cut_short': 12, 'url_lost': 45, 'status_underwriting': 35, 'status_funded': 20, 'status_fraud': 10}


def generate(out_dir=HERE, people=1500, seed=37):
    rng = random.Random(seed)
    start = datetime(2026, 1, 1)
    rows, answer = [], {'traps': dict(TRAPS), 'tags_only_in_url_ids': [], 'url_lost_ids': []}
    pool = list(range(people))
    rng.shuffle(pool)
    # which people carry which trap: each trap lands on its own people, none on duplicates or tests
    kind = {}
    for p in range(people):
        r = rng.random()
        kind[p] = 'meta' if r < 0.42 else 'google' if r < 0.72 else 'newsletter' if r < 0.77 else 'organic' if r < 0.92 else 'none'
    by = {k: [p for p in pool if kind[p] == k] for k in ('meta', 'google', 'newsletter', 'organic', 'none')}
    trap = {}
    def plant(name, who, n):
        free = [p for p in who if p not in trap][:n]
        assert len(free) == n, name
        for p in free:
            trap[p] = name
    plant('macro_medium', by['meta'], TRAPS['macro_medium'])
    plant('rounded_ad_id', by['meta'], TRAPS['rounded_ad_id'])
    plant('campaign_cut_short', by['meta'], TRAPS['campaign_cut_short'])
    plant('tags_only_in_url', by['meta'], TRAPS['tags_only_in_url'])
    plant('gclid_word', by['google'], TRAPS['gclid_word'])
    plant('none_campaign', by['google'], TRAPS['none_campaign'])
    plant('brand_spelled_Search_Brand', by['google'], TRAPS['brand_spelled_Search_Brand'])
    plant('brand_spelled_brand', by['google'], TRAPS['brand_spelled_brand'])
    plant('store_event', by['organic'], TRAPS['store_event'])
    plant('url_lost', by['organic'], TRAPS['url_lost'])
    plant('multi_form', by['organic'], TRAPS['multi_form'])
    st_people = [p for p in pool if p not in trap]
    status_trap = {}
    k = 0
    for name, n in (('Submitted - Underwriting', TRAPS['status_underwriting']), ('Funded', TRAPS['status_funded']), ('Fraud - Declined', TRAPS['status_fraud'])):
        for p in st_people[k:k + n]:
            status_trap[p] = name
        k += n
    dup_people = [p for p in st_people[k:] if rng.random() < 0.15]
    submitted_people = set(p for p in pool if p not in status_trap and rng.random() < 0.12)
    approved_people = set(p for p in submitted_people if rng.random() < 0.4)

    entry = 900000
    def record(p, i, when, clean=False):
        nonlocal entry
        entry += rng.randint(1, 3)
        t = trap.get(p) if not clean else None
        src = kind[p]
        r = {c: '' for c in COLUMNS}
        r.update({'Contact ID': f'C{p:05d}-{i}', 'Person ID': f'P{p:05d}', 'Created Date': when.strftime('%m/%d/%Y %H:%M'),
                  'First Name': f'Person{p:04d}', 'Last Name': 'Example', 'Email': f'person{p:04d}@example.net',
                  'Phone': f'555-01{p % 100:02d}', 'Company': f'Example Business {p:04d}', 'Form Entry #': str(entry),
                  'Lead Status': 'new_lead'})
        tags = {}
        if src == 'meta':
            camp = META_CAMPAIGNS[p % 4]
            if t == 'campaign_cut_short':
                camp = 'retargeting-website-visito'
            ad = '1202%011d%03d' % (rng.randint(1, 10**11 - 1), rng.randint(101, 999))
            if t == 'rounded_ad_id':
                ad = ad[:-3] + '000'
            med = 'instagram' if p % 3 == 0 else 'facebook'
            tags = {'utm_source': 'meta', 'utm_medium': '{{site_source_name}}' if t == 'macro_medium' else med, 'utm_campaign': camp,
                    'utm_adid': ad, 'fbclid': 'IwAR' + '%08x' % rng.getrandbits(32)}
            r['User Agent'] = UA_IG if med == 'instagram' else UA_FB
            r['Form ID'] = 'WF-0001'
            page = 'https://example.com/apply/'
        elif src == 'google':
            camp = GOOGLE_CAMPAIGNS[p % 3]
            if t == 'brand_spelled_Search_Brand':
                camp = 'Search_Brand'
            elif t == 'brand_spelled_brand':
                camp = 'brand'
            elif t == 'none_campaign':
                camp = 'none'
            tags = {'utm_source': 'google', 'utm_medium': 'cpc', 'utm_campaign': camp, 'gclid': 'Cj0K' + '%010x' % rng.getrandbits(40)}
            r['User Agent'] = UA_DESK
            r['Form ID'] = 'WF-0002'
            page = 'https://example.com/get-started/'
        elif src == 'newsletter':
            tags = {'utm_source': 'newsletter', 'utm_medium': 'email', 'utm_campaign': 'monthly-update'}
            r['User Agent'] = UA_DESK
            r['Form ID'] = 'WF-0003'
            page = 'https://example.com/contact/'
        elif src == 'organic':
            r['User Agent'] = UA_DESK
            r['Form ID'] = 'WF-0001,WF-0003' if t == 'multi_form' else 'WF-0003'
            r['Referrer'] = 'https://www.google.com/'
            page = 'https://example.com/contact/'
            if t == 'store_event':
                r['UTM Source'] = 'New Order'
        else:
            page = ''   # no capture URL, no tags: imported, Non-Web
        if src != 'none':
            r['IP Address'] = '203.0.113.%d' % (p % 250 + 1)   # TEST-NET-3, a documentation range: no real address
        if t == 'url_lost':
            page, r['Form ID'] = '', ''   # an integration that passed neither the page nor the form
        if page:
            q = '&'.join(f'{k}={v}' for k, v in tags.items() if k.startswith('utm_') and v and not v.startswith('{{'))
            r['Page URL'] = page + ('?' + q if q else '')
        if t != 'tags_only_in_url':
            r['UTM Source'] = r['UTM Source'] or tags.get('utm_source', '')
            r['UTM Medium'] = tags.get('utm_medium', '')
            r['UTM Campaign'] = tags.get('utm_campaign', '')
            r['Ad ID'] = tags.get('utm_adid', '')
            r['FBCLID'] = tags.get('fbclid', '')
            r['GCLID'] = 'gclid' if t == 'gclid_word' else tags.get('gclid', '')
        else:
            answer['tags_only_in_url_ids'].append(r['Contact ID'])
        if t == 'url_lost':
            answer['url_lost_ids'].append(r['Contact ID'])
        return r

    for p in range(people):
        when = start + timedelta(minutes=rng.randint(0, 300 * 24 * 60))
        r = record(p, 1, when)
        if p in status_trap:
            r['Lead Status'] = status_trap[p]
        elif p in approved_people:
            r['Lead Status'] = 'approved'
        if p in submitted_people:
            r['Submitted Date'] = (when + timedelta(days=rng.randint(1, 20))).strftime('%m/%d/%Y')
        rows.append(r)
        if p in dup_people:
            for i in range(2, 2 + rng.randint(1, 2)):
                rows.append(record(p, i, when + timedelta(days=rng.randint(1, 40)), clean=True))
    tests = 20
    for i in range(tests):
        r = {c: '' for c in COLUMNS}
        r.update({'Contact ID': f'T{i:05d}-1', 'Person ID': f'T{i:05d}', 'Created Date': (start + timedelta(days=i)).strftime('%m/%d/%Y %H:%M'),
                  'First Name': 'Test', 'Last Name': 'Example', 'Email': f'qa{i}@example.net', 'Page URL': 'https://staging.example.com/apply/',
                  'Form ID': 'WF-0001', 'Form Entry #': str(entry + i + 1), 'Lead Status': 'new_lead', 'User Agent': UA_DESK})
        rows.append(r)
    rng.shuffle(rows)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'crm_export.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    answer.update({'records': len(rows), 'leads': people, 'duplicates': len(rows) - people - tests, 'tests': tests,
                   'submitted': len(submitted_people), 'approved': len(approved_people),
                   'after_accepting': {'submitted': len(submitted_people) + TRAPS['status_underwriting'] + TRAPS['status_funded'],
                                       'approved': len(approved_people) + TRAPS['status_funded'], 'fraud': TRAPS['status_fraud']},
                   'campaign_merges': {'google': ['search-brand', 'Search_Brand', 'brand'], 'meta': ['retargeting-website-visitors', 'retargeting-website-visito']},
                   'never_merged': ['lead-gen-revenue-2611', 'lead-gen-broad-2611', 'lead-gen-lal-2612']})
    with open(os.path.join(out_dir, 'crm_export_answer.json'), 'w', encoding='utf-8') as f:
        json.dump(answer, f, indent=1)
    return answer


if __name__ == '__main__':
    a = generate()
    print(f"wrote {os.path.join(HERE, 'crm_export.csv')}: {a['records']:,} records = {a['leads']:,} leads + "
          f"{a['duplicates']:,} duplicates + {a['tests']} tests. The answer a run must find: crm_export_answer.json")
