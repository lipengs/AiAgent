from langchain.agents import create_agent
from langchain_core.tools import tool
import os
from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from pydantic import Field
from langchain.agents.structured_output import ToolStrategy   # 注意导入路径
from pydantic import BaseModel, Field


# 加载同目录下的 .env，否则 os.getenv("DEEPSEEK_API_KEY") 取不到值
load_dotenv(Path(__file__).parent / ".env")

# 1. 初始化模型
llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)

class WeatherReport(BaseModel):
    """某城市的天气报告"""
    city: str = Field(description="城市名，如 北京")
    condition: str = Field(description="天气状况，如 晴天")
    temp_low: int = Field(description="最低气温，单位摄氏度")
    temp_high: int = Field(description="最高气温，单位摄氏度")

    
@tool
def get_weather(city: str) -> str:
    """获取城市天气信息"""
    weather_db = {
        "北京": "晴天，15-25度",
        "上海": "多云，18-28度",
        "深圳": "小雨，20-30度",
    }
    return weather_db.get(city, f"{city}的天气信息暂不可用")

@tool
def calculator(expression: str) -> str:
    """执行数学计算"""
    try:
        result = eval(expression)
        return f"计算结果: {expression} = {result}"
    except:
        return "计算错误"

@tool  
def search_knowledge(query: str) -> str:
    """搜索知识库"""
    knowledge = {
        "LangChain": "LangChain是一个用于开发LLM应用的框架，支持工具、代理、内存管理等功能。",
        "机器学习": "机器学习是AI的子集，让系统能从数据中自动学习和改进。",
    }
    for key, value in knowledge.items():
        if key in query:
            return value
    return f"未找到关于'{query}'的信息"


# 3. 创建 Agent
agent = create_agent(
    model=llm,
    tools=[get_weather, calculator, search_knowledge],
    system_prompt="你是一个专业的中文助手。仔细分析用户问题，选择合适的工具来回答。",
    response_format=ToolStrategy(WeatherReport),  
)


test_queries = [
    "给我讲讲什么是机器学习",
]

for query in test_queries:
    print(f"\n用户: {query}")
    
    result = agent.invoke({
        "messages": [{"role": "user", "content": query}]
    })
    final_message = result["messages"][-1]
    print(f"助手: {final_message.content}")
    print(f"final_message: {result["messages"]}")