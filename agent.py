import asyncio
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.prebuilt import create_react_agent
from typing import Any, Dict, List
import httpx
import json


class MCPClient:
    """Simple MCP client that connects to MCP server over HTTP."""
    
    def __init__(self, server_url: str):
        self.server_url = server_url
        self.tools_cache = None
    
    async def list_tools(self) -> List[Dict[str, Any]]:
        """Fetch available tools from the MCP server."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.server_url}/list_tools",
                json={}
            )
            response.raise_for_status()
            result = response.json()
            return result.get("tools", [])
    
    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Call a specific tool on the MCP server."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.server_url}/call_tool",
                json={
                    "name": tool_name,
                    "arguments": arguments
                }
            )
            response.raise_for_status()
            result = response.json()
            
            # Handle different response formats
            if isinstance(result, dict):
                if "content" in result:
                    return result["content"]
                return result
            return result


def create_langchain_tool_from_mcp(mcp_client: MCPClient, tool_info: Dict[str, Any]):
    """Convert MCP tool definition to LangChain tool."""
    
    tool_name = tool_info.get("name", "unknown_tool")
    tool_description = tool_info.get("description", "No description available")
    
    # Create a dynamic tool function
    async def dynamic_tool(**kwargs) -> str:
        """Dynamically generated tool that calls MCP server."""
        try:
            result = await mcp_client.call_tool(tool_name, kwargs)
            return json.dumps(result, indent=2)
        except Exception as e:
            return f"Error calling {tool_name}: {str(e)}"
    
    # Set function metadata for LangChain
    dynamic_tool.__name__ = tool_name
    dynamic_tool.__doc__ = tool_description
    
    # Convert to LangChain tool using the @tool decorator pattern
    # We need to create the tool with proper schema
    from langchain_core.tools import StructuredTool
    
    # Extract input schema from MCP tool info
    input_schema = tool_info.get("inputSchema", {})
    
    return StructuredTool.from_function(
        func=dynamic_tool,
        name=tool_name,
        description=tool_description,
        coroutine=dynamic_tool,  # For async support
    )


async def main():
    print("\n" + "="*60)
    print(" Meeting Room Booking Agent")
    print("="*60 + "\n")
    
    print(" Connecting to MCP Server...\n")
    
    # Initialize MCP Client
    mcp_client = MCPClient(server_url="http://127.0.0.1:8000/mcp")
    
    try:
        # Fetch available tools from MCP server
        print(" Loading MCP Tools...")
        mcp_tools = await mcp_client.list_tools()
        print(f" Loaded {len(mcp_tools)} tools from MCP Server\n")
        
        # Display available tools
        print("Available tools:")
        for tool_info in mcp_tools:
            print(f"  - {tool_info.get('name')}: {tool_info.get('description', '')[:60]}...")
        print()
        
        # Convert MCP tools to LangChain tools
        langchain_tools = [
            create_langchain_tool_from_mcp(mcp_client, tool_info)
            for tool_info in mcp_tools
        ]
        
    except Exception as e:
        print(f" Error connecting to MCP server: {e}")
        print("\nMake sure the booking server is running:")
        print("  python booking_server.py")
        return
    
    # Initialize LLM
    print(" Initializing Qwen 7B via Ollama...")
    try:
        llm = ChatOllama(
            model="qwen2:7b",
            temperature=0,
            base_url="http://localhost:11434"  # Default Ollama URL
        )
        print(" Qwen 7B Ready\n")
    except Exception as e:
        print(f" Error connecting to Ollama: {e}")
        print("\nMake sure Ollama is running with qwen2:7b model:")
        print("  ollama pull qwen2:7b")
        print("  ollama serve")
        return
    
    # Create ReAct Agent
    print(" Creating ReAct Agent...")
    agent_executor = create_react_agent(
        model=llm,
        tools=langchain_tools,
        state_modifier="You are a helpful meeting room booking assistant. "
                       "Help users check availability, book rooms, cancel bookings, and list reservations. "
                       "Always use the format 'YYYY-MM-DD HH:MM' for times. "
                       "Be clear and concise in your responses."
    )
    print(" Agent Ready!\n")
    
    print("="*60)
    print(" You can now interact with the booking agent")
    print("="*60)
    print("\nExample commands:")
    print("  - Check if room 101 is available on 2024-03-15 from 09:00 to 10:00")
    print("  - Book room 101 for alice from 2024-03-15 09:00 to 10:00")
    print("  - Show all bookings for room 101")
    print("  - Show all my bookings (username: alice)")
    print("  - Cancel booking 101_alice_2024-03-15_09:00")
    print("\nType 'exit' or 'quit' to stop.\n")
    print("-"*60 + "\n")
    
    # Main interaction loop
    while True:
        try:
            user_input = input("You: ").strip()
            
            if not user_input:
                continue
            
            if user_input.lower() in ["exit", "quit", "q"]:
                print("\n Goodbye!\n")
                break
            
            print("\n Agent thinking...\n")
            
            # Invoke the agent
            result = await agent_executor.ainvoke(
                {"messages": [HumanMessage(content=user_input)]}
            )
            
            # Extract the final response
            messages = result.get("messages", [])
            if messages:
                final_message = messages[-1]
                response = final_message.content
                print(f" Agent:\n{response}\n")
            else:
                print(" No response from agent\n")
            
            print("-"*60 + "\n")
            
        except KeyboardInterrupt:
            print("\n\n Interrupted. Goodbye!\n")
            break
        except Exception as e:
            print(f"\n Error: {e}\n")
            print("-"*60 + "\n")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n Goodbye!\n")
