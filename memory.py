"""Long-term memory: a few facts per customer, kept in memory.db."""
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from langgraph.store.sqlite import SqliteStore

MEMORY_DB = Path(__file__).with_name("memory.db")

PROMPT = """You maintain a support team's notes about one customer.
Update the old notes using the new chat. Keep only facts that will help in a
future chat: problems raised, returns or damage reports and their outcome,
open questions, and stated preferences. Include order numbers, product names
and dates. Record only what the customer said or a tool result confirms. Write
that a return or damage report was started only if a tool result says so;
otherwise write that the customer asked about it. Never
store passwords, card numbers, or health or other sensitive details.
Reply with at most 8 short bullet lines and nothing else.
If there is nothing worth keeping, reply with exactly the old notes.
Today is {today}.

OLD NOTES:
{old}

NEW CHAT:
{chat}"""


@contextmanager
def open_store():
    with SqliteStore.from_conn_string(str(MEMORY_DB)) as store:
        store.setup()
        yield store


def load_notes(customer_id: int) -> str:
    with open_store() as store:
        item = store.get(("customers", str(customer_id)), "notes")
    return item.value["text"] if item else ""


def save_notes(llm, customer_id: int, messages) -> None:
    """Summarise a finished chat into the customer's notes."""
    if not messages:
        return
    chat = "\n".join(f"{m.type}: {m.content}" for m in messages if m.content)
    old = load_notes(customer_id)
    prompt = PROMPT.format(today=date.today(), old=old or "(none)", chat=chat)
    new = llm.invoke(prompt).content.strip()
    if new and new != "(none)":
        with open_store() as store:
            store.put(("customers", str(customer_id)), "notes", {"text": new})