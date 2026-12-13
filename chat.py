"""Step 5: the chatbot also remembers each customer across chats."""
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from memory import load_notes, save_notes
from tools import DB, create_handover, make_tools, query

load_dotenv()

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


def login() -> int:
    """Ask who is chatting. No default, so we never assume an identity."""
    if not DB.exists():
        raise SystemExit("shop.db not found. Run: python seed_db.py")
    ids = {str(row[0]) for row in query("SELECT customer_id FROM customers")}
    while True:
        text = input("Customer ID: ").strip()
        if text in ids:
            return int(text)
        print("No such customer.")


CUSTOMER_ID = login()
POLICIES = Path(__file__).with_name("policies.md").read_text(encoding="utf-8")

SYSTEM_PROMPT = f"""You are the support assistant for ShopEasy, an online shop.
Reply in 1 to 3 short sentences.
For policy questions, answer only from the policies below. For order
questions, use the tools and report only what they return. Never invent
a policy, an order or a result.
Call handoff_to_human straight away if the customer is angry or abusive,
asks for a human or manager, or disputes a refusal.
If neither policies nor tools cover the question, say you don't know and
offer a human. Call handoff_to_human only once they accept.
After a handover, give the ticket number and stay polite. Do not bend any
policy to calm the customer.
Never promise emails, calls, pickups or timelines unless a policy or a
tool result says so.
If the order number or the reason for a return is missing, ask for it.
Never make one up.

{POLICIES}"""

llm = ChatGroq(model=MODEL, temperature=0)
tools = make_tools(CUSTOMER_ID)
llm_with_tools = llm.bind_tools(tools)


def call_model(state: MessagesState):
    notes = load_notes(CUSTOMER_ID) or "No earlier chats."
    prompt = (f"{SYSTEM_PROMPT}\n\nNotes from this customer's earlier chats "
              f"(use when relevant; tools give the current status):\n{notes}")
    messages = [SystemMessage(prompt)] + state["messages"]
    return {"messages": [llm_with_tools.invoke(messages)]}


builder = StateGraph(MessagesState)
builder.add_node("model", call_model)
builder.add_node("tools", ToolNode(tools))
builder.add_edge(START, "model")
builder.add_conditional_edges("model", tools_condition)  # tool call or finish
builder.add_edge("tools", "model")
graph = builder.compile(checkpointer=InMemorySaver())  # short-term memory


def answer(question: str, thread_id: str) -> str:
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 12}
    text = ""
    inputs = {"messages": [HumanMessage(question)]}
    for update in graph.stream(inputs, config, stream_mode="updates"):
        for message in update.get("model", {}).get("messages", []):
            for call in message.tool_calls:
                print(f"  [tool] {call['name']} {call['args']}")
            text = message.content
    return text


def greeting() -> str:
    name = query("SELECT name FROM customers WHERE customer_id = ?",
                 (CUSTOMER_ID,))[0][0]
    notes = load_notes(CUSTOMER_ID)
    if not notes:
        return f"Hi {name}, how can I help you?"
    reply = llm.invoke(
        f"Write a one-sentence greeting to returning customer {name}. Ask if "
        "they are here about the most recent issue in these notes. Use only "
        f"facts from the notes.\n\n{notes}")
    return reply.content


def end_chat(thread_id: str) -> None:
    config = {"configurable": {"thread_id": thread_id}}
    messages = graph.get_state(config).values.get("messages", [])
    try:
        save_notes(llm, CUSTOMER_ID, messages)
    except Exception as error:
        print("(Could not save memory:", error, ")")


def new_chat() -> str:
    try:
        print("Bot:", greeting())
    except Exception as error:
        print("Bot: Hi, how can I help you?  (greeting failed:", error, ")")
    return str(uuid.uuid4())  # one id = one chat


def main():
    if not os.getenv("GROQ_API_KEY"):
        raise SystemExit("GROQ_API_KEY is missing. Add it to your .env file.")
    if not DB.exists():
        raise SystemExit("shop.db not found. Run: python seed_db.py")
    print("ShopEasy support. Type 'new' for a new chat, 'quit' to exit.")
    thread_id = new_chat()
    while True:
        question = input("\nYou: ").strip()
        if question.lower() in {"quit", "exit"}:
            end_chat(thread_id)
            break
        if question.lower() == "new":
            end_chat(thread_id)
            print("--- new chat ---")
            thread_id = new_chat()
            continue
        if not question:
            continue
        try:
            print("Bot:", answer(question, thread_id))
        except Exception as error:  # bad key, rate limit, no internet
            # code-level rule: if the bot fails, a human takes over
            ticket = create_handover(CUSTOMER_ID, f"Bot failed on: {question}")
            print(f"Bot: Sorry, something went wrong. A human will take over "
                  f"(ticket {ticket}).")
            print("  (error:", error, ")")
            end_chat(thread_id)  # keep what happened, then start clean
            print("--- new chat ---")
            thread_id = new_chat()


if __name__ == "__main__":
    main()