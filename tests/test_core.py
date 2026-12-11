
import csv
import tempfile
import unittest
from pathlib import Path

from unified_experiment import extended_events, make_predictor, metrics
from experiment_gui import analyze
from explain_signals import find_cards, make_html
from project_io import load_events, write_events


class CourseworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = extended_events(42)

    def test_dataset_reproduction(self):
        self.assertEqual(len(self.events), 10600)
        self.assertEqual(sum(event['label'] for event in self.events), 300)
        self.assertEqual(self.events, extended_events(42))

    def test_main_metric_reproduction(self):
        modes = {}
        for mode in ('amount', 'structural', 'temporal'):
            predicted = set()
            predict = make_predictor(mode, 60)
            for event in self.events:
                predicted.update(predict(event))
            modes[mode] = metrics(self.events, predicted)
        self.assertEqual(
            (modes['temporal']['tp'], modes['temporal']['fp']),
            (300, 209)
        )
        self.assertAlmostEqual(modes['temporal']['f1'], 0.742, places=3)
        self.assertEqual(modes['amount']['tp'], 0)
        self.assertEqual(modes['structural']['fp'], 224)

    def test_gui_analysis_without_window(self):
        result, ids, rule = analyze(self.events, 60)
        self.assertEqual(result['temporal']['fp'], 209)
        self.assertEqual(rule, 'split')
        self.assertEqual(ids, [92, 95, 97])

    def test_html_report(self):
        cards = find_cards(self.events, 60)
        self.assertEqual(len(cards), 232)
        page = make_html(cards[:1], 'Тест <title>')
        self.assertIn('Тест &lt;title&gt;', page)
        self.assertIn('не доказывают мошенничество', page)
        self.assertIn('data-search=', page)

    def test_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / 'data.csv'
            write_events(path, self.events[:15])
            rows = load_events(path)
            self.assertEqual(len(rows), 15)
            self.assertEqual(rows[0]['id'], self.events[0]['id'])
            self.assertEqual(rows[0]['src'], self.events[0]['src'])

    def test_reject_duplicate_csv_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / 'bad.csv'
            path.write_text(
                'id,t,src,dst,amount,label,scenario\n'
                '1,0,1,2,100,0,bg\n'
                '1,1,2,3,200,0,bg\n',
                encoding='utf-8'
            )
            with self.assertRaisesRegex(ValueError, 'Повторяющийся'):
                load_events(path)


if __name__ == '__main__':
    unittest.main()
