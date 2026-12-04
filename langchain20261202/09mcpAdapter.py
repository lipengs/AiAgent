from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
import os
from dataclasses import dataclass
from langchain.agents import create_agent
from langchain.tools import tool, ToolRuntime
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
import json
from pathlib import Path
from langgraph.checkpoint.memory import MemorySaver, InMemorySaver
from langchain.agents.middleware import wrap_model_call, wrap_tool_call

load_dotenv(Path(__file__).parent / ".env")


llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)


async def main():
    async with MCPAdapter("https://example.com/mcp") as adapter:
        tools = await adapter.list_tools()
        agent = create_agent(
            model=llm,
            system_prompt="",
            tools=tools,
        )
        return await agent.ainvoke({"messages": [{"role": "user", "content": "..."}]})