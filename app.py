"""Web version of the support bot. Run: streamlit run app.py"""
import streamlit as st

from agent import SupportChat, llm
from memory import load_notes
from tools import DB, query

st.set_page_config(page_title="ShopEasy Support", page_icon="🛍️")

if llm is None:
    st.error("GROQ_API_KEY is missing. Add it to your .env file.")
    st.stop()
if not DB.exists():
    st.error("shop.db not found. Run: python seed_db.py")
    st.stop()

customers = dict(query("SELECT customer_id, name FROM customers"))
customer_id = st.sidebar.selectbox(
    "Log in as (demo)", list(customers),
    format_func=lambda i: f"{customers[i]} (ID {i})")
st.sidebar.caption("Login is simulated. A real shop would verify the user.")


def start_chat(cid):
    chat = SupportChat(cid)
    st.session_state.chat = chat
    st.session_state.history = [("assistant", chat.greet(), [])]


current = st.session_state.get("chat")
if current is None or current.customer_id != customer_id:
    if current is not None:
        current.end()  # save the previous customer's chat
    start_chat(customer_id)

if st.sidebar.button("End chat and save memory"):
    with st.spinner("Saving..."):
        st.session_state.chat.end()
        start_chat(customer_id)

st.title("ShopEasy Support")
for role, text, calls in st.session_state.history:
    with st.chat_message(role):
        for call in calls:
            st.caption(f"🔧 {call}")
        st.markdown(text)

question = st.chat_input("Ask about an order, return or damaged item")
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.spinner("Thinking..."):
        reply, calls = st.session_state.chat.ask(question)
    st.session_state.history += [("user", question, []),
                                 ("assistant", reply, calls)]
    st.rerun()

# shown after the chat runs, so it is always up to date
with st.sidebar.expander("My orders"):
    for order_id, product, status in query(
            "SELECT order_id, product, status FROM orders WHERE customer_id = ?",
            (customer_id,)):
        st.write(f"{order_id}: {product} ({status})")
with st.sidebar.expander("What the bot remembers"):
    st.text(load_notes(customer_id) or "Nothing yet.")