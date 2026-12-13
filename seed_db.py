"""Step 1: create shop.db with 20 fake customers and 50 fake orders."""
import random
import sqlite3
from datetime import date, timedelta

random.seed(42)  # same data every run
TODAY = date.today()

NAMES = [
    "Priya", "Arun", "Divya", "Karthik", "Sneha", "Vignesh", "Meena", "Rahul",
    "Anjali", "Suresh", "Lakshmi", "Harish", "Nisha", "Deepak", "Kavya",
    "Manoj", "Swathi", "Ajay", "Pooja", "Naveen",
]
CITIES = ["Coimbatore", "Chennai", "Madurai", "Bengaluru", "Salem"]
PRODUCTS = [
    ("Wireless Headphones", 2499), ("Smart Watch", 3999), ("Bluetooth Speaker", 1799),
    ("Laptop Stand", 999), ("Mechanical Keyboard", 3299), ("Wireless Mouse", 699),
    ("Power Bank", 1299), ("USB-C Hub", 1599), ("Webcam", 2199), ("Desk Lamp", 849),
]
STATUSES = ["processing", "shipped", "out_for_delivery", "delivered", "cancelled"]
WEIGHTS = [15, 15, 10, 55, 5]

SCHEMA = """
DROP TABLE IF EXISTS handovers;
DROP TABLE IF EXISTS returns;
DROP TABLE IF EXISTS damage_reports;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name  TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    city  TEXT NOT NULL
);
CREATE TABLE orders (
    order_id     INTEGER PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(customer_id),
    product      TEXT NOT NULL,
    price        INTEGER NOT NULL,
    status       TEXT NOT NULL,
    order_date   TEXT NOT NULL,
    delivered_on TEXT
);
CREATE TABLE returns (
    return_id  INTEGER PRIMARY KEY,
    order_id   INTEGER NOT NULL UNIQUE REFERENCES orders(order_id),
    reason     TEXT NOT NULL,
    created_on TEXT NOT NULL
);
CREATE TABLE handovers (
    ticket_id   INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    reason      TEXT NOT NULL,
    created_on  TEXT NOT NULL
);
CREATE TABLE damage_reports (
    report_id   INTEGER PRIMARY KEY,
    order_id    INTEGER NOT NULL REFERENCES orders(order_id),
    description TEXT NOT NULL,
    created_on  TEXT NOT NULL
);
"""


def make_order(order_id, customer_id):
    product, price = random.choice(PRODUCTS)
    status = random.choices(STATUSES, WEIGHTS)[0]
    delivered_on = None
    if status == "delivered":
        delivered = TODAY - timedelta(days=random.randint(0, 25))
        delivered_on = delivered.isoformat()
        ordered = delivered - timedelta(days=random.randint(2, 6))
    else:
        ordered = TODAY - timedelta(days=random.randint(0, 5))
    return (order_id, customer_id, product, price, status,
            ordered.isoformat(), delivered_on)


def main():
    con = sqlite3.connect("shop.db")
    con.executescript(SCHEMA)

    customers = [
        (i, name, f"{name.lower()}@example.com", random.choice(CITIES))
        for i, name in enumerate(NAMES, start=1)
    ]
    con.executemany("INSERT INTO customers VALUES (?,?,?,?)", customers)

    # every customer gets 1 order, the other 30 are spread randomly
    owners = list(range(1, 21)) + [random.randint(1, 20) for _ in range(30)]
    orders = [make_order(1000 + i, c) for i, c in enumerate(owners, start=1)]

    # fixed demo orders for your video: Priya has delivered headphones
    delivered = (TODAY - timedelta(days=3)).isoformat()
    orders[0] = (1001, 1, "Wireless Headphones", 2499, "delivered",
                 (TODAY - timedelta(days=7)).isoformat(), delivered)
    orders[1] = (1002, 2, "Smart Watch", 3999, "shipped",
                 (TODAY - timedelta(days=2)).isoformat(), None)

    # delivered yesterday, so a damage report is still allowed
    orders[20] = (1021, 1, "Webcam", 2199, "delivered",
                  (TODAY - timedelta(days=5)).isoformat(),
                  (TODAY - timedelta(days=1)).isoformat())

    con.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?)", orders)
    con.commit()

    for table in ("customers", "orders"):
        count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table}: {count}")
    print("\nPriya's orders:")
    for row in con.execute(
        "SELECT order_id, product, status, delivered_on FROM orders WHERE customer_id = 1"
    ):
        print(" ", row)
    con.close()


if __name__ == "__main__":
    main()