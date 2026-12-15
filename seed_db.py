"""Step 1: create shop.db with 20 fake customers and 50 fake orders."""
# WHY this file exists: the bot needs shop data to work with. We make fake data so
# nobody's real information is used. Run it to create or reset shop.db.

# random lets us pick random products, cities and statuses.
import random
# sqlite3 is Python's built-in tool for SQLite databases.
import sqlite3
# date = a calendar date, timedelta = a number of days we can add or subtract.
from datetime import date, timedelta

# A fixed seed makes "random" give the same results every run, so your demo data does not change.
random.seed(42)  # same data every run
# Today's date. Order dates are set relative to today so the 7-day and 48-hour rules can be shown.
TODAY = date.today()

# 20 names, one per customer.
NAMES = [
    "Priya", "Arun", "Divya", "Karthik", "Sneha", "Vignesh", "Meena", "Rahul",
    "Anjali", "Suresh", "Lakshmi", "Harish", "Nisha", "Deepak", "Kavya",
    "Manoj", "Swathi", "Ajay", "Pooja", "Naveen",
]
# Cities that customers are randomly assigned to.
CITIES = ["Coimbatore", "Chennai", "Madurai", "Bengaluru", "Salem"]
# The shop's products with a price in rupees.
PRODUCTS = [
    ("Wireless Headphones", 2499), ("Smart Watch", 3999), ("Bluetooth Speaker", 1799),
    ("Laptop Stand", 999), ("Mechanical Keyboard", 3299), ("Wireless Mouse", 699),
    ("Power Bank", 1299), ("USB-C Hub", 1599), ("Webcam", 2199), ("Desk Lamp", 849),
]
# The stages an order can be in.
STATUSES = ["processing", "shipped", "out_for_delivery", "delivered", "cancelled"]
# How likely each status is, in the same order as STATUSES. Most orders (55 of 100) are delivered.
WEIGHTS = [15, 15, 10, 55, 5]

# The database layout. SQL cannot hold comments inside this string in a useful way, so it is explained here:
#  DROP TABLE IF EXISTS ...  -> delete old tables first, so running the script again gives a clean start.
#                               "handovers" and "returns" are dropped before "orders" because they depend on it.
#  customers      -> one row per person: id, name, email (must be unique), city.
#  orders         -> one row per order: who bought it, product, price, status, order date, delivery date (empty if not delivered).
#  returns        -> one row per return; "UNIQUE" on order_id means an order can be returned only once.
#  handovers      -> tickets for a human agent: which customer, why, and the date.
#  damage_reports -> one row per damage report: which order, what is damaged, and the date.
#  PRIMARY KEY    -> the unique id of each row.
#  REFERENCES     -> links a row to another table (for example an order must belong to a real customer).
#  NOT NULL       -> this column must always have a value.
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


# Makes one random order for a given order id and customer. Returns it as a tuple (one database row).
def make_order(order_id, customer_id):
    # Pick a random product and take its name and price.
    product, price = random.choice(PRODUCTS)
    # Pick a random status. WEIGHTS makes "delivered" the most common. [0] takes the single choice.
    status = random.choices(STATUSES, WEIGHTS)[0]
    # By default there is no delivery date (the order is not delivered yet).
    delivered_on = None
    # Delivered orders need a delivery date and an earlier order date.
    if status == "delivered":
        # Delivered between 0 and 25 days ago, so some are inside the return window and some are not.
        delivered = TODAY - timedelta(days=random.randint(0, 25))
        # Save the date as text like "2026-12-10".
        delivered_on = delivered.isoformat()
        # The order was placed 2 to 6 days before delivery.
        ordered = delivered - timedelta(days=random.randint(2, 6))
    # Orders that are not delivered yet...
    else:
        # ...were placed in the last 0 to 5 days.
        ordered = TODAY - timedelta(days=random.randint(0, 5))
    # Return the order as one row, in the same column order as the orders table.
    return (order_id, customer_id, product, price, status,
            ordered.isoformat(), delivered_on)


# The main function: builds the whole database.
def main():
    # Open (or create) the file shop.db in the current folder.
    con = sqlite3.connect("shop.db")
    # Run all the DROP and CREATE commands above in one go.
    con.executescript(SCHEMA)

    # Make a list with one row per customer.
    customers = [
        # Customer id, name, an email built from the name, and a random city.
        (i, name, f"{name.lower()}@example.com", random.choice(CITIES))
        # enumerate gives each name a number. start=1 means ids begin at 1, so Priya is 1.
        for i, name in enumerate(NAMES, start=1)
    ]
    # Insert all 20 customers at once. The 4 question marks match the 4 columns.
    con.executemany("INSERT INTO customers VALUES (?,?,?,?)", customers)

    # every customer gets 1 order, the other 30 are spread randomly
    # The owner of each of the 50 orders: customers 1 to 20 once each, then 30 random customers.
    owners = list(range(1, 21)) + [random.randint(1, 20) for _ in range(30)]
    # Make the 50 orders. Order ids start at 1001. Each one is paired with its owner.
    orders = [make_order(1000 + i, c) for i, c in enumerate(owners, start=1)]

    # fixed demo orders for your video: Priya has delivered headphones
    # Delivered 3 days ago: inside the 7-day return window but outside the 48-hour damage window.
    delivered = (TODAY - timedelta(days=3)).isoformat()
    # Replace the first order with a fixed one: order 1001, Priya's delivered headphones.
    orders[0] = (1001, 1, "Wireless Headphones", 2499, "delivered",
                 # Ordered 7 days ago, then delivered 3 days ago.
                 (TODAY - timedelta(days=7)).isoformat(), delivered)
    # Replace the second order with a fixed one: order 1002, Arun's Smart Watch, still shipped.
    orders[1] = (1002, 2, "Smart Watch", 3999, "shipped",
                 # Ordered 2 days ago. No delivery date (None).
                 (TODAY - timedelta(days=2)).isoformat(), None)

    # delivered yesterday, so a damage report is still allowed
    # Order 1021 for Priya: delivered yesterday, so the 48-hour damage window is still open.
    orders[20] = (1021, 1, "Webcam", 2199, "delivered",
                  # Ordered 5 days ago.
                  (TODAY - timedelta(days=5)).isoformat(),
                  # Delivered 1 day ago.
                  (TODAY - timedelta(days=1)).isoformat())

    # Insert all 50 orders at once. The 7 question marks match the 7 columns.
    con.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?)", orders)
    # Save everything to the file.
    con.commit()

    # Print how many rows each table has, as a quick check.
    for table in ("customers", "orders"):
        # Count the rows in this table and take the single number.
        count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        # Show the result, for example "orders: 50".
        print(f"{table}: {count}")
    # Show Priya's orders so you can see the demo data.
    print("\nPriya's orders:")
    # Loop over Priya's orders (customer 1).
    for row in con.execute(
        "SELECT order_id, product, status, delivered_on FROM orders WHERE customer_id = 1"
    ):
        # Print each order row.
        print(" ", row)
    # Close the database connection.
    con.close()


# This runs main() only when you start this file directly (python seed_db.py),
# and not when another file imports it.
if __name__ == "__main__":
    # Start the script.
    main()
