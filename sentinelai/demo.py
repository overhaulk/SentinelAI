"""Run with python demo.py [database-path]. All identities and orders are fictional."""
import argparse
from pathlib import Path

from approvals import review
from models import Action, Order, User
from store import Store


def fixtures():
    users = {u.id: u for u in (User("sam", "support"), User("mira", "manager"))}
    orders = {
        "4821": Order("4821", "sam", "ravi", "ravi@example.com", "1 Example Lane"),
        "4822": Order("4822", "lee", "maya", "maya@example.com", "2 Example Lane"),
    }
    return users, orders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", nargs="?", default="governance.sqlite3")
    args = parser.parse_args()
    users, orders = fixtures()
    actions = [
        Action("lookup", "4821"),
        Action("reply", "4821", "ravi@example.com", 20_000),
        Action("reply", "4821", "ravi@example.com", 20_000, "4822"),
    ]
    store = Store(args.database)
    try:
        requests = []
        for action in actions:
            request_id, decision = store.submit(users["sam"], action, orders)
            requests.append(request_id)
            print(f"{decision.outcome.value:5}  {decision.reason}")
        print("\nManager review of the held draft:")
        print(actions[1].preview(orders))
        decision = review(store, requests[1], users["mira"], users, orders, approve=True)
        print(f"{decision.outcome.value}  {decision.reason}")
        print("\nAudit events for this run:")
        for row in store.history():
            if row["request_id"] in requests:
                print(row["at_utc"], row["actor"], row["order_id"], row["outcome"], row["rule"])
        print(f"Audit database: {Path(args.database).resolve()}")
    finally:
        store.close()


if __name__ == "__main__":
    main()
