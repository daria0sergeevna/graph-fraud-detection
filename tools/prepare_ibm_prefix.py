"""Copy the first N *data rows* of a raw IBM CSV, keeping its header."""

import argparse
import csv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description='Копирование первых строк IBM CSV'
    )
    parser.add_argument('source', type=Path)
    parser.add_argument('--rows', type=int, default=100000)
    parser.add_argument(
        '--output',
        type=Path,
        default=Path('data/private/ibm_first_100000.csv')
    )
    args = parser.parse_args()

    if args.rows <= 0:
        parser.error('rows must be positive')

    args.output.parent.mkdir(exist_ok=True, parents=True)
    count = 0

    with args.source.open(
        'r', encoding='utf-8-sig', newline=''
    ) as source, args.output.open(
        'w', encoding='utf-8', newline=''
    ) as destination:
        reader = csv.reader(source)
        writer = csv.writer(destination)
        writer.writerow(next(reader))
        for row in reader:
            if count >= args.rows:
                break
            writer.writerow(row)
            count += 1

    print(f'Copied {count} data rows to {args.output}')


if __name__ == '__main__':
    main()