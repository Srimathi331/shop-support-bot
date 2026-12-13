"""Terminal version of the support bot."""
from agent import SupportChat, llm
from tools import DB, query


def login() -> int:
    """Ask who is chatting. No default, so we never assume an identity."""
    ids = {str(row[0]) for row in query("SELECT customer_id FROM customers")}
    while True:
        text = input("Customer ID: ").strip()
        if text in ids:
            return int(text)
        print("No such customer.")


def main():
    if llm is None:
        raise SystemExit("GROQ_API_KEY is missing. Add it to your .env file.")
    if not DB.exists():
        raise SystemExit("shop.db not found. Run: python seed_db.py")
    customer_id = login()
    print("ShopEasy support. Type 'new' for a new chat, 'quit' to exit.")
    chat = SupportChat(customer_id)
    print("Bot:", chat.greet())
    while True:
        question = input("\nYou: ").strip()
        if question.lower() in {"quit", "exit"}:
            chat.end()
            break
        if question.lower() == "new":
            chat.end()
            print("--- new chat ---")
            chat = SupportChat(customer_id)
            print("Bot:", chat.greet())
            continue
        if not question:
            continue
        reply, calls = chat.ask(question)
        for call in calls:
            print("  [tool]", call)
        print("Bot:", reply)


if __name__ == "__main__":
    main()