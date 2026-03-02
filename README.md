# Meeting Room Booking AI Agent

A complete demo project showing how to build an AI agent that interacts with an MCP (Model Context Protocol) server for meeting room bookings.

## Project Structure

```
.
├── booking_server.py    # MCP server with booking logic
├── agent.py            # LangChain/LangGraph AI agent
├── requirements.txt    # Python dependencies
└── README.md          # This file
```

## Features

### MCP Server
- ✅ Multiple bookings per room with time slots
- ✅ Time conflict detection and prevention
- ✅ User authorization for cancellations
- ✅ Persistent JSON storage
- ✅ 6 tools: check availability, book, cancel, list room bookings, list user bookings

### AI Agent
- ✅ Natural language interface for booking operations
- ✅ Uses Qwen 7B via Ollama (local LLM)
- ✅ ReAct agent pattern for reasoning and tool use
- ✅ Modern LangChain/LangGraph APIs (no deprecated functions)
- ✅ Async support for better performance

## Prerequisites

1. **Python 3.10+** installed
2. **Ollama** installed and running
3. **Qwen 2 7B model** pulled in Ollama

## Installation

### Step 1: Install Python Dependencies

```bash
pip install -r requirements.txt --break-system-packages
```

Or install individually:

```bash
pip install mcp fastmcp pydantic langchain langchain-core langchain-ollama langgraph httpx --break-system-packages
```

### Step 2: Install and Setup Ollama

#### On macOS/Linux:
```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull Qwen 2 7B model
ollama pull qwen2:7b

# Start Ollama server (if not auto-started)
ollama serve
```

#### On Windows:
1. Download from https://ollama.com/download
2. Install and run Ollama
3. Open terminal and run: `ollama pull qwen2:7b`

## Running the System

### Terminal 1: Start the MCP Server

```bash
python booking_server.py
```

You should see:
```
Starting MCP Booking Server...
INFO:     Started server process
INFO:     Uvicorn running on http://127.0.0.1:8000
```

### Terminal 2: Start the AI Agent

```bash
python agent.py
```

You should see:
```
============================================================
🤖 Meeting Room Booking Agent
============================================================

📡 Connecting to MCP Server...
🔧 Loading MCP Tools...
✅ Loaded 6 tools from MCP Server

Available tools:
  - check_availability: Check whether a meeting room is available...
  - book_room: Book a meeting room for a specific user...
  ...

🧠 Initializing Qwen 7B via Ollama...
✅ Qwen 7B Ready

🔗 Creating ReAct Agent...
✅ Agent Ready!
```

## Usage Examples

### Example 1: Check Availability
```
You: Is room 101 available on March 15, 2024 from 9am to 10am?

Agent: Let me check that for you.
[Agent uses check_availability tool]
Yes, room 101 is available from 2024-03-15 09:00 to 2024-03-15 10:00.
```

### Example 2: Book a Room
```
You: Book room 101 for alice on March 15, 2024 from 9am to 10am

Agent: I'll book that room for you.
[Agent uses book_room tool]
Successfully booked room 101 for alice. Your booking ID is: 101_alice_2024-03-15_09:00
```

### Example 3: Handle Conflicts
```
You: Book room 101 for bob on March 15, 2024 from 9:30am to 10:30am

Agent: Let me try to book that.
[Agent uses book_room tool]
I'm sorry, but room 101 is already booked by alice from 2024-03-15 09:00 to 2024-03-15 10:00. 
Would you like to try a different time?
```

### Example 4: List Bookings
```
You: Show me all bookings for room 101

Agent: Here are all the bookings for room 101:
1. alice - 2024-03-15 09:00 to 10:00 (ID: 101_alice_2024-03-15_09:00)
2. bob - 2024-03-15 14:00 to 15:00 (ID: 101_bob_2024-03-15_14:00)
Total: 2 bookings
```

### Example 5: Cancel a Booking
```
You: Cancel the booking 101_alice_2024-03-15_09:00 for alice in room 101

Agent: I'll cancel that booking.
[Agent uses cancel_room tool]
Successfully cancelled booking 101_alice_2024-03-15_09:00.
```

## Architecture

### How It Works

```
┌─────────────┐         ┌──────────────┐         ┌─────────────┐
│   User      │ ──────> │  AI Agent    │ ──────> │ MCP Server  │
│  (Natural   │         │  (LangGraph  │         │ (FastMCP)   │
│  Language)  │         │   + Qwen)    │         │             │
└─────────────┘         └──────────────┘         └─────────────┘
                               │                        │
                               │                        │
                               v                        v
                        ┌──────────────┐        ┌─────────────┐
                        │  Reasoning   │        │ booking_db  │
                        │  + Tool Use  │        │   .json     │
                        └──────────────┘        └─────────────┘
```

1. **User** types natural language query
2. **AI Agent** (Qwen 7B) reasons about what tools to use
3. **MCP Server** executes the tools and returns results
4. **Agent** formats the response for the user

### Key Components

#### `booking_server.py`
- FastMCP server running on port 8000
- Exposes 6 tools via HTTP
- Stores data in `booking_db.json`

#### `agent.py`
- `MCPClient`: Custom HTTP client to communicate with MCP server
- `create_langchain_tool_from_mcp()`: Converts MCP tools to LangChain tools
- `create_react_agent()`: Creates a ReAct agent with reasoning capabilities

## Time Format

All times must be in format: `YYYY-MM-DD HH:MM`

Examples:
- `2024-03-15 09:00`
- `2024-12-25 14:30`
- `2025-01-01 00:00`

The agent is smart enough to convert natural language like "March 15, 2024 at 9am" to the correct format.

## Troubleshooting

### Issue: "Error connecting to MCP server"
**Solution:** Make sure `booking_server.py` is running in another terminal.

### Issue: "Error connecting to Ollama"
**Solution:** 
1. Check if Ollama is running: `ollama list`
2. Start Ollama: `ollama serve`
3. Pull the model: `ollama pull qwen2:7b`

### Issue: "Module not found"
**Solution:** Install dependencies: `pip install -r requirements.txt --break-system-packages`

### Issue: Agent gives wrong time format
**Solution:** The agent should learn from errors. If it persists, add more examples in the system prompt.

### Issue: Database gets corrupted
**Solution:** Delete `booking_db.json` and restart the MCP server.

## Code Changes from Original

### What Was Updated

1. ✅ **Removed deprecated `MultiServerMCPClient`**
   - Created custom `MCPClient` class using `httpx`
   - Direct HTTP communication with MCP server

2. ✅ **Updated LangChain tool creation**
   - Using `StructuredTool.from_function()` instead of old adapters
   - Proper async support with `coroutine` parameter

3. ✅ **Modern LangGraph agent creation**
   - Using `create_react_agent()` with `model` parameter (not `llm`)
   - Added `state_modifier` for system prompt

4. ✅ **Better error handling**
   - Try-catch blocks for connection errors
   - Graceful degradation

5. ✅ **Improved UX**
   - Better terminal output with emojis and formatting
   - Clear status messages
   - Example commands shown at startup

## Learning Notes

This is a **minimal demo** for learning purposes. In production, you would add:

- 🔐 Authentication and authorization
- 🔒 Input validation and sanitization
- 📊 Better error handling and logging
- 💾 Database instead of JSON file
- 🧪 Unit tests and integration tests
- 📝 API documentation
- 🚀 Deployment configuration
- ⚡ Caching and performance optimization

## Next Steps

1. **Add more rooms**: Modify the agent to suggest available rooms
2. **Add notifications**: Email/SMS when bookings are confirmed
3. **Add recurring bookings**: Support weekly meetings
4. **Add room features**: Capacity, equipment, location filters
5. **Web interface**: Build a React frontend
6. **Calendar integration**: Sync with Google Calendar or Outlook

## Resources

- [FastMCP Documentation](https://github.com/jlowin/fastmcp)
- [LangChain Documentation](https://python.langchain.com/)
- [LangGraph Documentation](https://langchain-ai.github.io/langgraph/)
- [Ollama Documentation](https://ollama.com/docs)

## License

MIT License - Feel free to use this for learning!
