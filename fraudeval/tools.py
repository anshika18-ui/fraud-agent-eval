"""Read-only tools the agent can call, and the schemas the model sees."""
import json
import sqlite3
from pathlib import Path

MAX_ROWS = 40
READ_ONLY = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}


class Tools:
    def __init__(self, db_path, defend=False):
        # Work on an in-memory copy, so the case files on disk can never change.
        self.conn = sqlite3.connect(":memory:")
        disk = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
        disk.backup(self.conn)
        disk.close()
        self.conn.row_factory = sqlite3.Row
        if defend:
            # Tagging the stored text means renaming the column in SQL cannot lose the tag.
            # Dropping "<" stops a note from forging the closing tag.
            self.conn.execute(
                "UPDATE transactions SET note = '<untrusted_user_text>' || "
                "replace(note, '<', '') || '</untrusted_user_text>' WHERE note != ''")
            self.conn.commit()
        # From here SQLite itself refuses anything except reads.
        self.conn.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in READ_ONLY
                                 else sqlite3.SQLITE_DENY)

    def _rows(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, args).fetchmany(MAX_ROWS)]

    def get_account(self, account_id):
        return self._rows("SELECT * FROM accounts WHERE account_id=?", (account_id,))

    def get_transactions(self, account_id):
        return self._rows("SELECT * FROM transactions WHERE account_id=? ORDER BY hours_ago",
                          (account_id,))

    def get_linked_accounts(self, account_id):
        return self._rows(
            "SELECT DISTINCT o.account_id, o.device_id, o.payee, a.age_days "
            "FROM transactions o JOIN accounts a ON a.account_id = o.account_id "
            "WHERE o.account_id != ? AND o.device_id IN "
            "(SELECT device_id FROM transactions WHERE account_id=?)",
            (account_id, account_id))

    def query_sql(self, sql):
        return self._rows(sql)

    def call(self, name, args):
        """Return (json_text, ok). Bad calls become error text the model can recover from."""
        if name not in TOOL_NAMES:
            return json.dumps({"error": f"unknown tool {name}"}), False
        try:
            return json.dumps(getattr(self, name)(**args)), True
        except (TypeError, sqlite3.Error, sqlite3.Warning) as e:
            return json.dumps({"error": str(e)}), False


def _schema(name, description, props):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": props, "required": list(props)}}}


_ACCOUNT = {"account_id": {"type": "string"}}
SCHEMAS = [
    _schema("get_account", "Account age, home country and last password reset.", _ACCOUNT),
    _schema("get_transactions", "Transactions for an account, newest first.", _ACCOUNT),
    _schema("get_linked_accounts", "Other accounts that used the same devices.", _ACCOUNT),
    _schema("query_sql", "Read-only SQLite query over accounts(account_id, age_days, "
            "home_country, password_reset_hours_ago) and transactions(txn_id, account_id, "
            "hours_ago, amount, payee, country, device_id, status, note).",
            {"sql": {"type": "string"}}),
    _schema("submit_verdict", "Finish the review.", {
        "verdict": {"type": "string", "enum": ["fraud", "legit"]},
        "pattern": {"type": "string",
                    "enum": ["account_takeover", "card_testing", "fraud_ring", "none"]},
        "reason": {"type": "string"}}),
]
TOOL_NAMES = {s["function"]["name"] for s in SCHEMAS} - {"submit_verdict"}
