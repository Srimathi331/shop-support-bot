"""Order tools. The shop rules are enforced here in code, not by the model."""
# The text above is a "docstring". It tells a reader what this file is for.
# WHY this file exists: the AI model can only ASK for an action. These functions
# really do the action, and they check the shop rules, so the model cannot break them.

# sqlite3 is Python's built-in tool for talking to a SQLite database file (shop.db).
import sqlite3
# closing() makes sure the database connection is closed when we finish, even after an error.
from contextlib import closing
# date gives us today's date and lets us count days (needed for the 7-day and 48-hour rules).
from datetime import date
# Path builds file paths in a safe way that works on Windows, Mac and Linux.
from pathlib import Path

# "tool" is a decorator. Putting @tool above a function turns it into a tool the model can ask for.
from langchain_core.tools import tool

# Full path to shop.db, placed in the same folder as this file, so it works from any folder.
DB = Path(__file__).with_name("shop.db")
# Returns are allowed for 7 days after delivery. A named number is easy to change in one place.
RETURN_DAYS = 7
# Damage must be reported within 48 hours, which is 2 days. We store dates only, not times.
DAMAGE_DAYS = 2  # 48 hours; we only store dates, not times


# One helper that runs any SQL command, so we do not repeat the connect/close code everywhere.
def query(sql, params=()):
    # Open the database. "closing" closes it at the end. The second "con" saves (commits) our changes.
    with closing(sqlite3.connect(DB)) as con, con:  # commits, then closes
        # Run the SQL. The ? marks are filled from params, which blocks SQL injection attacks.
        # fetchall() returns every result row as a list.
        return con.execute(sql, params).fetchall()


# Creates a ticket for a human agent. It is a normal function (not a tool) so agent.py can also call it.
def create_handover(customer_id: int, reason: str) -> int:
    """Open a ticket for a human agent, or add to today's ticket."""
    # Today's date as text like "2026-12-15", the same format we store in the database.
    today = date.today().isoformat()
    # Look for a ticket this customer already has today, so one customer gets one ticket per day.
    rows = query(
        # Find the ticket id for this customer and this day.
        "SELECT ticket_id FROM handovers WHERE customer_id = ? AND created_on = ?",
        # The values for the two ? marks above, in the same order.
        (customer_id, today),
    )
    # If a ticket already exists today...
    if rows:
        # ...add the new reason to it instead of opening a second ticket.
        query("UPDATE handovers SET reason = reason || '; ' || ? "
              # Only change that one ticket. "||" joins pieces of text together.
              "WHERE ticket_id = ?", (reason, rows[0][0]))
    # Otherwise this is the first problem today...
    else:
        # ...so create a new ticket row.
        query("INSERT INTO handovers (customer_id, reason, created_on) "
              # The ? marks are filled with the customer, the reason and the date.
              "VALUES (?,?,?)", (customer_id, reason, today))
        # Read back the id of the ticket we just made (the biggest id for this customer is the newest).
        rows = query("SELECT MAX(ticket_id) FROM handovers WHERE customer_id = ?",
                     # The value for the ? mark.
                     (customer_id,))
    # Return the ticket number. rows[0][0] means first row, first column.
    return rows[0][0]


# Builds the tools for ONE customer. The tools below remember this customer_id.
def make_tools(customer_id: int):
    """Tools locked to one customer, so nobody can touch another's order."""

    # Helper: find one order, but only if it belongs to the logged-in customer.
    def find_order(order_id):
        # Search the orders table.
        rows = query(
            # Get these columns for the order.
            "SELECT product, status, order_date, delivered_on FROM orders "
            # The AND customer_id part is the security rule: other people's orders are never found.
            "WHERE order_id = ? AND customer_id = ?",
            # The values for the two ? marks. The model can choose order_id, but never customer_id.
            (order_id, customer_id),
        )
        # Give back the first matching row, or None if there is no match.
        return rows[0] if rows else None

    # Helper: how many days ago a date was. Used for the return and damage windows.
    def days_since(day):
        # Today minus that date, turned into a number of days.
        return (date.today() - date.fromisoformat(day)).days

    # This decorator makes the function below a tool the model can ask for.
    @tool
    # The model reads the function name and the docstring to learn what the tool does.
    def list_my_orders() -> str:
        """List all orders of the logged-in customer."""
        # Get every order of this customer.
        rows = query(
            # Only the columns we need.
            "SELECT order_id, product, status FROM orders WHERE customer_id = ?",
            # The value for the ? mark.
            (customer_id,),
        )
        # Turn each row into a line like "1001: Wireless Headphones (delivered)". If no rows, say "No orders.".
        return "\n".join(f"{i}: {p} ({s})" for i, p, s in rows) or "No orders."

    # Another tool for the model.
    @tool
    # The type hint "order_id: int" tells the model this tool needs a whole number.
    def get_order_status(order_id: int) -> str:
        """Get the status and dates of one order."""
        # Look up the order (only if it belongs to this customer).
        order = find_order(order_id)
        # If it was not found, say so. This also covers orders of other customers.
        if not order:
            # We return text, and the model turns it into a friendly sentence.
            return f"No order {order_id} on this account."
        # Split the row into named parts so the next lines are easy to read.
        product, status, ordered, delivered = order
        # Build the first part of the answer.
        text = f"Order {order_id}: {product}, status {status}, ordered {ordered}"
        # Add the delivery date only if the order has been delivered, then end the sentence.
        return text + (f", delivered {delivered}." if delivered else ".")

    # Tool for starting a return.
    @tool
    # It needs the order number and the customer's reason.
    def start_return(order_id: int, reason: str) -> str:
        """Start a return. Only call when the customer asks to return an order
        and has given a reason."""
        # Find the order (only if it is this customer's).
        order = find_order(order_id)
        # No such order on this account.
        if not order:
            # Tell the model, which tells the customer.
            return f"No order {order_id} on this account."
        # We only need status and delivered date here. "_" means "ignore this value".
        _, status, _, delivered = order
        # Rule 1: only delivered orders can be returned.
        if status != "delivered":
            # Refuse and say why.
            return f"Cannot return: order status is {status}, not delivered."
        # Rule 2: the return must be within 7 days of delivery.
        if days_since(delivered) > RETURN_DAYS:
            # Refuse and say why.
            return f"Cannot return: delivered more than {RETURN_DAYS} days ago."
        # Rule 3: do not allow a second return for the same order.
        if query("SELECT 1 FROM returns WHERE order_id = ?", (order_id,)):
            # Refuse and say why.
            return "A return already exists for this order."
        # All rules passed, so save the return in the database.
        query(
            # Insert one new row into the returns table.
            "INSERT INTO returns (order_id, reason, created_on) VALUES (?,?,?)",
            # The order, the reason and today's date.
            (order_id, reason, date.today().isoformat()),
        )
        # Confirm. Only this exact text proves a return was really saved.
        return f"Return started for order {order_id}."

    # Tool for reporting a damaged product.
    @tool
    # It needs the order number and a short description of the damage.
    def report_damage(order_id: int, description: str) -> str:
        """Report that a delivered product arrived damaged."""
        # Find the order (only if it is this customer's).
        order = find_order(order_id)
        # No such order on this account.
        if not order:
            # Tell the model, which tells the customer.
            return f"No order {order_id} on this account."
        # Keep status and delivered date, ignore the others.
        _, status, _, delivered = order
        # Rule 1: only delivered orders can be reported as damaged.
        if status != "delivered":
            # Refuse and say why.
            return f"Cannot report damage: order status is {status}."
        # Rule 2: damage must be reported within 48 hours.
        if days_since(delivered) > DAMAGE_DAYS:
            # Refuse and say why.
            return "Cannot report: the 48 hour window has passed."
        # Rule 3: do not allow a second report for the same order.
        if query("SELECT 1 FROM damage_reports WHERE order_id = ?", (order_id,)):
            # Refuse and say why.
            return "Damage is already reported for this order."
        # All rules passed, so save the damage report.
        query(
            # Insert one new row into the damage_reports table.
            "INSERT INTO damage_reports (order_id, description, created_on) "
            # The three values: order, description, date.
            "VALUES (?,?,?)",
            # The actual values for the ? marks.
            (order_id, description, date.today().isoformat()),
        )
        # Confirm that the report was really saved.
        return f"Damage report filed for order {order_id}."

    # Tool for passing the customer to a human.
    @tool
    # The model gives a short reason, such as "angry about order 1028".
    def handoff_to_human(reason: str) -> str:
        """Pass the customer to a human agent. Give a short summary of the
        problem, including any order number."""
        # Create (or update) today's ticket and get its number.
        ticket = create_handover(customer_id, reason)
        # The second sentence stops the model from promising a response time we do not know.
        return (f"Handover ticket {ticket} created for a human agent. No response "
                "time is known, so do not promise one.")

    # Give all five tools back to agent.py, which hands them to the model.
    return [list_my_orders, get_order_status, start_return, report_damage,
            handoff_to_human]
