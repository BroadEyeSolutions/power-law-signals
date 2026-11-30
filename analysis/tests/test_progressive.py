"""progressive.py against the synthetic CRM export, whose answer is known (analysis/sample/generate_crm_export.py)."""
import contextlib
import csv
import glob
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'analysis'))
sys.path.insert(0, os.path.join(ROOT, 'analysis', 'sample'))
import accept_suggestions  # noqa: E402
import generate_crm_export  # noqa: E402
import progressive  # noqa: E402


def rows(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def run(*argv):
    with contextlib.redirect_stdout(io.StringIO()):
        return progressive.main(list(argv))


class KnownAnswer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.answer = generate_crm_export.generate(cls.tmp)
        cls.export = os.path.join(cls.tmp, 'crm_export.csv')
        cls.maps = os.path.join(cls.tmp, 'maps')
        shutil.copytree(os.path.join(ROOT, 'maps'), cls.maps)
        cls.out = os.path.join(cls.tmp, 'report')
        cls.code = run(cls.export, '--column-map', os.path.join(ROOT, 'templates', 'column_map.csv'), '--maps', cls.maps, '--out', cls.out)
        cls.leads = rows(os.path.join(cls.out, 'leads_resolved.csv'))
        cls.fix = rows(os.path.join(cls.out, 'fix_list.csv'))
        cls.sugg = rows(os.path.join(cls.out, 'map_suggestions.csv'))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def fixed(self, text):
        hit = [int(r['records']) for r in self.fix if text in r['what']]
        self.assertEqual(len(hit), 1, text)
        return hit[0]

    def test_every_record_accounted_for(self):
        self.assertEqual(self.code, 0)
        lab = {}
        for r in self.leads:
            lab[r['label']] = lab.get(r['label'], 0) + 1
        a = self.answer
        self.assertEqual(len(self.leads), a['records'])
        self.assertEqual((lab.get('Lead'), lab.get('Duplicate'), lab.get('Test')), (a['leads'], a['duplicates'], a['tests']))

    def test_outcomes_roll_up_to_the_lead(self):
        L = [r for r in self.leads if r['label'] == 'Lead']
        self.assertEqual(sum(r['stage'] in ('submitted', 'approved') for r in L), self.answer['submitted'])
        self.assertEqual(sum(r['stage'] == 'approved' for r in L), self.answer['approved'])

    def test_every_planted_trap_is_on_the_fix_list(self):
        t = self.answer['traps']
        self.assertEqual(self.fixed('unfilled tracking text "{{site_source_name}}"'), t['macro_medium'])
        self.assertEqual(self.fixed('unfilled tracking text "gclid"'), t['gclid_word'])
        self.assertEqual(self.fixed('holds "New Order"'), t['store_event'])
        self.assertEqual(self.fixed('holds "none", a word for no value'), t['none_campaign'])
        self.assertEqual(self.fixed('Ad ID holds long IDs rounded'), t['rounded_ad_id'])
        self.assertEqual(self.fixed('several form IDs'), t['multi_form'])
        self.assertEqual(self.fixed('test site'), self.answer['tests'])

    def test_tags_left_only_in_the_page_url_are_still_read(self):
        ids = set(self.answer['tags_only_in_url_ids'])
        got = [r for r in self.leads if r['lead_id'] in ids]
        self.assertEqual(len(got), self.answer['traps']['tags_only_in_url'])
        self.assertTrue(all(r['pro_source'] == 'meta' and r['source_basis'].startswith('capture_url') for r in got))

    def test_an_ip_address_or_user_agent_puts_a_lead_on_the_website(self):
        ids = set(self.answer['url_lost_ids'])
        got = [r for r in self.leads if r['lead_id'] in ids]
        self.assertEqual(len(got), self.answer['traps']['url_lost'])
        self.assertTrue(all(r['pro_capture_group'] == 'Web' and r['capture_group_basis'] == 'ip_address' for r in got))
        nonweb = [r for r in self.leads if r['label'] == 'Lead' and r['pro_capture_group'] == 'Non-Web']
        self.assertTrue(nonweb and all(r['pro_source'] == 'zNAA' for r in nonweb))

    def test_the_lookalike_form_id_column_is_flagged(self):
        inv = {r['export_column']: r for r in rows(os.path.join(self.out, 'field_inventory.csv'))}
        self.assertIn('id_like', inv['Form Entry #']['flags'])
        self.assertIn('personal', inv['Email']['flags'])

    def test_no_personal_data_in_any_output(self):
        for f in glob.glob(os.path.join(self.out, '*')):
            with open(f, encoding='utf-8') as fh:
                text = fh.read()
            self.assertNotIn('@example.net', text, f)
            self.assertNotIn('555-01', text, f)
            self.assertNotIn('Example Business', text, f)
            self.assertNotIn('203.0.113.', text, f)

    def test_trust_line_on_the_page(self):
        with open(os.path.join(self.out, 'before_after.html'), encoding='utf-8') as fh:
            self.assertIn('nothing is sent anywhere', fh.read())

    def test_campaign_spellings_are_suggested_as_one(self):
        c = [r for r in self.sugg if r['map'] == 'MAP_CAMPAIGN']
        google = {r['raw_value']: r['set'] for r in c if r['match_on'] == 'platform=google'}
        self.assertEqual(google, {'Search_Brand': 'pro_campaign=Search · brand', 'brand': 'pro_campaign=Search · brand'})
        meta = {r['raw_value'] for r in c if r['match_on'] == 'platform=meta'}
        self.assertEqual(meta, set(self.answer['campaign_merges']['meta']))
        for n in self.answer['never_merged']:
            self.assertFalse(any(n in r['why'] or r['raw_value'] == n for r in c), n)

    def test_status_words_are_read(self):
        s = {r['raw_value']: r['set'] for r in self.sugg if r['map'] == 'MAP_STATUS'}
        self.assertEqual(s, {'Submitted - Underwriting': 'label=Lead; stage=submitted; fraud=no',
                             'Funded': 'label=Lead; stage=approved; fraud=no',
                             'Fraud - Declined': 'label=Lead; stage=lead; fraud=yes'})

    def test_accepting_the_suggestions_changes_only_what_it_should(self):
        maps = os.path.join(self.tmp, 'maps_accepted')
        shutil.copytree(self.maps, maps)
        sugg = os.path.join(self.tmp, 'accepted.csv')
        with open(sugg, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(self.sugg[0].keys()))
            w.writeheader()
            w.writerows([{**r, 'accept': 'yes'} for r in self.sugg])
        with contextlib.redirect_stdout(io.StringIO()):
            accept_suggestions.main([sugg, '--maps', maps, '--write'])
            accept_suggestions.main([sugg, '--maps', maps, '--write'])   # a second run adds nothing
        camp = rows(os.path.join(maps, 'MAP_CAMPAIGN.csv'))
        self.assertEqual(len({r['campaign_key'] for r in camp}), len(camp))
        self.assertEqual(sum(r['campaign_name'] in ('Search_Brand', 'brand') for r in camp), 2)
        out = os.path.join(self.tmp, 'report2')
        run(self.export, '--column-map', os.path.join(ROOT, 'templates', 'column_map.csv'), '--maps', maps, '--out', out)
        L = [r for r in rows(os.path.join(out, 'leads_resolved.csv')) if r['label'] == 'Lead']
        after = self.answer['after_accepting']
        self.assertEqual(sum(r['stage'] in ('submitted', 'approved') for r in L), after['submitted'])
        self.assertEqual(sum(r['stage'] == 'approved' for r in L), after['approved'])
        self.assertEqual(sum(int(r['fraud']) for r in L), after['fraud'])
        use = [r for r in rows(os.path.join(out, 'campaign_map_use.csv')) if r['pro_campaign'] == 'Search · brand']
        self.assertEqual({r['raw_campaign'] for r in use}, set(self.answer['campaign_merges']['google']))


    def test_a_new_export_gets_its_sites_suggested_as_brands(self):
        maps = os.path.join(self.tmp, 'maps_nobrand')
        shutil.copytree(self.maps, maps)
        with open(os.path.join(maps, 'MAP_BRAND.csv'), encoding='utf-8') as f:
            head = f.readline()
        with open(os.path.join(maps, 'MAP_BRAND.csv'), 'w', encoding='utf-8') as f:
            f.write(head)
        out = os.path.join(self.tmp, 'report3')
        run(self.export, '--column-map', os.path.join(ROOT, 'templates', 'column_map.csv'), '--maps', maps, '--out', out)
        b = [r for r in rows(os.path.join(out, 'map_suggestions.csv')) if r['map'] == 'MAP_BRAND']
        self.assertEqual([r['raw_value'] for r in b], ['example.com'])   # the staging site is a test, never a brand


class Spellings(unittest.TestCase):
    def test_typos_are_near_and_other_words_are_not(self):
        import suggest_maps as SM
        for a, b in [('google', 'gogle'), ('google', 'googel'), ('facebook', 'facebok'), ('facebook', 'faceboook')]:
            self.assertTrue(SM._near(a, b), (a, b))
        for a, b in [('google', 'meta'), ('bing', 'bong'), ('partner', 'parents')]:
            self.assertFalse(SM._near(a, b), (a, b))


class Columns(unittest.TestCase):
    def test_loose_names(self):
        for h, f in [('UTM Source', 'utm_source'), ('utm_campaign__c', 'utm_campaign'), ('Landing Page', 'capture_url'),
                     ('Person - ID', 'person_id'), ('Lead - ID', 'lead_id'), ('Google Click ID', 'gclid'), ('Created Date', 'received_at')]:
            self.assertEqual(progressive.LOOSE_BY.get(progressive.squeeze(h)), f, h)

    def test_presets_name_only_blueprint_fields(self):
        for crm in progressive.CRMS:
            for r in rows(os.path.join(ROOT, 'templates', 'column_maps', crm + '.csv')):
                self.assertIn(r['field'], progressive.FIELDS + [''], (crm, r))

    def test_stops_when_there_is_no_evidence(self):
        tmp = tempfile.mkdtemp()
        try:
            p = os.path.join(tmp, 'x.csv')
            with open(p, 'w', newline='') as f:
                csv.writer(f).writerows([['First Name', 'Email'], ['A', 'a@example.net']])
            self.assertEqual(run(p, '--out', os.path.join(tmp, 'r')), 2)
        finally:
            shutil.rmtree(tmp)


if __name__ == '__main__':
    unittest.main()
