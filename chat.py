"""Terminal version of the support bot."""
# WHY this file exists: a simple way to talk to the bot in the terminal, without the web page.
# Run it with: python chat.py

# SupportChat is the bot. llm is the model connection (None if the API key is missing).
from agent import SupportChat, llm
# DB is the path of shop.db. query runs SQL.
from tools import DB, query


# Asks who is chatting.
def login() -> int:
    """Ask who is chatting. No default, so we never assume an identity."""
    # Collect all valid customer ids as text (for example {"1", "2", ...}), to check the typed answer.
    ids = {str(row[0]) for row in query("SELECT customer_id FROM customers")}
    # Keep asking until we get a valid id.
    while True:
        # Ask for the id. strip() removes extra spaces.
        text = input("Customer ID: ").strip()
        # If the id exists...
        if text in ids:
            # ...return it as a number.
            return int(text)
        # Otherwise explain and ask again.
        print("No such customer.")


# The main program.
def main():
    # No API key means the bot cannot work, so stop with a clear message.
    if llm is None:
        raise SystemExit("GROQ_API_KEY is missing. Add it to your .env file.")
    # No database means there is no shop data, so stop with a clear message.
    if not DB.exists():
        raise SystemExit("shop.db not found. Run: python seed_db.py")
    # Ask who is logging in.
    customer_id = login()
    # Show the commands the user can type.
    print("ShopEasy support. Type 'new' for a new chat, 'quit' to exit.")
    # Start a chat for this customer.
    chat = SupportChat(customer_id)
    # Show the first message of the bot.
    print("Bot:", chat.greet())
    # Keep chatting until the user quits.
    while True:
        # Read the customer's message. A blank line before "You:" keeps the screen tidy.
        question = input("\nYou: ").strip()
        # "quit" or "exit" ends the program.
        if question.lower() in {"quit", "exit"}:
            # Save this chat into long-term memory first.
            chat.end()
            # Leave the loop, so the program finishes.
            break
        # "new" starts a fresh chat for the same customer.
        if question.lower() == "new":
            # Save the old chat into long-term memory.
            chat.end()
            # Show a separator line.
            print("--- new chat ---")
            # Start a new chat object (new id, empty short-term memory).
            chat = SupportChat(customer_id)
            # The new greeting can use the notes we just saved.
            print("Bot:", chat.greet())
            # Go back to the top of the loop.
            continue
        # If the user pressed Enter on an empty line, ask again.
        if not question:
            continue
        # Send the message to the bot and get its reply and tool calls.
        reply, calls = chat.ask(question)
        # Show each tool the bot used.
        for call in calls:
            # Print it with a [tool] label.
            print("  [tool]", call)
        # Show the bot's reply.
        print("Bot:", reply)


# Run main() only when this file is started directly, not when it is imported.
if __name__ == "__main__":
    # Start the program.
    main()
