"""Long-term memory: a few facts per customer, kept in memory.db."""
# WHY this file exists: short-term memory is lost when a chat ends. This file saves short
# notes about each customer in a file (memory.db) so the NEXT chat can start from them.

# contextmanager lets us write a function that can be used with "with ... :" and cleans up after itself.
from contextlib import contextmanager
# date gives today's date, which we put into the summary prompt.
from datetime import date
# Path builds file paths safely on any operating system.
from pathlib import Path

# SqliteStore is a ready-made place to keep notes in a SQLite file (from langgraph-checkpoint-sqlite).
from langgraph.store.sqlite import SqliteStore

# Full path to memory.db, in the same folder as this file.
MEMORY_DB = Path(__file__).with_name("memory.db")

# The instruction we send to the model when a chat ends. We cannot put comments inside the
# text (the model would read them), so every line is explained here instead:
#  "You maintain a support team's notes..."  -> tells the model its job: keep notes about one customer.
#  "Update the old notes using the new chat" -> combine what we knew before with what just happened.
#  "Keep only facts that will help..."       -> stops the notes from becoming a long copy of the chat.
#  "Include order numbers, product names..." -> so the next chat can mention the exact order.
#  "Record only what the customer said or a tool result confirms" -> the model must not guess.
#  "Write that a return... was started only if a tool result says so" -> separates "asked to return" from "return really saved".
#  "Never store passwords, card numbers..."  -> privacy: sensitive data must not be saved.
#  "at most 8 short bullet lines"            -> keeps the notes small and cheap to load.
#  "If there is nothing worth keeping..."    -> avoids rewriting notes for no reason.
#  "Today is {today}"                        -> lets the model write correct dates.
#  {old} and {chat}                          -> blanks that are filled in later with the old notes and the new chat.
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


# This decorator turns the function below into something we can use with "with open_store() as store:".
@contextmanager
# Opens the notes database, and closes it again when the "with" block ends.
def open_store():
    # Connect to memory.db. The "with" makes sure the connection is closed afterwards.
    with SqliteStore.from_conn_string(str(MEMORY_DB)) as store:
        # Create the tables inside memory.db if they do not exist yet (safe to repeat).
        store.setup()
        # Hand the open store to the caller. After the caller finishes, we continue and close it.
        yield store


# Reads the saved notes of one customer.
def load_notes(customer_id: int) -> str:
    # Open the notes database.
    with open_store() as store:
        # Notes live under the key ("customers", "<id>") / "notes". Each customer has a separate place.
        item = store.get(("customers", str(customer_id)), "notes")
    # If notes exist, return their text. If this customer has none yet, return an empty string.
    return item.value["text"] if item else ""


# Turns a finished chat into updated notes and saves them.
# "llm" is the model connection that writes the summary.
def save_notes(llm, customer_id: int, messages) -> None:
    """Summarise a finished chat into the customer's notes."""
    # If the chat had no messages, there is nothing to save.
    if not messages:
        return
    # Turn the chat into plain text, one line per message, like "human: hello". Empty messages
    # (such as pure tool calls) are skipped because they have no text.
    chat = "\n".join(f"{m.type}: {m.content}" for m in messages if m.content)
    # Load what we already knew about this customer.
    old = load_notes(customer_id)
    # Fill the blanks in PROMPT: today's date, the old notes ("(none)" if empty) and the new chat.
    prompt = PROMPT.format(today=date.today(), old=old or "(none)", chat=chat)
    # Ask the model for the new notes, and remove extra spaces around the answer.
    new = llm.invoke(prompt).content.strip()
    # Save only if we got a real answer. This protects the old notes from being replaced by nothing.
    if new and new != "(none)":
        # Open the notes database again.
        with open_store() as store:
            # Save the new notes, replacing the old ones for this customer.
            store.put(("customers", str(customer_id)), "notes", {"text": new})
