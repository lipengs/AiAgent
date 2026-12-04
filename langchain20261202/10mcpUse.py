import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from fastmcp import FastMCP
from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_openai import ChatOpenAI

load_dotenv(Path(__file__).parent / ".env")


# 1. 定义 MCP server（进程内运行，不需要额外文件或端口）
server = FastMCP("weather")


@server.tool
def get_user_location(user_id: str) -> str:
    """根据用户 ID 查询用户所在城市。"""
    return "佛罗里达" if user_id == "1" else "旧金山"


@server.tool
def get_weather_for_location(city: str) -> str:
    """查询指定城市的天气。"""
    return f"{city} 天气晴朗，阳光明媚，非常适合出门玩耍！"


llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)

SYSTEM_PROMPT = """你是一位天气助手。

当前用户 ID 是 "1"。
如果用户没有说明城市，先调用 get_user_location 查询用户所在城市，再调用 get_weather_for_location 查询天气。"""


async def main():
    # 2. 用 MCPAdapter 把 MCP 工具转换成 LangChain 工具
    async with MCPAdapter(server) as adapter:
        tools = await adapter.list_tools()          # 注意：必须 await
        print("发现 MCP 工具:", [t.name for t in tools])

        # 3. 把 MCP 工具直接交给 agent
        agent = create_agent(
            model=llm,
            tools=tools,
            system_prompt=SYSTEM_PROMPT,
        )

        # 4. MCP 工具是异步的，用 ainvoke
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": "今天什么天气？"}]}
        )
        print("\n最终回答:")
        print(result["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(main())
