#!/usr/bin/env python3
"""Suggest map rows for a person to review.  Broad Eye Solutions · Signals and Attribution Blueprint · MIT License

progressive.py calls this at the end of every run and writes map_suggestions.csv to the report folder. Every row is a
suggestion with its reason, never a decision: nothing reaches a map until someone marks the row and runs
analysis/accept_suggestions.py. Three kinds:

  MAP_CAMPAIGN  campaign names on one platform that are one campaign written different ways: the same letters in a
                different case or with different separators, a shared prefix dropped (Acme_Search_Pumps, Pumps,
                search_pumps), or a name cut short. Names that differ only by a number are never merged: numbered
                campaigns are different campaigns. When one name in the group is already in the map, the others are
                suggested onto its readable name.
  MAP_STATUS    status and result-code values the map doesn't know, with a label, stage and fraud flag read from the
                words in them (approved, funded, won; submitted, underwriting; fraud; duplicate; test; spam).
  MAP_MEDIUM    medium values the map doesn't know for that source that are a spelling of one it does know.
  MAP_SOURCE    the same for source values.
  MAP_BRAND     the sites your leads' capture URLs come from, when the brand map doesn't know them yet: the first map a
                new export needs. Each is suggested as Brand; set Non-Brand for a sub-brand or a partner's site.
"""
import collections
import csv
import os
import re

SPLIT = re.compile(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+')


def squeeze(s):
    return re.sub(r'[^a-z0-9]+', '', (s or '').lower())


def tokens(name):
    return [t.lower() for t in SPLIT.findall(name or '')]


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _near(a, b):
    """One letter added, dropped or changed, or two next to each other swapped, on names long enough for that to be a
    typo and not another word."""
    if a == b or min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1:
        return a == b
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        if len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]:
            return True
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:] or (len(a) == len(b) and a[i + 1:] == b[i + 1:])


def campaign_groups(names):
    """names: {raw name: leads}, all on one platform. Returns a list of groups (lists of raw names), each with a reason."""
    toks = {n: tokens(n) for n in names}
    # a prefix shared by three or more names is the account's naming convention, not part of the campaign
    lead = collections.Counter()
    for t in toks.values():
        for k in range(1, len(t)):
            lead[tuple(t[:k])] += 1
    def core(n):
        t = toks[n]
        for k in range(len(t) - 1, 0, -1):
            if lead[tuple(t[:k])] >= 3:
                c = ''.join(t[k:])
                return c if not c.isdigit() else ''.join(t)   # a bare number names nothing on its own
        return ''.join(t)
    key = {n: core(n) for n in names}
    parent = {n: n for n in names}
    why = {}
    def find(n):
        while parent[n] != n:
            n = parent[n]
        return n
    def join(a, b, reason):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
            why.setdefault(ra, set()).add(reason)
    ns = sorted(names, key=lambda n: -names[n])
    for i, a in enumerate(ns):
        for b in ns[i + 1:]:
            sa, sb = squeeze(a), squeeze(b)
            if sa == sb:
                join(a, b, 'the same name in a different case or with different separators')
            elif key[a] == key[b] and len(key[a]) >= 4:
                join(a, b, 'the same campaign with the account prefix dropped')
            elif re.sub(r'\d', '', sa) == re.sub(r'\d', '', sb):
                continue   # differ only in their numbers: different campaigns
            elif min(len(sa), len(sb)) >= 12 and (sa.startswith(sb) or sb.startswith(sa)) and min(len(sa), len(sb)) >= 0.85 * max(len(sa), len(sb)):
                join(a, b, 'the same name, cut short')
            elif min(len(sa), len(sb)) >= 8 and _near(sa, sb):
                join(a, b, 'one letter apart: a typo')
    groups = collections.defaultdict(list)
    for n in ns:
        groups[find(n)].append(n)
    return [(g, '; '.join(sorted(why.get(r, [])))) for r, g in groups.items() if len(g) > 1]


def suggest(records, new_status, maps_folder):
    """records: progressive.py's resolved records (leads carry pro_* and *_basis). new_status: Counter of (field, value)."""
    out = []
    leads = [r for r in records if r.get('label') == 'Lead']

    # campaigns: every campaign name seen on an ad lead, grouped per platform; mapped names lend their readable name
    mapped = {}
    for r in _read(os.path.join(maps_folder, 'MAP_CAMPAIGN.csv')):
        if (r.get('campaign_name') or '').strip():
            mapped[((r.get('platform') or '').strip().lower(), r['campaign_name'].strip())] = (r.get('override') or r.get('pro_campaign') or '').strip()
    by_plat = collections.defaultdict(collections.Counter)
    for r in leads:
        name = r.get('campaign_raw') or r.get('utm_campaign')
        if r.get('pro_category') == 'Advertising' and name:
            by_plat[r['pro_source']][name] += 1
    for plat, names in sorted(by_plat.items()):
        for group, reason in campaign_groups(names):
            known = [mapped[(plat, n)] for n in group if (plat, n) in mapped and mapped[(plat, n)]]
            if known:
                name, basis = known[0], 'already in the map as "' + known[0] + '"'
            else:
                top = max(group, key=lambda n: names[n])
                name, basis = re.sub(r'[_\-|]+', ' ', top).strip(), 'named after its most used spelling, ' + top
            for n in group:
                if (plat, n) in mapped:
                    continue
                out.append({'map': 'MAP_CAMPAIGN', 'match_on': 'platform=' + plat, 'raw_value': n, 'records': names[n],
                            'set': 'pro_campaign=' + name,
                            'why': f'one campaign with {", ".join(x for x in group if x != n)} ({reason}); {basis}', 'accept': ''})

    # statuses: read the words
    for (field, v), c in new_status.most_common():
        w = v.lower()
        label, stage, fraud, said = 'Lead', 'lead', 'no', []
        if re.search(r'fraud|cheat|scam', w):
            fraud = 'yes'; said.append('fraud')
        if re.search(r'dup', w):
            label = 'Duplicate'; said.append('duplicate')
        elif re.search(r'\btest', w):
            label = 'Test'; said.append('test')
        elif re.search(r'spam|junk|bot\b', w):
            label = 'Spam'; said.append('spam')
        if re.search(r'approv|fund(ed|ing)|\bwon\b|closed.?won|activated|booked', w):
            stage = 'approved'; said.append('approved/funded/won')
        elif re.search(r'submi|underwrit|^sub\b|^sub[-_ ]', w):
            stage = 'submitted'; said.append('submitted/underwriting')
        if not said:
            continue   # nothing in the words to go on: it stays in status_values_new.csv for a person
        out.append({'map': 'MAP_STATUS', 'match_on': 'field=' + field, 'raw_value': v, 'records': c,
                    'set': f'label={label}; stage={stage}; fraud={fraud}',
                    'why': 'the value says ' + ', '.join(said) + '. Check that the stage is right for your process', 'accept': ''})

    # mediums and sources: a spelling of a value the map already knows
    med = collections.defaultdict(dict)
    for r in _read(os.path.join(maps_folder, 'MAP_MEDIUM.csv')):
        med[(r.get('pro_source') or '').strip().lower()][squeeze(r['raw_value'])] = (r.get('override') or r.get('pro_medium') or '').strip()
    src = {squeeze(r['raw_value']): (r.get('override') or r.get('pro_source') or '').strip() for r in _read(os.path.join(maps_folder, 'MAP_SOURCE.csv'))}
    um = collections.Counter((r['pro_source'], r['utm_medium']) for r in leads if r.get('medium_basis', '').endswith('_unmapped') and r.get('utm_medium'))
    for (s, v), c in um.most_common():
        known = med.get(s, {})
        hit = known.get(squeeze(v)) or next((known[k] for k in known if _near(k, squeeze(v))), '')
        if hit:
            out.append({'map': 'MAP_MEDIUM', 'match_on': 'pro_source=' + s, 'raw_value': v, 'records': c, 'set': 'pro_medium=' + hit,
                        'why': f'a spelling of a {s} medium the map knows ({hit})', 'accept': ''})
    us = collections.Counter(r['utm_source'] for r in leads if r.get('source_basis', '').endswith('_unmapped') and r.get('utm_source'))
    for v, c in us.most_common():
        hit = src.get(squeeze(v)) or next((src[k] for k in src if _near(k, squeeze(v))), '')
        if hit and hit != 'not_a_source':
            out.append({'map': 'MAP_SOURCE', 'match_on': '', 'raw_value': v, 'records': c, 'set': 'pro_source=' + hit,
                        'why': f'a spelling of a source the map knows ({hit})', 'accept': ''})
    # brands: the sites the capture URLs come from that no brand row knows yet
    hosts = collections.Counter(r.get('capture_host') for r in leads if r.get('brand_basis') == 'brand_unmapped' and r.get('capture_host'))
    for h, c in hosts.most_common():
        if c < max(5, 0.005 * len(leads)):
            break
        out.append({'map': 'MAP_BRAND', 'match_on': 'key_type=domain', 'raw_value': h, 'records': c,
                    'set': f'brand_name={h}; pro_brand=Brand',
                    'why': 'a site your capture URLs come from. Set brand_name to the brand as you name it, and pro_brand to Non-Brand if it is a sub-brand or a partner site', 'accept': ''})
    return out


COLUMNS = ['map', 'match_on', 'raw_value', 'records', 'set', 'why', 'accept']
