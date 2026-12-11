
from __future__ import annotations

import csv
import math
from pathlib import Path

REQUIRED = ("id", "t", "src", "dst", "amount")


def load_events(path: str | Path) -> list[dict]:
    path = Path(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or any(key not in reader.fieldnames for key in REQUIRED):
            raise ValueError(f"CSV должен содержать столбцы: {', '.join(REQUIRED)}")
        events = []
        seen = set()
        for line_num, row in enumerate(reader, 2):
            try:
                event = dict(
                    id=int(row["id"]),
                    t=float(row["t"]),
                    src=int(row["src"]),
                    dst=int(row["dst"]),
                    amount=float(row["amount"]),
                    label=int(row.get("label") or 0),
                    scenario=(row.get("scenario") or "unlabeled"),
                )
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"Некорректное значение в CSV, строка {line_num}: {exc}") from exc
            if event["id"] in seen:
                raise ValueError(f"Повторяющийся id={event['id']} на строке {line_num}")
            if event["src"] == event["dst"]:
                raise ValueError(f"Перевод на тот же счёт (строка {line_num})")
            if (not math.isfinite(event["t"]) or not math.isfinite(event["amount"])
                    or event["amount"] <= 0 or event["label"] not in (0, 1)):
                raise ValueError(f"Некорректные t, amount или label, строка {line_num}")
            seen.add(event["id"])
            events.append(event)
    # Equal timestamps keep their original CSV order (stable sort).
    events.sort(key=lambda event: event["t"])
    return events


def write_events(path: str | Path, events: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[*REQUIRED, "label", "scenario"])
        writer.writeheader()
        writer.writerows({key: e.get(key, "") for key in writer.fieldnames} for e in events)
