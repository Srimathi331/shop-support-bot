"""Order tools. The shop rules are enforced here in code, not by the model."""
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from langchain_core.tools import tool

DB = Path(__file__).with_name("shop.db")
RETURN_DAYS = 7
DAMAGE_DAYS = 2  # 48 hours; we only store dates, not times


def query(sql, params=()):
    with closing(sqlite3.connect(DB)) as con, con:  # commits, then closes
        return con.execute(sql, params).fetchall()


def create_handover(customer_id: int, reason: str) -> int:
    """Open a ticket for a human agent, or add to today's ticket."""
    today = date.today().isoformat()
    rows = query(
        "SELECT ticket_id FROM handovers WHERE customer_id = ? AND created_on = ?",
        (customer_id, today),
    )
    if rows:
        query("UPDATE handovers SET reason = reason || '; ' || ? "
              "WHERE ticket_id = ?", (reason, rows[0][0]))
    else:
        query("INSERT INTO handovers (customer_id, reason, created_on) "
              "VALUES (?,?,?)", (customer_id, reason, today))
        rows = query("SELECT MAX(ticket_id) FROM handovers WHERE customer_id = ?",
                     (customer_id,))
    return rows[0][0]


def make_tools(customer_id: int):
    """Tools locked to one customer, so nobody can touch another's order."""

    def find_order(order_id):
        rows = query(
            "SELECT product, status, order_date, delivered_on FROM orders "
            "WHERE order_id = ? AND customer_id = ?",
            (order_id, customer_id),
        )
        return rows[0] if rows else None

    def days_since(day):
        return (date.today() - date.fromisoformat(day)).days

    @tool
    def list_my_orders() -> str:
        """List all orders of the logged-in customer."""
        rows = query(
            "SELECT order_id, product, status FROM orders WHERE customer_id = ?",
            (customer_id,),
        )
        return "\n".join(f"{i}: {p} ({s})" for i, p, s in rows) or "No orders."

    @tool
    def get_order_status(order_id: int) -> str:
        """Get the status and dates of one order."""
        order = find_order(order_id)
        if not order:
            return f"No order {order_id} on this account."
        product, status, ordered, delivered = order
        text = f"Order {order_id}: {product}, status {status}, ordered {ordered}"
        return text + (f", delivered {delivered}." if delivered else ".")

    @tool
    def start_return(order_id: int, reason: str) -> str:
        """Start a return. Only call when the customer asks to return an order
        and has given a reason."""
        order = find_order(order_id)
        if not order:
            return f"No order {order_id} on this account."
        _, status, _, delivered = order
        if status != "delivered":
            return f"Cannot return: order status is {status}, not delivered."
        if days_since(delivered) > RETURN_DAYS:
            return f"Cannot return: delivered more than {RETURN_DAYS} days ago."
        if query("SELECT 1 FROM returns WHERE order_id = ?", (order_id,)):
            return "A return already exists for this order."
        query(
            "INSERT INTO returns (order_id, reason, created_on) VALUES (?,?,?)",
            (order_id, reason, date.today().isoformat()),
        )
        return f"Return started for order {order_id}."

    @tool
    def report_damage(order_id: int, description: str) -> str:
        """Report that a delivered product arrived damaged."""
        order = find_order(order_id)
        if not order:
            return f"No order {order_id} on this account."
        _, status, _, delivered = order
        if status != "delivered":
            return f"Cannot report damage: order status is {status}."
        if days_since(delivered) > DAMAGE_DAYS:
            return "Cannot report: the 48 hour window has passed."
        if query("SELECT 1 FROM damage_reports WHERE order_id = ?", (order_id,)):
            return "Damage is already reported for this order."
        query(
            "INSERT INTO damage_reports (order_id, description, created_on) "
            "VALUES (?,?,?)",
            (order_id, description, date.today().isoformat()),
        )
        return f"Damage report filed for order {order_id}."

    @tool
    def handoff_to_human(reason: str) -> str:
        """Pass the customer to a human agent. Give a short summary of the
        problem, including any order number."""
        ticket = create_handover(customer_id, reason)
        return (f"Handover ticket {ticket} created for a human agent. No response "
                "time is known, so do not promise one.")

    return [list_my_orders, get_order_status, start_return, report_damage,
            handoff_to_human]