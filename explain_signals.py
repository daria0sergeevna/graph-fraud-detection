from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from project_io import load_events
from structure_experiment import StructureDetector, explain
from unified_experiment import RULES, extended_events

RULE_NAMES = {
    "cycle": "Цикл", "chain": "Цепочка", "group": "Плотная группа",
    "split": "Дробление", "collect": "Аккумулирование",
}


def find_cards(events: list[dict], window: float = 60) -> list[dict]:
    if window <= 0:
        raise ValueError("Ширина окна должна быть положительной")
    detector = StructureDetector(window)
    event_by_id = {e["id"]: e for e in events}
    seen = {rule: set() for rule in RULES}
    cards = []
    for event in events:
        for rule, matched_sets in detector.push(event).items():
            for ids in sorted(matched_sets - seen[rule]):
                card = explain(rule, ids, event_by_id, window, event["id"])
                card["transfers"] = [
                    {key: event_by_id[i][key] for key in ("id", "t", "src", "dst", "amount")}
                    for i in ids
                ]
                cards.append(card)
            seen[rule].update(matched_sets)
    return cards


def make_html(cards: list[dict], title: str) -> str:
    escape = html.escape
    blocks = []
    for i, card in enumerate(cards, 1):
        key = " ".join(
            [card["rule"], *map(str, card["ids"]), *map(str, card["accounts"])]
        )
        details = (
            f"ID: {', '.join(map(str, card['ids']))} · "
            f"Счета: {', '.join(map(str, card['accounts']))}"
        )
        query = (
            "MATCH p=()-[r:STREAM_HISTORY]->() "
            "WHERE r.run=$run_id AND r.id IN $ids RETURN p"
        )
        transfer_rows = "".join(
            f"<tr><td>{tr['id']}</td><td>{escape(str(tr['src']))}</td>"
            f"<td>{escape(str(tr['dst']))}</td><td>{tr['t']:g}</td>"
            f"<td>{tr['amount']:g}</td></tr>"
            for tr in card.get('transfers', [])
        )
        blocks.append(f'''<article class="card" data-search="{escape(key, quote=True)}">
  <div class="card-title">#{i} · {escape(RULE_NAMES.get(card['rule'], card['rule']))}</div>
  <p>{escape(details)}</p>
  <p>Длительность: {card['span_s']:g} с; сумма: {card['amount_sum']:g};
     ID последнего события: {card['trigger']}</p>
  <p>{escape(card['explanation'])}</p>
  <table><thead><tr><th>ID</th><th>Отправитель</th><th>Получатель</th><th>Время, с</th><th>Сумма</th></tr></thead>
  <tbody>{transfer_rows}</tbody></table>
  <details><summary>Cypher для просмотра в Neo4j (потоковая база)</summary>
  <pre>{escape(query)}\nrun_id = ...\nids = {escape(str(card['ids']))}</pre></details>
</article>''')
    return f'''<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
:root{{font-family:system-ui,"Segoe UI",sans-serif;color:#142c45;background:#f2f5f8}}
main{{max-width:980px;margin:2.5rem auto;padding:0 1.2rem}}
h1{{font-size:1.75rem}}
.notice{{color:#405a73}}
input{{font:inherit;width:100%;padding:.85rem;border:1px solid #b5c5d5;border-radius:8px;box-sizing:border-box}}
.card{{background:#fff;margin:1rem 0;padding:1.1rem 1.3rem;border-radius:10px;border:1px solid #dfe6ef}}
.card-title{{font-weight:750;color:#134874}}
table{{width:100%;border-collapse:collapse;font-size:.95rem}}
th,td{{padding:.42rem;border-bottom:1px solid #e8eef5;text-align:left}}
pre{{padding:1rem;background:#edf2f7;white-space:pre-wrap;overflow-wrap:anywhere}}
</style></head><body><main>
<h1>{escape(title)}</h1>
<p class="notice">Всего сигналов: <b>{len(cards)}</b>. Срабатывания правил не доказывают мошенничество.</p>
<label for="search">Поиск по номеру счёта, ID перевода или названию правила</label>
<input id="search" type="search" placeholder="Например: cycle, 1270, 172" oninput="filterCards()">
<p id="visible"></p>
{''.join(blocks) if blocks else '<p>Совпадений по заданным правилам нет.</p>'}
</main><script>
function filterCards() {{
 const query=document.getElementById('search').value.toLowerCase().trim();let count=0;
 for(const c of document.querySelectorAll('.card')) {{const show=c.dataset.search.toLowerCase().includes(query);
 c.hidden=!show;count+=show?1:0;}}
 document.getElementById('visible').textContent='Показано карточек: '+count;
}}
filterCards();
</script></body></html>'''


def main():
    parser = argparse.ArgumentParser(
        description="Формирование объяснимых сигналов графового детектора"
    )
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--window", type=float, default=60)
    parser.add_argument("--output", type=Path, default=Path("output/signals.html"))
    args = parser.parse_args()
    events = load_events(args.csv) if args.csv else extended_events(args.seed)
    cards = find_cards(events, args.window)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        make_html(cards, f"Объяснение сигналов (окно {args.window:g} с)"),
        encoding="utf-8"
    )
    json_path = args.output.with_suffix(".json")
    json_path.write_text(
        json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Сигналы: {len(cards)}; HTML: {args.output}; JSON: {json_path}")


if __name__ == "__main__":
    main()
