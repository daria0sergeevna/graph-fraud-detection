
from __future__ import annotations

from check_neo4j import connect


def fetch_transfers(ids: list[int], window: float = 60, run_id: str | None = None):
    if not ids:
        raise ValueError("Укажите хотя бы один ID перевода")
    if window <= 0:
        raise ValueError("Ширина окна должна быть положительной")
    if len(ids) > 100:
        raise ValueError("Допускается не более 100 ID за один запрос")

    label = "StreamAccount" if run_id else "Account"
    edge = "STREAM_HISTORY" if run_id else "TRANSFER"
    base = f"MATCH (a:{label})-[r:{edge}]->(b:{label})"
    run_cond = "r.run = $run AND " if run_id else ""
    fields = (
        "RETURN toString(coalesce(a.id, a.account_id, a.key, elementId(a))) AS src, "
        "toString(coalesce(b.id, b.account_id, b.key, elementId(b))) AS dst, "
        "r.id AS id, r.t AS t, r.amount AS amount"
    )
    params = {
        "ids": ids, "run": run_id, "window": float(window), "id": ids[0]
    }

    if len(ids) > 1:
        query = f"{base} WHERE {run_cond}r.id IN $ids {fields} ORDER BY t, id LIMIT 100"
    else:
        query = f"""{base}
WHERE {run_cond}r.id = $id
WITH a AS source, b AS target, r AS selected
MATCH (a:{label})-[r:{edge}]->(b:{label})
WHERE {run_cond}(a=source OR b=source OR a=target OR b=target)
  AND r.t >= selected.t-$window AND r.t <= selected.t
{fields}
ORDER BY CASE WHEN id=$id THEN 0 ELSE 1 END, t DESC LIMIT 11"""

    driver, database = connect()
    with driver:
        records, _, _ = driver.execute_query(
            query, parameters_=params, database_=database
        )
        rows = [dict(record) for record in records]

    return [
        dict(
            id=int(r["id"]),
            t=float(r["t"] or 0),
            src=r["src"],
            dst=r["dst"],
            amount=float(r["amount"] or 0)
        )
        for r in rows
    ]
