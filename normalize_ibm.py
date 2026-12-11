import argparse
import csv
import json
import hashlib
from datetime import datetime
from decimal import Decimal
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('input')
    ap.add_argument('--output', default='external_data/ibm_aml')
    args = ap.parse_args()

    source = Path(args.input)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    counts = dict(
        raw=0,
        currency_excluded=0,
        self_excluded=0,
        amount_excluded=0
    )
    rows = []

    with source.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        header = next(reader)
        if header[:5] != [
            'Timestamp', 'From Bank', 'Account', 'To Bank', 'Account'
        ]:
            raise ValueError(
                'Unexpected IBM header; duplicate Account columns must be read positionally'
            )
        for position, r in enumerate(reader):
            counts['raw'] += 1
            if r[6] != 'US Dollar' or r[8] != 'US Dollar':
                counts['currency_excluded'] += 1
                continue
            a = (r[1], r[2])
            b = (r[3], r[4])
            if a == b:
                counts['self_excluded'] += 1
                continue
            amount = Decimal(r[7])
            if not amount.is_finite() or amount <= 0:
                counts['amount_excluded'] += 1
                continue
            rows.append(
                (
                    datetime.strptime(r[0], '%Y/%m/%d %H:%M'),
                    position, a, b, float(amount), int(r[10]), r[9]
                )
            )

    rows.sort(key=lambda r: (r[0], r[1]))
    if not rows:
        raise ValueError('No admissible rows')

    account_ids = {}

    def account(key):
        if key not in account_ids:
            account_ids[key] = len(account_ids)
        return account_ids[key]

    origin = rows[0][0]
    events = []
    for i, r in enumerate(rows):
        events.append(
            dict(
                id=i,
                t=int((r[0] - origin).total_seconds()),
                src=account(r[2]),
                dst=account(r[3]),
                amount=r[4],
                label=r[5],
                scenario='IBM:' + r[6]
            )
        )

    with (out / 'events.csv').open(
        'w', encoding='utf-8', newline=''
    ) as f:
        w = csv.DictWriter(f, fieldnames=list(events[0]))
        w.writeheader()
        w.writerows(events)

    with (out / 'accounts.csv').open(
        'w', encoding='utf-8', newline=''
    ) as f:
        w = csv.writer(f)
        w.writerow(['id', 'bank', 'account'])
        w.writerows((i, *key) for key, i in account_ids.items())

    report = dict(
        **counts,
        accepted=len(events),
        accounts=len(account_ids),
        positive=sum(e['label'] for e in events),
        first_time=str(origin),
        last_time=str(rows[-1][0]),
        currency='US Dollar',
        amount_field='Amount Paid',
        timestamp_resolution='minute; equal timestamps retain physical file order, not proven real execution order',
        raw_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        normalized_sha256=hashlib.sha256(
            (out / 'events.csv').read_bytes()
        ).hexdigest(),
        limitation='Bounded physical-file prefix, currency filtering and excluded self transfers; not a representative full IBM benchmark. Fixed thresholds are not calibrated to this dataset.'
    )
    (out / 'normalization.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding='utf-8'
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()