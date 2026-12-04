import os
from langchain.agents import create_agent
from langchain.agents.middleware import SummarizationMiddleware
from dataclasses import dataclass
from langchain.agents import create_agent
from langchain.tools import tool, ToolRuntime
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
import json
from pathlib import Path
from langgraph.checkpoint.memory import MemorySaver, InMemorySaver

@dataclass
class Context:
    """自定义运行时上下文架构。"""
    user_id: str

@tool
def get_weather_for_location(city: str) -> str:
    """获取给定城市的天气情况。"""
    return f"{city} 天气晴朗，阳光明媚，非常适合出门玩耍！"

@tool
def get_user_location(runtime: ToolRuntime[Context]) -> str:
    """根据用户 ID 检索用户信息。"""
    user_id = runtime.context.user_id
    return "佛罗里达" if user_id == "1" else "旧金山"

agent = create_agent(
    model="gpt-4o",
    tools=[get_weather_for_location, get_user_location],
    middleware=[
        SummarizationMiddleware(
            model="gpt-4o-mini",
            trigger=("tokens", 4000),
            keep=("messages", 20),
        ),
    ],
)