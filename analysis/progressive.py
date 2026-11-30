#!/usr/bin/env python3
"""Run progressive attribution on a CRM export, in one command.  Broad Eye Solutions · Signals and Attribution Blueprint · MIT License

    python3 analysis/progressive.py my_export.csv --out report/ [--crm hubspot] [--column-map my_column_map.csv] [--maps maps]

It runs on this computer and sends nothing anywhere. Personal columns (names, emails, phones, addresses) are left out of
everything it writes. It starts from All: every record in the export is counted, and every number in the report ties back to that count.

  1. Columns    Your export's own column names are matched to the blueprint's fields: your column map first
                (templates/column_map.csv), then the preset for your CRM (--crm, templates/column_maps/), then names
                that match a field loosely ("UTM Source", "utm_source__c", "Landing Page"). Every match is written to
                column_map_suggested.csv with how it was made, to check and keep as your own column map.
                If none of the fields the resolver reads are found, it stops and says so.
  2. Inventory  Every column: how often it's filled, how many values it has, and what looks wrong in it. Tracking text
                that was never filled in ({site_source_name}, {{campaign.name}}, the word 'gclid'), a column with nearly one
                value per row where a short list was expected, cells holding several values, test sites, personal fields.
  3. Outcomes   Every status and result code goes through maps/MAP_STATUS.csv to a label (Lead, Duplicate, Test, Spam,
                OoS), a stage (lead, submitted, approved) and a fraud flag. Values the map doesn't know are listed for
                review and counted as plain leads until someone decides.
  4. People     One person, one lead. Records that share a person ID (the CRM's contact ID across submissions) are one
                lead: the earliest is the lead, the later ones are labeled Duplicate, and their stage and fraud flag roll up.
  5. Resolve    Every lead's PRO fields, through the maps (analysis/resolve_sources.py). A capture URL, an IP address or
                a user agent puts a lead on the website: only a web submission carries them. The IP address is read as
                present or not, and never written anywhere. Unfilled tracking text, words
                that mean no value (none, n/a, unknown, (not set)) and source values the source map marks not_a_source
                are read as missing, so the next evidence decides. Under the medium: campaign, ad set and ad.
  6. Report     leads_resolved.csv (no personal columns), field_inventory.csv, coverage.csv, fix_list.csv, raw_view.csv and
                pro_view.csv (monthly totals for a dashboard), pro_view_detail.csv (campaign, ad set and ad, with each
                one's last lead), campaign_map_use.csv, column_map_suggested.csv, status_values_new.csv, and
                before_after.html: the raw view and the PRO view side by side, the tie-out and the fix list.
  7. Suggest    map_suggestions.csv: rows the maps could take, each with its reason, for a person to review. Campaign
                names that are one campaign written different ways, stages read from the status words, and mediums and
                sources that are a spelling of one the map knows. Mark the ones you agree with and run
                analysis/accept_suggestions.py to add them to the maps. Nothing is added until you do.

Nothing is written to the CRM, the export or the maps. Raw values are kept as they arrived."""
import argparse, collections, csv, html, json, os, re, sys
from datetime import datetime
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import resolve_sources as RS
import suggest_maps as SM

FIELDS = ['lead_id', 'person_id', 'received_at', 'capture_url', 'referral_url', 'user_agent', 'ip_address', 'form_id', 'brand',
          'capture_method', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_campaignid', 'utm_adset', 'utm_content', 'utm_term', 'utm_adid',
          'gclid', 'fbclid', 'msclkid', 'lead_status', 'result_code', 'submitted_at', 'approved_at']
EVIDENCE = ['capture_url', 'utm_source', 'utm_medium', 'utm_campaign', 'gclid', 'fbclid', 'form_id', 'referral_url', 'user_agent', 'brand', 'capture_method']
TRACKING = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_campaignid', 'utm_adset', 'utm_content', 'utm_term', 'utm_adid', 'gclid', 'fbclid', 'msclkid']
ROUNDED = re.compile(r'\d{15,}')
PERSONAL = re.compile(r'name|e-?mail|phone|mobile|^home$|address|company|business$|owner|\brep\b|zip|city|state|\bip\b', re.I)
PLACEHOLDER = re.compile(r'^<<[^<>]*>>$|^\{\{?[^{}]*\}\}?$|^\[[^\]]*\]$|^%[^%]*%$|^\$\{[^}]*\}$')
TEST_HOST = re.compile(r'(^|[._-])(uat|staging|stage|test|dev|qa)([._-]|$)')
STAGES = ['lead', 'submitted', 'approved']
NA = 'zNAA'
NOTHING = re.compile(r'^(none|null|nil|n/?a|naa|unknown|undefined|not ?set|\(not ?set\)|\(none\)|-|--|0)$', re.I)   # words that mean no value
TRUST = ('Runs on this computer: nothing is sent anywhere. Personal columns (names, emails, phones, addresses) are left out of '
         'every file it writes. Nothing is written to the CRM, the export or the maps.')
CRMS = ['hubspot', 'salesforce', 'gohighlevel', 'zoho', 'pipedrive']

# loose names: an export column whose squeezed name (letters and digits only, a Salesforce __c dropped) is one of these
LOOSE = {
    'lead_id': ['leadid', 'recordid', 'contactid', 'id'],
    'person_id': ['personid'],
    'received_at': ['receivedat', 'createdatetime', 'createddatetime', 'adddatetime', 'createdate', 'createddate', 'createdat', 'createdtime', 'datecreated', 'created', 'dateadded', 'adddate', 'addtime', 'leadcreated'],
    'capture_url': ['captureurl', 'pageurl', 'landingpage', 'landingpageurl', 'conversionpage', 'conversionurl', 'formurl', 'sourceurl', 'url', 'formpage'],
    'referral_url': ['referralurl', 'referrer', 'referrerurl', 'referringurl', 'referer', 'httpreferer', 'referringsite'],
    'user_agent': ['useragent', 'browseruseragent', 'useragentstring'],
    'ip_address': ['ipaddress', 'ip', 'userip'],
    'form_id': ['formid'],
    'utm_source': ['utmsource'], 'utm_medium': ['utmmedium', 'medium'], 'utm_campaign': ['utmcampaign'],
    'utm_campaignid': ['utmcampaignid', 'campaignid'], 'utm_adset': ['utmadset', 'utmadsetid', 'adsetid', 'utmadgroup', 'adgroupid'],
    'utm_content': ['utmcontent'], 'utm_term': ['utmterm', 'utmkeyword', 'keyword'], 'utm_adid': ['utmadid', 'adid'],
    'gclid': ['gclid', 'googleclickid'], 'fbclid': ['fbclid', 'facebookclickid'], 'msclkid': ['msclkid', 'microsoftclickid'],
    'lead_status': ['leadstatus', 'status'], 'result_code': ['resultcode', 'disposition'],
    'submitted_at': ['submittedat', 'submitteddate', 'applicationdate', 'applicationsubmitted'],
    'approved_at': ['approvedat', 'approveddate', 'wondate', 'closedwondate', 'fundeddate', 'cwfirstat'],
}
LOOSE_BY = {v: f for f, vs in LOOSE.items() for v in vs}


def squeeze(s):
    s = re.sub(r'__c$', '', (s or '').strip().lower())
    m = re.match(r'^(lead|deal|person|contact|organization)\s+-\s+(.*)$', s)   # Pipedrive's "Lead - Source", "Person - ID"
    if m:
        s = m.group(1) + m.group(2) if re.sub(r'[^a-z0-9]', '', m.group(2)) == 'id' else m.group(2)
    s = re.sub(r'^hs_', '', s)
    return re.sub(r'[^a-z0-9]+', '', s)


def key(s):
    return re.sub(r'[^a-z0-9]+', '_', (s or '').strip().lower()).strip('_')


def read_rows(path):
    if path.lower().endswith(('.xlsx', '.xlsm')):
        try:
            import openpyxl
        except ImportError:
            sys.exit('reading .xlsx needs openpyxl (pip install openpyxl), or save the export as CSV')
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [str(h) if h is not None else '' for h in next(it)]
        def text(v):   # IDs stay whole: a number stored as 1.2e+17 is written back out as its digits
            if v is None:
                return ''
            if isinstance(v, float) and v.is_integer():
                return '%d' % v
            return str(v)
        return head, [{h: text(v) for h, v in zip(head, r)} for r in it]
    with open(path, newline='', encoding='utf-8-sig') as f:
        rd = csv.DictReader(f)
        return rd.fieldnames, [dict(r) for r in rd]


def read_csv(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, cols):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader(); w.writerows(rows)


def host(url):
    try:
        h = (urlsplit((url or '').replace(' ', '').strip()).hostname or '').lower()
    except ValueError:
        return ''
    return h[4:] if h.startswith('www.') else h


def when(s):
    s = (s or '').strip()
    for f in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d', '%m/%d/%Y %H:%M', '%m/%d/%Y %I:%M %p', '%m/%d/%Y'):
        try:
            return datetime.strptime(s[:19] if 'T' in s or '-' in s[:5] else s, f)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('export')
    ap.add_argument('--out', required=True)
    ap.add_argument('--column-map', help='your column map: export_column,field (templates/column_map.csv)')
    ap.add_argument('--crm', choices=CRMS, help='start from the column map preset for this CRM (templates/column_maps/)')
    ap.add_argument('--maps', default=os.path.join(ROOT, 'maps'))
    ap.add_argument('--rules', default=os.path.join(HERE, 'rules', 'pro_rules.example.json'))
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    head, raw = read_rows(a.export)
    n = len(raw)

    # 1. columns: your column map, then the CRM preset, then a column already named like a field, then a loose name.
    # A field is taken by one column only, and a column you map yourself is never overridden.
    cmap, how = {}, {}
    def take(h, f, why):
        if h in head and h not in cmap and f in FIELDS and f not in cmap.values():
            cmap[h], how[h] = f, why
    for r in read_csv(a.column_map):
        if (r.get('field') or '').strip():
            take(r['export_column'], r['field'].strip(), 'your column map')
    if a.crm:
        for r in read_csv(os.path.join(ROOT, 'templates', 'column_maps', a.crm + '.csv')):
            if (r.get('field') or '').strip():
                take(r['export_column'], r['field'].strip(), a.crm + ' preset')
    for h in head:
        if key(h) in FIELDS:
            take(h, key(h), 'named like the field')
    sq = {squeeze(h): h for h in reversed(head)}   # the first column with a squeezed name wins
    for f, names in LOOSE.items():
        for nm in names:   # a field's names run from the most to the least specific
            h = sq.get(nm)
            if h and (not PERSONAL.search(h) or f in ('lead_id', 'person_id', 'received_at', 'ip_address')):
                take(h, f, 'loose name: check it')
    found = sorted(set(cmap.values()))
    write_csv(os.path.join(a.out, 'column_map_suggested.csv'),
              [{'export_column': h, 'field': cmap.get(h, ''), 'matched_by': how.get(h, ''),
                'notes': 'personal: leave unmapped' if PERSONAL.search(h) and not cmap.get(h) else ''} for h in head],
              ['export_column', 'field', 'matched_by', 'notes'])
    print(TRUST)
    print(f'{n:,} records, {len(head)} columns -> {a.out}')
    print(f'columns matched to blueprint fields: {len(found)} ({", ".join(found) or "none"})')
    loose = [f'{h} -> {f}' for h, f in cmap.items() if how[h].startswith('loose')]
    if loose:
        print('matched by a loose name, check these in column_map_suggested.csv: ' + '; '.join(loose))
    if not set(found) & set(EVIDENCE):
        print('\nStopped: none of the fields the resolver reads are in this file (' + ', '.join(EVIDENCE) + ').')
        print('Fill in the field column of ' + os.path.join(a.out, 'column_map_suggested.csv') + ' and run again with --column-map'
              + (', or try --crm ' + '|'.join(CRMS) if not a.crm else '') + '.')
        return 2
    missing = [f for f in EVIDENCE if f not in found]
    if missing:
        print('not in this export (each is evidence the resolver will go without): ' + ', '.join(missing))
    rows = []
    for r in raw:
        x = {f: '' for f in FIELDS}
        for col, f in cmap.items():
            x[f] = (r.get(col) or '').strip()
        if x['ip_address']:
            x['ip_address'] = 'present'   # evidence of a web submission; the address itself goes no further
        rows.append(x)

    # 2. inventory, on the export's own columns
    inv, fix = [], []
    for h in head:
        vals = [(r.get(h) or '').strip() for r in raw]
        filled = [v for v in vals if v]
        c = collections.Counter(filled)
        f = cmap.get(h, '')
        flags = []
        personal = bool(PERSONAL.search(h)) and f not in ('lead_id', 'person_id', 'received_at')
        if personal:
            flags.append('personal')
        if filled and len(c) / len(filled) > 0.5 and len(filled) > 50 and not personal and not re.search(r'date|time', h, re.I) and f not in ('lead_id', 'person_id', 'received_at', 'capture_url', 'referral_url', 'user_agent', 'ip_address', 'gclid', 'fbclid', 'msclkid'):
            flags.append(f'id_like ({len(c):,} values in {len(filled):,} rows)')
        ph = sum(v for k, v in c.items() if PLACEHOLDER.match(k) or key(k) in (key(h), f))
        if ph:
            flags.append(f'unfilled_text ({ph:,})')
        ri = sum(v for k, v in c.items() if re.fullmatch(r'\d{15,}', k) and k.endswith('000'))
        if ri:
            flags.append(f'rounded_ids ({ri:,})')   # long IDs a spreadsheet rounded to 15 digits: they match the wrong ad, or none
        mv = sum(v for k, v in c.items() if ',' in k) if f in ('form_id', 'utm_source', 'utm_medium', 'utm_campaign', 'capture_method') else 0
        if mv:
            flags.append(f'several_values_in_a_cell ({mv:,})')
        top = '' if personal or any(x.startswith('id_like') for x in flags) or f in ('lead_id', 'person_id', 'received_at', 'capture_url', 'referral_url', 'user_agent', 'ip_address', 'gclid', 'fbclid', 'msclkid') else \
            '; '.join(f'{k[:40]}={v}' for k, v in c.most_common(4))
        inv.append({'export_column': h, 'field': f, 'filled_pct': round(100 * len(filled) / n, 1) if n else 0, 'values': len(c), 'flags': ' | '.join(flags), 'top_values': top})
    write_csv(os.path.join(a.out, 'field_inventory.csv'), inv, ['export_column', 'field', 'filled_pct', 'values', 'flags', 'top_values'])

    # unfilled tracking text and not-a-source values are read as missing (raw stays as it arrived)
    maps = RS.load_maps(a.maps)
    with open(a.rules, encoding='utf-8') as fh:
        rules = json.load(fh)
    not_src = {RS.norm(r['raw_value']) for r in read_csv(os.path.join(a.maps, 'MAP_SOURCE.csv')) if (r.get('pro_source') or '').strip() == 'not_a_source'}
    blanked = collections.Counter(); empty = collections.Counter(); nots = collections.Counter(); multi = 0
    work = []
    for x in rows:
        w = dict(x)
        for f in TRACKING:
            if w[f] and (PLACEHOLDER.match(w[f]) or key(w[f]) == f):
                blanked[(f, w[f])] += 1; w[f] = ''
            elif w[f] and NOTHING.match(w[f]):
                empty[(f, w[f])] += 1; w[f] = ''
        if w['utm_source'] and RS.norm(w['utm_source']) in not_src:
            nots[w['utm_source']] += 1; w['utm_source'] = ''
        if ',' in w['form_id']:
            multi += 1; w['form_id'] = w['form_id'].split(',')[0].strip()
        for f in ('utm_medium', 'utm_campaign', 'utm_adset', 'utm_content'):
            if ',' in w[f]:
                w[f] = next((p for p in w[f].split(',') if p.strip()), '').strip()
        if w['capture_url'] and '?' in w['capture_url']:
            # the capture URL's own tags are read as evidence too, so the same text is read as missing there
            try:
                u = urlsplit(w['capture_url'].replace(' ', ''))
                q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
                     if not (k in TRACKING and (PLACEHOLDER.match(v) or NOTHING.match(v) or key(v) == k or (k == 'utm_source' and RS.norm(v) in not_src)))]
                w['capture_url'] = urlunsplit((u.scheme, u.netloc, u.path, urlencode(q), u.fragment))
            except ValueError:
                pass
        work.append(w)

    # 3. outcomes, through the status map
    smap = {(r['field'], RS.norm(r['raw_value'])): r for r in read_csv(os.path.join(a.maps, 'MAP_STATUS.csv'))}
    new_status = collections.Counter()
    for w in work:
        label, stage, fraud = 'Lead', 0, 0
        for f in ('lead_status', 'result_code'):
            v = w[f]
            if not v:
                continue
            m = smap.get((f, RS.norm(v)))
            if not m:
                new_status[(f, v)] += 1
                continue
            if (m.get('label') or 'Lead') != 'Lead' and label == 'Lead':
                label = m['label']
            if m.get('stage') in STAGES:
                stage = max(stage, STAGES.index(m['stage']))
            fraud = max(fraud, 1 if (m.get('fraud') or '').lower() in ('yes', '1', 'true') else 0)
        if w['submitted_at']:
            stage = max(stage, 1)
        if w['approved_at']:
            stage = max(stage, 2)
        if TEST_HOST.search(host(w['capture_url'])):
            label = 'Test'
        for ex in rules.get('exclude', []):
            if label == 'Lead' and RS.norm(w.get(ex['field']) or '') == ex['equals']:
                label = ex['label']
        w['_label'], w['_stage'], w['_fraud'] = label, stage, fraud
    write_csv(os.path.join(a.out, 'status_values_new.csv'),
              [{'field': f, 'raw_value': v, 'records': c, 'label': '', 'stage': '', 'fraud': ''} for (f, v), c in new_status.most_common()],
              ['field', 'raw_value', 'records', 'label', 'stage', 'fraud'])

    # 4. one person, one lead
    groups = collections.defaultdict(list)
    for i, w in enumerate(work):
        groups[w['person_id'] or ('L:' + (w['lead_id'] or str(i)))].append(i)
    for idx in groups.values():
        live = [i for i in idx if work[i]['_label'] == 'Lead']
        if not live:
            continue
        live.sort(key=lambda i: (when(work[i]['received_at']) or datetime.max, i))
        first = live[0]
        for i in live[1:]:
            work[first]['_stage'] = max(work[first]['_stage'], work[i]['_stage'])
            work[first]['_fraud'] = max(work[first]['_fraud'], work[i]['_fraud'])
            work[i]['_label'] = 'Duplicate'

    # 5. resolve every lead's PRO fields
    brand_name = {RS.norm(r['raw_value']): (r.get('brand_name') or '').strip() for r in read_csv(os.path.join(a.maps, 'MAP_BRAND.csv')) if r.get('key_type') == 'domain'}
    out = []
    for w in work:
        if w['_label'] == 'Lead':
            p = RS.resolve(w, rules, maps)
        else:
            p = {c: w['_label'] for c in RS.PRO_COLS if c.startswith('pro_')}
            p.update({c: 'label:' + w['_label'] for c in RS.PRO_COLS if c.endswith('_basis')}); p['campaign_key'] = ''
        h = host(w['capture_url'])
        p['brand_name'] = brand_name.get(RS.norm(h)) or (h and 'Other sites') or NA
        def piece(v):   # an ad set or ad as the tags carried it: an ID a spreadsheet rounded can't be matched to anything
            v = (v or '').strip()
            return 'ID rounded in the export' if ROUNDED.fullmatch(v) and v.endswith('000') else (v or NA)
        if ROUNDED.fullmatch(p['pro_campaign'] or '') and p['pro_campaign'].endswith('000'):
            p['pro_campaign'] = 'ID rounded in the export'
            p['campaign_basis'] = 'id_rounded_in_export'
        if w['_label'] == 'Lead' and p['pro_category'] == 'Advertising':
            # under the campaign: the ad set (Google: the ad group), then the ad. On search the keyword is what the
            # buyer typed, so it stands in the ad's place; elsewhere the ad's name beats its ID.
            p['pro_adset'] = piece(w['utm_adset'])
            name = w['utm_content'] if len(w['utm_content']) > 2 and not w['utm_content'].isdigit() else ''
            if p['pro_medium'] in ('Search', 'Shopping') and w['utm_term']:
                p['pro_ad'] = 'keyword: ' + w['utm_term'].lower()
            else:
                p['pro_ad'] = name or piece(w['utm_adid'] or w['utm_content'])
        elif w['_label'] == 'Lead':
            p['pro_adset'] = p['pro_ad'] = NA
        else:
            p['pro_adset'] = p['pro_ad'] = w['_label']
        d = when(w['received_at'])
        rec = {'lead_id': w['lead_id'], 'person_id': w['person_id'], 'month': d.strftime('%Y-%m') if d else '', 'day': d.strftime('%Y-%m-%d') if d else '', 'label': w['_label'],
               'stage': STAGES[w['_stage']] if w['_label'] == 'Lead' else '', 'fraud': w['_fraud'] if w['_label'] == 'Lead' else 0}
        rec.update({f: w[f] for f in TRACKING + ['form_id', 'capture_method', 'lead_status', 'result_code']})
        rec.update(p)
        # the campaign name as it arrived: its own column, else the capture URL's tag
        rec['campaign_raw'] = w['utm_campaign'] or RS.url_tags(w['capture_url']).get('utm_campaign', '')
        rec['capture_host'] = h
        out.append(rec)
    cols = ['lead_id', 'person_id', 'month', 'day', 'label', 'stage', 'fraud', 'brand_name'] + RS.PRO_COLS + ['pro_adset', 'pro_ad'] + TRACKING + ['form_id', 'capture_method', 'lead_status', 'result_code']
    write_csv(os.path.join(a.out, 'leads_resolved.csv'), out, cols)

    # monthly views for a dashboard: the raw fields as they are, and the PRO fields
    # the raw view counts every record with its own outcome, as a CRM report would
    rawo = []
    for x, w in zip(rows, work):
        st = 0
        for f in ('lead_status', 'result_code'):
            m = smap.get((f, RS.norm(x[f]))) if x[f] else None
            if m and m.get('stage') in STAGES:
                st = max(st, STAGES.index(m['stage']))
        if x['submitted_at']:
            st = max(st, 1)
        rawo.append(st)
    agg = collections.defaultdict(lambda: [0, 0, 0])
    for x, r, st in zip(rows, out, rawo):
        g = agg[(r['month'], x['utm_source'] or '(blank)', x['utm_medium'] or '(blank)')]
        g[0] += 1; g[1] += st >= 1; g[2] += st >= 2
    write_csv(os.path.join(a.out, 'raw_view.csv'), [{'month': k[0], 'source_raw': k[1], 'medium_raw': k[2], 'records': v[0], 'submitted': v[1], 'approved': v[2]} for k, v in sorted(agg.items())],
              ['month', 'source_raw', 'medium_raw', 'records', 'submitted', 'approved'])
    pk = ['month', 'label', 'pro_brand', 'brand_name', 'pro_capture_group', 'pro_capture_method', 'pro_class', 'pro_category', 'pro_source', 'pro_medium']
    pagg = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in out:
        g = pagg[tuple(r[c] for c in pk)]
        g[0] += 1; g[1] += r['stage'] in ('submitted', 'approved'); g[2] += r['stage'] == 'approved'; g[3] += int(r['fraud'])
    write_csv(os.path.join(a.out, 'pro_view.csv'), [dict(zip(pk, k), records=v[0], submitted=v[1], approved=v[2], fraud=v[3]) for k, v in sorted(pagg.items())],
              pk + ['records', 'submitted', 'approved', 'fraud'])

    # under the medium: campaign, ad set and ad, leads only, the whole period
    dk = ['brand_name', 'pro_capture_group', 'pro_source', 'pro_medium', 'pro_campaign', 'pro_adset', 'pro_ad']
    dagg = collections.defaultdict(lambda: [0, 0, 0, 0, ''])
    for r in out:
        if r['label'] != 'Lead':
            continue
        g = dagg[tuple(r[c] for c in dk)]
        g[0] += 1; g[1] += r['stage'] in ('submitted', 'approved'); g[2] += r['stage'] == 'approved'; g[3] += int(r['fraud']); g[4] = max(g[4], r['day'])
    # last_lead lets a report call a campaign, ad set or ad active or inactive against the export's last lead
    write_csv(os.path.join(a.out, 'pro_view_detail.csv'), [dict(zip(dk, k), records=v[0], submitted=v[1], approved=v[2], fraud=v[3], last_lead=v[4]) for k, v in sorted(dagg.items())],
              dk + ['records', 'submitted', 'approved', 'fraud', 'last_lead'])

    # what the campaign map did: each readable campaign and the raw names it took in
    cu = collections.Counter((r['pro_source'], r['pro_campaign'], r['campaign_raw']) for r in out
                             if r['label'] == 'Lead' and r['pro_category'] == 'Advertising' and r['campaign_raw'])
    write_csv(os.path.join(a.out, 'campaign_map_use.csv'),
              [{'pro_source': k[0], 'pro_campaign': k[1], 'raw_campaign': k[2], 'leads': v} for k, v in sorted(cu.items(), key=lambda t: (t[0][0], t[0][1], -t[1]))],
              ['pro_source', 'pro_campaign', 'raw_campaign', 'leads'])

    # 6. coverage and the fix list
    L = [r for r in out if r['label'] == 'Lead']
    nl = len(L) or 1
    lab = collections.Counter(r['label'] for r in out)
    cov = [{'section': 'records', 'item': 'records in the export', 'count': n, 'pct': 100.0}]
    for k in ('Lead', 'Duplicate', 'Test', 'Spam', 'OoS'):
        if lab.get(k):
            cov.append({'section': 'records', 'item': k, 'count': lab[k], 'pct': round(100 * lab[k] / n, 1)})
    for f in EVIDENCE:
        c = sum(1 for r, x in zip(out, rows) if r['label'] == 'Lead' and x[f])
        cov.append({'section': 'fields (leads with it filled)', 'item': f, 'count': c, 'pct': round(100 * c / nl, 1)})
    for f in ('pro_brand', 'pro_capture_method', 'pro_conversion_point', 'pro_category', 'pro_source', 'pro_medium', 'pro_campaign'):
        bf = f.replace('pro_', '') + '_basis'
        z = sum(1 for r in L if r[f] == NA); u = sum(1 for r in L if r[bf].endswith('_unmapped'))
        cov.append({'section': 'values (leads with no value)', 'item': f, 'count': z, 'pct': round(100 * z / nl, 1)})
        cov.append({'section': 'values (leads on a value no map knows yet)', 'item': f, 'count': u, 'pct': round(100 * u / nl, 1)})
    write_csv(os.path.join(a.out, 'coverage.csv'), cov, ['section', 'item', 'count', 'pct'])

    def add(n_, what, where, how):
        if n_:
            fix.append({'records': n_, 'what': what, 'fix_in': where, 'how': how})
    for (f, v), c in blanked.most_common():
        add(c, f'{f} holds unfilled tracking text "{v}"', 'ad platform tracking template', 'the template sends the macro name instead of its value: check the parameter and its macro on that platform')
    for (f, v), c in empty.most_common():
        add(c, f'{f} holds "{v}", a word for no value', 'the form or the link that writes ' + f, 'a placeholder word is written when the value is missing; it is read as missing')
    for v, c in nots.most_common():
        add(c, f'utm_source holds "{v}", which is not a source', 'the form or the link that writes utm_source', 'something other than a platform is written into the source tag; the map reads it as missing')
    for r_ in inv:
        m_ = re.search(r'rounded_ids \(([\d,]+)\)', r_['flags'])
        if m_:
            add(int(m_.group(1).replace(',', '')), f'{r_["export_column"]} holds long IDs rounded to 15 digits', 'the export (a spreadsheet saved the IDs as numbers)', 'export IDs as text; a rounded ID matches the wrong ad or none')
    add(multi, 'form_id holds several form IDs in one cell', 'the CRM field that stores the form', 'the field appends instead of keeping the first form; the first one is used')
    add(sum(1 for r in out if r['label'] == 'Test'), 'records from a test site or marked test', 'the form on the test site', 'test traffic reached the live CRM; it is labeled Test and left out')
    add(sum(new_status.values()), f'{len(new_status)} status or result-code values the status map does not know', 'maps/MAP_STATUS.csv', 'fill in label, stage and fraud for each row of status_values_new.csv')
    for f, mapname in (('brand', 'MAP_BRAND'), ('capture_method', 'MAP_CAPTURE'), ('conversion_point', 'MAP_FORM'), ('source', 'MAP_SOURCE'), ('medium', 'MAP_MEDIUM'), ('campaign', 'MAP_CAMPAIGN')):
        vals = collections.Counter(r['pro_' + f] for r in L if r[f + '_basis'].endswith('_unmapped'))
        add(sum(vals.values()), f'{len(vals)} {f.replace("_", " ")} values no map knows yet', f'maps/{mapname}.csv', 'run update_maps.py, then fill in each new row')
    add(sum(1 for r, w in zip(out, work) if r['label'] == 'Lead' and RS.norm(w['utm_medium'] or RS.url_tags(w['capture_url']).get('utm_medium', '')) == 'organic'),
        'leads whose link is tagged utm_medium=organic', 'the links that carry the tag',
        'organic is a visit that arrives with no tags, so a tag never says organic; the word is dropped and the lead is read from its other evidence. Tag the link with its real medium (content for your own posts, email for email)')
    add(sum(1 for r, w in zip(out, work) if r['label'] == 'Lead' and r['pro_capture_group'] == 'Web' and not w['form_id']), 'web leads with no form ID', 'the web forms', 'every form should write its own ID, hard-coded')
    ad = [r for r in L if r['pro_category'] == 'Advertising']
    add(sum(1 for r in ad if r['pro_medium'] == NA), 'ad leads with no medium', 'ad platform tracking template', 'utm_medium is missing or unfilled; the medium is the first cut of the platform spend')
    add(sum(1 for r in ad if r['pro_campaign'] == NA), 'ad leads with no campaign', 'ad platform tracking template', 'utm_campaign or utm_campaignid is missing')
    add(sum(1 for r, x in zip(out, work) if r['label'] == 'Lead' and r['pro_category'] == 'Advertising' and not x['utm_adid']), 'ad leads with no ad ID', 'ad platform tracking template', 'utm_adid carries the ad ID; without it nothing below the campaign can be read')
    add(sum(1 for r in ad if r['pro_adset'] == 'ID rounded in the export' or r['pro_ad'] == 'ID rounded in the export'), 'ad leads whose ad set or ad ID was rounded in the export', 'the export', 'export IDs as text, then join each platform spend export on the ID for the ad set and ad names')
    add(sum(1 for r in L if r['pro_source'] == NA), 'leads with no source after every piece of evidence', 'what is missing is evidence too', 'with no capture URL these did not come through a web form: read them as their own group')
    fix.sort(key=lambda r: -r['records'])
    for i, r in enumerate(fix, 1):
        r['rank'] = i
    write_csv(os.path.join(a.out, 'fix_list.csv'), fix, ['rank', 'records', 'what', 'fix_in', 'how'])

    # 7. suggested map rows, for a person to review (analysis/accept_suggestions.py adds the ones marked yes)
    sugg = SM.suggest(out, new_status, a.maps)
    write_csv(os.path.join(a.out, 'map_suggestions.csv'), sugg, SM.COLUMNS)

    # before and after, one static page
    E = html.escape
    def tbl(rows_, cols_):
        return '<table><tr>' + ''.join(f'<th>{E(c)}</th>' for c in cols_) + '</tr>' + ''.join('<tr>' + ''.join(f'<td>{E(str(r.get(c, "")))}</td>' for c in cols_) + '</tr>' for r in rows_) + '</table>'
    def top(counter, label):
        tot = sum(counter.values()) or 1
        return [{label: k, 'records': f'{v:,}', 'share': f'{100 * v / tot:.1f}%'} for k, v in counter.most_common(12)]
    raw_src = collections.Counter(x['utm_source'] or '(blank)' for x in rows)
    raw_med = collections.Counter(x['utm_medium'] or '(blank)' for x in rows)
    pro_line = collections.Counter(f"{r['pro_brand']} / {r['pro_capture_group']} / {r['pro_source']} / {r['pro_medium']}" for r in L)
    page = f"""<!doctype html><meta charset="utf-8"><title>Before and after: progressive attribution</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#1a1a1a}}h1{{font-size:22px}}h2{{font-size:17px;margin-top:28px}}
.cols{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}table{{border-collapse:collapse;width:100%;font-size:13px}}th,td{{border-bottom:1px solid #ddd;padding:4px 6px;text-align:left}}
td:nth-child(n+2){{font-variant-numeric:tabular-nums}}.note{{color:#555}}</style>
<h1>Before and after: progressive attribution</h1>
<p class="note">{E(TRUST)}</p>
<p class="note">{E(os.path.basename(a.export))}: {n:,} records. {lab.get('Lead', 0):,} leads, {lab.get('Duplicate', 0):,} duplicates, {lab.get('Test', 0):,} tests{', ' + format(lab.get('Spam', 0), ',') + ' spam' if lab.get('Spam') else ''}{', ' + format(lab.get('OoS', 0), ',') + ' out of scope' if lab.get('OoS') else ''}: every record accounted for.</p>
<div class="cols"><div><h2>Before: the source field as it is</h2>{tbl(top(raw_src, 'utm_source'), ['utm_source', 'records', 'share'])}<h2>Before: the medium field as it is</h2>{tbl(top(raw_med, 'utm_medium'), ['utm_medium', 'records', 'share'])}</div>
<div><h2>After: brand / capture group / source / medium, leads only</h2>{tbl(top(pro_line, 'line'), ['line', 'records', 'share'])}<h2>Coverage</h2>{tbl([c for c in cov if c['section'] != 'fields (leads with it filled)'], ['section', 'item', 'count', 'pct'])}</div></div>
<h2>Fix list, largest first</h2>{tbl(fix, ['rank', 'records', 'what', 'fix_in', 'how'])}"""
    with open(os.path.join(a.out, 'before_after.html'), 'w', encoding='utf-8') as fh:
        fh.write(page)

    print(f"records: {n:,} = " + ' + '.join(f'{v:,} {k.lower()}' for k, v in lab.most_common()))
    for c in cov:
        if c['section'].startswith('values (leads with no'):
            print(f"  no {c['item'][4:]:<17}{c['pct']:5.1f}% of leads")
    print('fix list:')
    for r in fix[:8]:
        print(f"  {r['rank']:>2}. {r['records']:>6,}  {r['what']}")
    if sugg:
        k = collections.Counter(s_['map'] for s_ in sugg)
        print('map suggestions to review: ' + ', '.join(f'{v} for {m}' for m, v in k.items())
              + ' (map_suggestions.csv: mark accept=yes, then run analysis/accept_suggestions.py)')
    print('report: ' + ', '.join(sorted(os.listdir(a.out))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
