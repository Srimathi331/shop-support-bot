# ShopEasy Support Bot with Memory

A customer support chatbot that handles order queries, returns and damage reports, and remembers each customer across chats.

**Demo video:** https://github.com/Srimathi331/shop-support-bot

![Chat screenshot](screenshot.png)

## Features
- Answers shipping, return and damage policy questions
- Checks order status, starts returns and files damage reports through tool calls
- Short-term memory within a chat, long-term memory per customer across chats
- Hands over to a human when the customer is angry, asks for a person or disputes a refusal
- Return and damage rules are enforced in Python, not left to the model
- Each customer can see only their own orders

## Tech stack
Python, LangGraph, Groq (`openai/gpt-oss-120b`), SQLite, Streamlit

## How it works
1. The model receives the message, shop policies and the customer's notes.
2. It asks for a tool when it needs order data; the code runs it against SQLite.
3. When a chat ends, it is summarised into short notes used in the next chat.

## Run it
Copy `.env.example` to `.env` and put your Groq key in it, then:

```
pip install -r requirements.txt
python seed_db.py
streamlit run app.py
```

## Files
| File | Job |
|---|---|
| `app.py` | Streamlit web page |
| `chat.py` | Terminal version |
| `agent.py` | Connects model, tools and memory |
| `tools.py` | Order, return, damage and handover actions |
| `memory.py` | Long-term notes per customer |
| `seed_db.py` | Creates the fake shop data |
| `policies.md` | Shop rules given to the model |

## Limitations
- Login is simulated with a dropdown. A real shop would verify the user.
- All customers and orders are fake.
- Memory is saved only when you click "End chat and save memory" or switch customer.
- The model can still make small assumptions in its wording.

## What I would improve next
- Real authentication
- Automated tests for replies and saved notes
- Save memory automatically when a chat is abandoned
- Answer policy questions with retrieval (RAG) and show the source
