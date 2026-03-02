import asyncio
import logging
from langchain_core.messages import HumanMessage
from langchain_ollama import ChatOllama
from langchain.agents import create_agent
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from typing import Any, Dict
import httpx
import json
import os

# ==============================
#  FILE LOGGER SETUP
# ==============================

os.makedirs("logs", exist_ok=True)

logging.basicConfig(
    filename="logs/agent_runtime.log",
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s",
    filemode="w"
)

logger = logging.getLogger(__name__)


# ==============================
#  MCP CLIENT
# ==============================

class MCPClient:
    """Client for communicating with MCP server via HTTP."""

    def __init__(self, server_url: str):
        self.server_url = server_url

    async def send_request(self, method: str, params: Dict[str, Any] = None):
        """Send JSON-RPC request to MCP server."""
        request_data = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params or {}
        }

        logger.info(f"➡ MCP REQUEST → {method}")
        logger.info(f"➡ PARAMS → {params}")

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.server_url,
                    json=request_data,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream"
                    }
                )

                response.raise_for_status()
                result = response.json()

                logger.info(f"⬅ MCP RESPONSE ← {result}")

                if "error" in result:
                    raise Exception(result["error"])

                return result.get("result", {})
                
        except httpx.ConnectError:
            logger.error(f"Failed to connect to MCP server at {self.server_url}")
            raise Exception(f"MCP server unavailable at {self.server_url}")
        except httpx.TimeoutException:
            logger.error("MCP request timed out")
            raise Exception("MCP server request timed out")

    async def list_tools(self):
        """Retrieve list of available tools from MCP server."""
        return (await self.send_request("tools/list")).get("tools", [])

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]):
        """Execute a tool on the MCP server."""
        logger.info(f"\n🔧 TOOL CALL → {tool_name}")
        logger.info(f"📥 TOOL ARGS → {arguments}")

        result = await self.send_request(
            "tools/call",
            {"name": tool_name, "arguments": arguments}
        )

        logger.info(f"📤 TOOL OUTPUT ← {result}")

        # Parse MCP response format
        if isinstance(result, dict) and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                first = content[0]
                if isinstance(first, dict) and "text" in first:
                    return first["text"]
                return str(first)
            return str(content)
        return str(result)


# ==============================
# 🔧 CREATE LANGCHAIN TOOLS FROM MCP
# ==============================

def create_langchain_tools_from_mcp(mcp_client: MCPClient, mcp_tools: list):
    """Convert MCP tools to LangChain @tool decorated functions."""
    
    langchain_tools = []
    
    for mcp_tool in mcp_tools:
        tool_name = mcp_tool["name"]
        tool_desc = mcp_tool.get("description", "")
        
        # Create async function dynamically
        async def tool_func(**kwargs):
            # Closure captures tool_name for each iteration
            return await mcp_client.call_tool(tool_func._tool_name, kwargs)
        
        # Store tool name as attribute to avoid closure issues
        tool_func._tool_name = tool_name
        
        # Decorate with @tool
        decorated_tool = tool(tool_func)
        decorated_tool.name = tool_name
        decorated_tool.description = tool_desc
        
        langchain_tools.append(decorated_tool)
        logger.info(f"✅ Created tool: {tool_name}")
    
    return langchain_tools


# ==============================
# 🚀 MAIN AGENT
# ==============================

async def main():
    """Main agent loop with modern LangChain API."""

    logger.info("===== AGENT STARTED =====")

    # Initialize MCP client
    try:
        mcp = MCPClient("http://127.0.0.1:8000/mcp")
        tools = await mcp.list_tools()
        logger.info(f"Loaded Tools → {[t['name'] for t in tools]}")
    except Exception as e:
        logger.error(f"Failed to connect to MCP server: {e}")
        print("❌ Error: Cannot connect to MCP server at http://127.0.0.1:8000/mcp")
        print("   Make sure the server is running first!")
        return

    # Convert MCP tools to LangChain tools
    lc_tools = create_langchain_tools_from_mcp(mcp, tools)

    # Initialize LLM
    llm = ChatOllama(
        model="qwen2.5:7b",
        temperature=0,
        base_url="http://localhost:11434"
    )

    # System prompt
    SYSTEM_PROMPT = """You are a helpful meeting room booking assistant.

When handling time-based queries:
- Always use YYYY-MM-DD HH:MM format (e.g., "2024-03-15 09:00")
- Check availability before attempting to book
- Confirm bookings with the booking_id
- Be clear and concise in your responses

Available tools:
- check_availability: Check if a room is free
- book_room: Book a room for a user
- cancel_room: Cancel an existing booking
- list_bookings: Show all bookings for a room
- list_user_bookings: Show all bookings for a user"""

    # Set up memory checkpointer
    checkpointer = MemorySaver()

    # Create agent with modern API
    agent = create_agent(
        model=llm,
        tools=lc_tools,
        system_prompt=SYSTEM_PROMPT,
        checkpointer=checkpointer
    )

    logger.info("===== AGENT READY =====")
    print("\n✅ Meeting Room Booking Agent Ready!")
    print("Type your requests (e.g., 'Book room 101 for alice tomorrow 2pm-3pm')")
    print("Type 'quit' to exit\n")

    # Conversation loop
    thread_id = "default_conversation"
    
    while True:
        try:
            user_input = input("You: ").strip()
            
            if not user_input:
                continue
                
            if user_input.lower() in ["quit", "exit", "bye"]:
                logger.info("Agent stopped by user")
                print("👋 Goodbye!")
                break

            logger.info(f"\n🧑 USER INPUT → {user_input}")
            logger.info("========== NEW INTERACTION ==========")

            # Configure with thread_id for memory
            config = {"configurable": {"thread_id": thread_id}}

            # Invoke agent
            response = await agent.ainvoke(
                {"messages": [HumanMessage(content=user_input)]},
                config=config
            )

            # Extract final response
            messages = response.get("messages", [])
            if messages:
                final_message = messages[-1]
                final_content = final_message.content
                
                logger.info(f"\n🤖 FINAL RESPONSE ← {final_content}")
                print(f"\n🤖 {final_content}\n")
            else:
                logger.warning("No response from agent")
                print("\n⚠️  No response generated\n")

        except KeyboardInterrupt:
            logger.info("Agent interrupted by user")
            print("\n👋 Goodbye!")
            break
            
        except Exception as e:
            logger.exception("Runtime Error")
            print(f"\n❌ Error: {e}\n")


if __name__ == "__main__":
    asyncio.run(main())
