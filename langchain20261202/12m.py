import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_openai import ChatOpenAI

load_dotenv(Path(__file__).parent / ".env")

llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)

async def main():
    # 本地脚本必须用 Path；字符串只接受 http(s) URL
    server_path = Path(__file__).with_name("11m.py")

    async with MCPAdapter(server_path) as adapter:
        tools = await adapter.list_tools()      # 必须 await
        print("发现工具:", [t.name for t in tools])

        agent = create_agent(model=llm, tools=tools)
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": "北京今天天气怎么样？"}]}
        )
        print(result["messages"][-1].content)

if __name__ == "__main__":
    asyncio.run(main())