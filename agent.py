"""The support bot itself. Used by both chat.py (terminal) and app.py (web)."""
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from memory import load_notes, save_notes
from tools import create_handover, make_tools, query

load_dotenv()

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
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

llm = ChatGroq(model=MODEL, temperature=0) if os.getenv("GROQ_API_KEY") else None


class SupportChat:
    """One chat with one logged-in customer."""

    def __init__(self, customer_id: int):
        self.customer_id = customer_id
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())},
                       "recursion_limit": 12}
        self.name = query("SELECT name FROM customers WHERE customer_id = ?",
                          (customer_id,))[0][0]
        tools = make_tools(customer_id)
        llm_with_tools = llm.bind_tools(tools)

        def call_model(state: MessagesState):
            notes = load_notes(customer_id) or "No earlier chats."
            prompt = (f"{SYSTEM_PROMPT}\n\nNotes from this customer's earlier "
                      f"chats (use when relevant; tools give the current "
                      f"status):\n{notes}")
            messages = [SystemMessage(prompt)] + state["messages"]
            return {"messages": [llm_with_tools.invoke(messages)]}

        builder = StateGraph(MessagesState)
        builder.add_node("model", call_model)
        builder.add_node("tools", ToolNode(tools))
        builder.add_edge(START, "model")
        builder.add_conditional_edges("model", tools_condition)
        builder.add_edge("tools", "model")
        self.graph = builder.compile(checkpointer=InMemorySaver())

    def greet(self) -> str:
        text = f"Hi {self.name}, how can I help you?"
        notes = load_notes(self.customer_id)
        if notes:
            try:
                text = llm.invoke(
                    "Write a one-sentence greeting to returning customer "
                    f"{self.name}. Ask if they are here about the most recent "
                    "issue in these notes. Use only facts from the notes."
                    f"\n\n{notes}").content
            except Exception:
                pass  # keep the plain greeting
        # put the greeting in the chat, so a reply of "yes" makes sense
        self.graph.update_state(
            self.config, {"messages": [AIMessage(text)]}, as_node="model")
        return text

    def ask(self, question: str):
        """Return (reply, list of tool calls)."""
        calls, text = [], ""
        try:
            inputs = {"messages": [HumanMessage(question)]}
            for update in self.graph.stream(
                    inputs, self.config, stream_mode="updates"):
                for message in update.get("model", {}).get("messages", []):
                    calls += [f"{c['name']} {c['args']}" for c in message.tool_calls]
                    text = message.content
        except Exception as error:
            # code-level rule: if the bot fails, a human takes over
            ticket = create_handover(self.customer_id, f"Bot failed on: {question}")
            print("Bot error:", error)
            text = f"Sorry, something went wrong. A human will take over (ticket {ticket})."
        return text, calls

    def end(self) -> None:
        """Save what we learned to long-term memory."""
        messages = self.graph.get_state(self.config).values.get("messages", [])
        if not any(m.type == "human" for m in messages):
            return
        try:
            save_notes(llm, self.customer_id, messages)
        except Exception as error:
            print("Could not save memory:", error)