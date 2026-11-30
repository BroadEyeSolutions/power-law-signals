"""The guide's illustrative book, run through progressive.py: the tool's own fields report the guide's numbers."""
import collections
import contextlib
import csv
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'analysis'))
sys.path.insert(0, os.path.join(ROOT, 'analysis', 'sample'))
import generate_guide_book  # noqa: E402
import progressive  # noqa: E402


def rows(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


class GuideBook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        book = os.path.join(cls.tmp, 'guide_book')
        cls.a = generate_guide_book.generate(book)
        out = os.path.join(cls.tmp, 'report')
        with contextlib.redirect_stdout(io.StringIO()):
            progressive.main([os.path.join(book, 'crm_export.csv'), '--column-map', os.path.join(book, 'column_map.csv'),
                              '--maps', os.path.join(book, 'maps'), '--out', out])
        cls.all = rows(os.path.join(out, 'leads_resolved.csv'))
        cls.L = [r for r in cls.all if r['label'] == 'Lead']
        cls.inv = {r['export_column']: r for r in rows(os.path.join(out, 'field_inventory.csv'))}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def count(self, key, rows=None):
        return dict(collections.Counter(key(r) for r in (self.L if rows is None else rows)))

    def test_every_record_accounted_for(self):
        self.assertEqual(len(self.all), self.a['records'])
        self.assertEqual(self.count(lambda r: r['label'], self.all), self.a['labels'])

    def test_the_lead_source_field_is_blank_on_4950(self):
        filled = self.a['records'] - self.a['lead_source_blank']
        self.assertAlmostEqual(float(self.inv['Lead Source']['filled_pct']), round(100 * filled / self.a['records'], 1), places=1)
        with open(os.path.join(self.tmp, 'guide_book', 'crm_export.csv'), newline='', encoding='utf-8') as f:
            self.assertEqual(sum(1 for r in csv.DictReader(f) if not r['Lead Source']), self.a['lead_source_blank'])
        self.assertEqual(self.inv['Lead Source']['field'], '')

    def test_brand_and_web(self):
        self.assertEqual(self.count(lambda r: r['pro_brand']), self.a['brand'])
        self.assertEqual(self.count(lambda r: r['pro_capture_group']), self.a['capture_group'])

    def test_on_the_website(self):
        web = [r for r in self.L if r['pro_capture_group'] == 'Web']
        ads = [r for r in web if r['pro_category'] == 'Advertising']
        self.assertEqual(self.count(lambda r: r['pro_source'], ads), self.a['web_advertising_by_source'])
        self.assertEqual(len(web) - len(ads), self.a['web_not_advertising'])
        z = self.a['znaa']
        self.assertEqual(sum(r['pro_medium'] == 'zNAA' for r in ads), z['web_ad_no_medium'])
        self.assertEqual(sum(r['pro_medium'] != 'zNAA' and r['pro_campaign'] == 'zNAA' for r in ads), z['web_ad_no_campaign'])
        self.assertEqual(sum(r['stage'] in ('submitted', 'approved') for r in ads), self.a['web_advertising_submitted'])

    def test_off_the_website(self):
        non = [r for r in self.L if r['pro_capture_group'] == 'Non-Web']
        got = self.count(lambda r: r['pro_capture_method'], non)
        for k, v in self.a['capture_method_non_web'].items():
            self.assertEqual(got.get(k), v, k)
        self.assertEqual(sum(r['pro_brand'] == 'Brand' and r['pro_category'] == 'Direct Sales' for r in self.L), self.a['brand_direct_sales'])
        calls = [r for r in non if r['pro_capture_method'] == 'Inbound Call']
        self.assertEqual(sum(r['pro_conversion_point'] == 'zNAA' for r in calls), self.a['znaa']['calls_no_tracking_number'])
        ev = [r for r in non if r['pro_capture_method'] == 'Event']
        self.assertEqual(sum(r['stage'] in ('submitted', 'approved') for r in ev), self.a['events_submitted'])

    def test_submissions_and_approvals(self):
        self.assertEqual(sum(r['stage'] in ('submitted', 'approved') for r in self.L), self.a['submitted'])
        self.assertEqual(sum(r['stage'] == 'approved' for r in self.L), self.a['approved'])


if __name__ == '__main__':
    unittest.main()
