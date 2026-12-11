import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def connect():
    from neo4j import GraphDatabase
    config = json.loads(
        (ROOT / ".neo4j.local.json").read_text(encoding="utf-8")
    )
    driver = GraphDatabase.driver(
        config["uri"], auth=(config["user"], config["password"])
    )
    return driver, config["database"]


def main():
    driver, database = connect()
    with driver:
        driver.verify_connectivity()
        rows, _, _ = driver.execute_query(
            "RETURN 1 AS result", database_=database
        )
        print("Соединение с Neo4j установлено. Ответ:", rows[0]["result"])
        rows, _, _ = driver.execute_query(
            "MATCH (a:Account) RETURN count(a) AS n",
            database_=database
        )
        print("Счетов:", rows[0]["n"])
        rows, _, _ = driver.execute_query(
            "MATCH ()-[t:TRANSFER]->() RETURN count(t) AS n",
            database_=database
        )
        print("Переводов:", rows[0]["n"])


if __name__ == "__main__":
    main()