"""Web version of the support bot. Run: streamlit run app.py"""
# WHY this file exists: it draws the web page (dropdown, chat box, sidebar).
# Streamlit re-runs this whole file from top to bottom every time the user clicks or types.
# That is why anything we must keep between runs is stored in st.session_state.

# streamlit builds the web page. "st" is the usual short name.
import streamlit as st

# SupportChat is the bot. llm is the model connection (None if the API key is missing).
from agent import SupportChat, llm
# load_notes reads the saved notes, to show them in the sidebar.
from memory import load_notes
# DB is the path of shop.db. query runs SQL.
from tools import DB, query

# Set the browser tab title and icon. This must be the first Streamlit command.
st.set_page_config(page_title="ShopEasy Support", page_icon="🛍️")

# If there is no API key, show a red error on the page...
if llm is None:
    # ...with the fix.
    st.error("GROQ_API_KEY is missing. Add it to your .env file.")
    # Stop drawing the page here, because the bot cannot work.
    st.stop()
# If there is no database file...
if not DB.exists():
    # ...show an error with the fix.
    st.error("shop.db not found. Run: python seed_db.py")
    # Stop drawing the page here.
    st.stop()

# Make a dictionary {customer_id: name} for the dropdown, like {1: "Priya", 2: "Arun"}.
customers = dict(query("SELECT customer_id, name FROM customers"))
# Draw the dropdown in the sidebar. The selected value is the customer id.
customer_id = st.sidebar.selectbox(
    # The label above the dropdown, and the list of ids to choose from.
    "Log in as (demo)", list(customers),
    # How each id is shown to the user, for example "Priya (ID 1)".
    format_func=lambda i: f"{customers[i]} (ID {i})")
# A small grey note, so nobody thinks this is a real login.
st.sidebar.caption("Login is simulated. A real shop would verify the user.")


# Starts a new chat for a customer and shows the greeting.
def start_chat(cid):
    # Create the bot object for this customer.
    chat = SupportChat(cid)
    # Keep it in session_state, so it survives Streamlit re-running this file.
    st.session_state.chat = chat
    # The messages shown on screen: a list of (who, text, tool calls). It starts with the greeting.
    st.session_state.history = [("assistant", chat.greet(), [])]


# Get the chat we kept earlier. It is None on the very first run.
current = st.session_state.get("chat")
# Start a chat if there is none yet, or if the user picked a different customer in the dropdown.
if current is None or current.customer_id != customer_id:
    # If a previous customer's chat exists...
    if current is not None:
        # ...save it to long-term memory before switching.
        current.end()  # save the previous customer's chat
    # Start a fresh chat for the selected customer.
    start_chat(customer_id)

# Draw the button. It is True only in the run right after the user clicks it.
if st.sidebar.button("End chat and save memory"):
    # Show a "Saving..." spinner while the model writes the notes.
    with st.spinner("Saving..."):
        # Save this chat into long-term memory.
        st.session_state.chat.end()
        # Start a new chat. Its greeting can now use the saved notes.
        start_chat(customer_id)

# The big title of the page.
st.title("ShopEasy Support")
# Draw every message of the chat so far.
for role, text, calls in st.session_state.history:
    # Show it as a chat bubble. role is "user" or "assistant".
    with st.chat_message(role):
        # Show each tool the bot used, as small grey text above its reply.
        for call in calls:
            # The 🔧 icon marks a tool call.
            st.caption(f"🔧 {call}")
        # The message text.
        st.markdown(text)

# Draw the chat box at the bottom. "question" is the typed text, or None if nothing was sent.
question = st.chat_input("Ask about an order, return or damaged item")
# Only when the user has sent something...
if question:
    # ...show their message right away.
    with st.chat_message("user"):
        # The message text.
        st.markdown(question)
    # Show a "Thinking..." spinner while the bot works.
    with st.spinner("Thinking..."):
        # Get the bot's reply and the tools it used.
        reply, calls = st.session_state.chat.ask(question)
    # Add both messages to the history, so they are drawn on the next run.
    st.session_state.history += [("user", question, []),
                                 ("assistant", reply, calls)]
    # Re-run the page now, so the new messages and the sidebar update.
    st.rerun()

# shown after the chat runs, so it is always up to date
# A collapsible box in the sidebar with this customer's orders.
with st.sidebar.expander("My orders"):
    # Loop over each order of the selected customer.
    for order_id, product, status in query(
            # Get the three columns we want to show.
            "SELECT order_id, product, status FROM orders WHERE customer_id = ?",
            # The value for the ? mark.
            (customer_id,)):
        # Show one line, for example "1001: Wireless Headphones (delivered)".
        st.write(f"{order_id}: {product} ({status})")
# A collapsible box that shows the saved long-term notes.
with st.sidebar.expander("What the bot remembers"):
    # Show the notes as plain text, or "Nothing yet." if none are saved.
    st.text(load_notes(customer_id) or "Nothing yet.")
