"""Step 4: the chatbot remembers the conversation inside one chat."""
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from tools import DB, make_tools

load_dotenv()

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
CUSTOMER_ID = 1  # Priya, until we add the login dropdown in step 7
POLICIES = Path(__file__).with_name("policies.md").read_text(encoding="utf-8")

SYSTEM_PROMPT = f"""You are the support assistant for ShopEasy, an online shop.
Reply in 1 to 3 short sentences.
For policy questions, answer only from the policies below. For order
questions, use the tools and report only what they return. Never invent
a policy, an order or a result.
If neither covers the question, say you don't know and offer to connect
the customer to a human.
Never promise emails, calls, pickups or timelines unless a policy or a
tool result says so.
If the order number or the reason for a return is missing, ask for it.
Never make one up.

{POLICIES}"""

llm = ChatGroq(model=MODEL, temperature=0)
tools = make_tools(CUSTOMER_ID)
llm_with_tools = llm.bind_tools(tools)


def call_model(state: MessagesState):
    messages = [SystemMessage(SYSTEM_PROMPT)] + state["messages"]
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


def main():
    if not os.getenv("GROQ_API_KEY"):
        raise SystemExit("GROQ_API_KEY is missing. Add it to your .env file.")
    if not DB.exists():
        raise SystemExit("shop.db not found. Run: python seed_db.py")
    print("ShopEasy support. Type 'new' for a new chat, 'quit' to exit.")
    thread_id = str(uuid.uuid4())  # one id = one chat
    while True:
        question = input("\nYou: ").strip()
        if question.lower() in {"quit", "exit"}:
            break
        if question.lower() == "new":
            thread_id = str(uuid.uuid4())
            print("--- new chat ---")
            continue
        if not question:
            continue
        try:
            print("Bot:", answer(question, thread_id))
        except Exception as error:  # bad key, rate limit, no internet
            print("Bot: Sorry, something went wrong:", error)
            thread_id = str(uuid.uuid4())  # drop a half-finished chat
            print("--- new chat ---")


if __name__ == "__main__":
    main()