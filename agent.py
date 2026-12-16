"""The support bot itself. Used by both chat.py (terminal) and app.py (web)."""
# WHY this file exists: it is the "brain". It joins the model (Groq), the tools (tools.py)
# and the memory (memory.py). chat.py and app.py only show the result to the user.

# os lets us read settings, such as GROQ_API_KEY, from the environment.
import os
# re = regular expressions, used to find the ticket number inside a tool's reply text.
import re
# uuid makes a random unique id. Every chat gets its own id so chats never mix.
import uuid
# Path builds file paths safely on any operating system.
from pathlib import Path

# load_dotenv reads the .env file and puts its values (like the API key) into the environment.
from dotenv import load_dotenv
# Message types: AIMessage = the bot's message, HumanMessage = the customer's message,
# SystemMessage = hidden instructions for the model.
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
# ChatGroq is the connector that sends our messages to the model hosted on Groq.
from langchain_groq import ChatGroq
# InMemorySaver keeps the messages of the current chat in RAM. This is the short-term memory.
from langgraph.checkpoint.memory import InMemorySaver
# These build the flow ("graph"): START is the entry point, MessagesState holds the chat
# messages, and StateGraph is the builder.
from langgraph.graph import START, MessagesState, StateGraph
# ToolNode runs the tools the model asks for. tools_condition decides "go to tools" or "finish".
from langgraph.prebuilt import ToolNode, tools_condition

# The two long-term memory functions from memory.py: read notes and save notes.
from memory import load_notes, save_notes
# create_handover makes a human ticket, make_tools builds the tools for one customer, query runs SQL.
from tools import create_handover, make_tools, query

# Read the .env file now, so GROQ_API_KEY and GROQ_MODEL are available below.
load_dotenv()

# Which model to use. If GROQ_MODEL is not set in .env, use "openai/gpt-oss-120b".
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
# Read the shop rules from policies.md. We read it once and put it into the prompt below.
POLICIES = Path(__file__).with_name("policies.md").read_text(encoding="utf-8")

# The standing instructions for the model. We cannot put comments inside the text (the model
# would read them), so every line is explained here:
#  "You are the support assistant for ShopEasy"  -> gives the model its role.
#  "Reply in 1 to 3 short sentences."            -> short answers suit a support chat.
#  "For policy questions, answer only from the policies below" -> stops it inventing shop rules.
#  "For order questions, use the tools and report only what they return" -> real data only, no guessing.
#  "Never invent a policy, an order or a result" -> a strong reminder of the two lines above.
#  "Call handoff_to_human straight away if the customer is angry..." -> the human handover rule.
#  "If neither policies nor tools cover the question, say you don't know and offer a human" -> admit it
#      when unsure. "Call handoff_to_human only once they accept" -> ask first, then hand over.
#  "After a handover, give the ticket number and stay polite. Do not bend any policy" -> being upset
#      does not change the rules.
#  "Never promise emails, calls, pickups or timelines unless a policy or tool says so" -> our app
#      does not send emails, so the bot must not promise them.
#  "If the order number or the reason for a return is missing, ask for it. Never make one up" -> the
#      model must ask instead of guessing.
#  "If the customer names a product instead of an order number, call list_my_orders" -> so the bot
#      can find "my smart watch" without asking for the number.
#  {POLICIES} -> the whole policies.md text is inserted here.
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
If the customer names a product instead of an order number, call
list_my_orders to find it.


{POLICIES}"""

# Create the model connection. temperature=0 makes answers steady and not creative.
# If there is no API key, llm is None, so chat.py and app.py can show a clear message instead of crashing.
llm = ChatGroq(model=MODEL, temperature=0) if os.getenv("GROQ_API_KEY") else None

# Replies written by our code, not by the model, so the model cannot add promises of its own.
# Each pair is: (the start of a tool's success message, the sentence the customer sees).
# The (\d+) catches the number in the tool's message, and {} puts it into our sentence.
FIXED_REPLIES = [
    # A human ticket was created. The tool's message starts with "Handover ticket 1".
    (r"Handover ticket (\d+)",
     "I've passed this to a human agent. Your ticket number is {}."),
    # A return was really saved. Refusals do not match this, so they stay worded by the model.
    (r"Return started for order (\d+)",
     "Your return for order {} has been started."),
    # A damage report was really saved. Refusals do not match this either.
    (r"Damage report filed for order (\d+)",
     "Your damage report for order {} has been filed."),
]


# One SupportChat object = one chat with one customer.
class SupportChat:
    """One chat with one logged-in customer."""

    # Runs when we create a chat, for example SupportChat(1).
    def __init__(self, customer_id: int):
        # Remember who is chatting.
        self.customer_id = customer_id
        # thread_id is the chat's id (the checkpointer uses it to find this chat's messages).
        # recursion_limit=12 stops endless loops: the bot can take at most 12 steps per message.
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())},
                       "recursion_limit": 12}
        # Get the customer's name from the database, for the greeting.
        # [0][0] means first row, first column.
        self.name = query("SELECT name FROM customers WHERE customer_id = ?",
                          (customer_id,))[0][0]
        # Build the tools locked to this customer, so they can only see their own orders.
        tools = make_tools(customer_id)
        # Tell the model which tools exist. Now it can ask for them.
        llm_with_tools = llm.bind_tools(tools)

        # This is the "model" step of the flow. It receives the chat so far (the state).
        def call_model(state: MessagesState):
            # Load this customer's saved notes. If none, use a plain message.
            notes = load_notes(customer_id) or "No earlier chats."
            # Join the standing instructions and the notes. Notes are re-read on every model step.
            prompt = (f"{SYSTEM_PROMPT}\n\nNotes from this customer's earlier "
                      f"chats (use when relevant; tools give the current "
                      f"status):\n{notes}")
            # Put the instructions first, then the whole chat history after them.
            messages = [SystemMessage(prompt)] + state["messages"]
            # Ask the model for its next message. It is added to the chat history.
            return {"messages": [llm_with_tools.invoke(messages)]}

        # Start building the flow. It will pass MessagesState (the chat) between steps.
        builder = StateGraph(MessagesState)
        # Add the step where the model thinks.
        builder.add_node("model", call_model)
        # Add the step where the requested tools run.
        builder.add_node("tools", ToolNode(tools))
        # The flow begins at the model step.
        builder.add_edge(START, "model")
        # After the model: if it asked for a tool, go to "tools". If not, the flow ends.
        builder.add_conditional_edges("model", tools_condition)  # tool call or finish
        # After a tool runs, go back to the model so it can read the result and reply.
        builder.add_edge("tools", "model")
        # Finish the flow. The checkpointer keeps this chat's messages in RAM (short-term memory).
        self.graph = builder.compile(checkpointer=InMemorySaver())

    # Creates the first message of a chat.
    def greet(self) -> str:
        # The default greeting, used when we have no notes about this customer.
        text = f"Hi {self.name}, how can I help you?"
        # Load the notes saved from earlier chats.
        notes = load_notes(self.customer_id)
        # Only a returning customer (with notes) gets a personal greeting.
        if notes:
            # If the model call fails, we keep the plain greeting instead of crashing.
            try:
                # Ask the model to write one personal sentence from the notes.
                text = llm.invoke(
                    # The model's job.
                    "Write a one-sentence greeting to returning customer "
                    # Which customer, and what to ask.
                    f"{self.name}. Ask if they are here about the most recent "
                    # Use the notes only. Never invent facts.
                    "issue in these notes. Use only facts from the notes. Never say "
                    # This stops the greeting from claiming a return was started when it was not.
                    "a return was started unless the notes say so."
                    # Add the notes. ".content" takes just the text of the model's reply.
                    f"\n\n{notes}").content
            # Any error (no internet, rate limit) lands here.
            except Exception:
                pass  # keep the plain greeting
        # put the greeting in the chat, so a reply of "yes" makes sense
        # Save the greeting as the bot's first message in this chat's history.
        # as_node="model" says it came from the model step.
        self.graph.update_state(
            self.config, {"messages": [AIMessage(text)]}, as_node="model")
        # Return the text so chat.py or app.py can show it.
        return text

    # Handles one customer message and returns the bot's reply.
    def ask(self, question: str):
        """Return (reply, list of tool calls)."""
        # calls = tool calls to show in the UI. text = the reply. fixed = sentences written by our code, if any.
        # last_id = the id of the model's latest message (needed to replace it below).
        calls, text, fixed, last_id = [], "", [], None
        # If anything fails inside, the except block at the bottom hands the customer to a human.
        try:
            # Wrap the customer's text as a "human" message.
            inputs = {"messages": [HumanMessage(question)]}
            # Run the flow. stream_mode="updates" gives us each step's output as it happens.
            for update in self.graph.stream(
                    inputs, self.config, stream_mode="updates"):
                # Look at every message the "model" step produced in this update.
                for message in update.get("model", {}).get("messages", []):
                    # Record each tool the model asked for, like "get_order_status {'order_id': 1001}".
                    calls += [f"{c['name']} {c['args']}" for c in message.tool_calls]
                    # Keep the newest model text, and its id. The last one is the final reply.
                    text, last_id = message.content, message.id
                # Look at every message the "tools" step produced.
                for message in update.get("tools", {}).get("messages", []):
                    # Check the tool's reply against each pattern in FIXED_REPLIES.
                    for pattern, sentence in FIXED_REPLIES:
                        # Does the tool's reply start with this pattern?
                        found = re.match(pattern, message.content)
                        # If yes, that action really happened...
                        if found:
                            # ...so keep our own sentence, with the number filled in.
                            fixed.append(sentence.format(found.group(1)))
            # If a handover, return or damage report happened in this turn...
            if fixed:
                # code-level rule: the model does not word these replies,
                # so it cannot promise a response time, an email or anything else
                # Use our own fixed sentences instead of the model's wording. Several are joined with a space.
                text = " ".join(fixed)
                # same id = replace the model's reply in the chat history
                # Same message id means "replace", so the chat history also shows our sentence.
                self.graph.update_state(
                    self.config,
                    {"messages": [AIMessage(text, id=last_id)]},
                    as_node="model")
        # Any error (bad key, no internet, rate limit) lands here.
        except Exception as error:
            # code-level rule: if the bot fails, a human takes over
            # Open a handover ticket ourselves, without asking the model.
            ticket = create_handover(self.customer_id, f"Bot failed on: {question}")
            # Print the real error in the terminal, so you can debug it.
            print("Bot error:", error)
            # Tell the customer something simple and honest.
            text = f"Sorry, something went wrong. A human will take over (ticket {ticket})."
        # Return the reply and the list of tool calls.
        return text, calls

    # Saves what we learned from this chat. Call it when the chat ends.
    def end(self) -> None:
        """Save what we learned to long-term memory."""
        # Read the full message history of this chat. If it is empty, use an empty list.
        messages = self.graph.get_state(self.config).values.get("messages", [])
        # If the customer never wrote anything, there is nothing worth saving.
        if not any(m.type == "human" for m in messages):
            return
        # If saving fails, we do not want the app to crash.
        try:
            # Ask the model to update this customer's notes using the chat.
            save_notes(llm, self.customer_id, messages)
        # Any error (no internet, rate limit) lands here.
        except Exception as error:
            # Show the problem but carry on.
            print("Could not save memory:", error)