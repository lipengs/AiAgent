import os
from dataclasses import dataclass
from langchain.agents import create_agent
from langchain.tools import tool, ToolRuntime
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
import json
from pathlib import Path
from langgraph.checkpoint.memory import MemorySaver, InMemorySaver

load_dotenv(Path(__file__).parent / ".env")


SYSTEM_PROMPT = """你是一位精通天气预报的专家，说话喜欢用谐音梗或幽默的口吻。

你可以使用以下两个工具：
- get_weather_for_location: 用于查询特定城市的天气。
- get_user_location: 用于获取当前用户所在的地理位置。

如果用户询问天气，请确保你知道具体地点。如果从问题中可以看出用户指的是他们所在地，请先使用 get_user_location 工具获取位置。"""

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

checkpointer = InMemorySaver()


llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)

agent = create_agent(
    model=llm,
    system_prompt=SYSTEM_PROMPT,
    tools=[get_user_location, get_weather_for_location],
    context_schema=Context,
    checkpointer=checkpointer,
)

config = {"configurable": {"thread_id": "1"}}
ctx = Context(user_id="1")

print("Streaming agent execution:\n")
result1 = agent.invoke(
    {"messages": [{"role": "user", "content": "今天什么天气？"}]},
    config,
    context=ctx
)

state = agent.get_state(config) 
print("1当前记忆状态:", state.values)  # 输出当前记忆状态
print(result1["messages"][-1].content)

# for chunk in agent.stream(
#     {"messages": [{"role": "user", "content": "今天什么天气？"}]},
#     config=config,
#     context=ctx,
#     stream_mode="updates"
# ):
#     # updates 模式：chunk 形如 {"节点名": {"messages": [本条新增的消息]}}
#     for node_name, update in chunk.items():
#         if not isinstance(update, dict) or "messages" not in update:
#             continue

#         for msg in update["messages"]:
#             msg_type = msg.__class__.__name__

#             if getattr(msg, "tool_calls", None):
#                 # tool_calls 是 list[dict]，取 tc["name"]
#                 tools = [tc["name"] for tc in msg.tool_calls]
#                 print(f"[{node_name}/{msg_type}] Calling tools: {tools}")
#             elif msg.content:
#                 print(f"[{node_name}/{msg_type}] {msg.content}")
#             else:
#                 print(f"[{node_name}/{msg_type}]")
