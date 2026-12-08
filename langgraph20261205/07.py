import contextlib
import io
import math
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from typing import Annotated, Literal
from typing_extensions import TypedDict
import operator

# 复用 langchain20261202 目录下的 .env
load_dotenv(Path(__file__).resolve().parents[1] / "langchain20261202" / ".env")


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    iterations: Annotated[int, operator.add]


llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)


@tool
def python_executor(code: str) -> str:
    """执行 Python 代码并返回标准输出，例如：print(2 ** 10)"""
    buffer = io.StringIO()
    # 仅保留少量内置函数，避免模型执行危险操作；生产环境请改用沙箱
    safe_builtins = {
        "print": print,
        "range": range,
        "len": len,
        "sum": sum,
        "min": min,
        "max": max,
        "abs": abs,
        "round": round,
        "sorted": sorted,
        "str": str,
        "int": int,
        "float": float,
        "list": list,
        "dict": dict,
        "enumerate": enumerate,
        "zip": zip,
    }
    namespace = {"__builtins__": safe_builtins, "math": math}
    try:
        with contextlib.redirect_stdout(buffer):
            exec(code, namespace)
    except Exception as e:
        return f"执行出错: {type(e).__name__}: {e}"
    output = buffer.getvalue().strip()
    return output if output else "执行成功，但没有任何输出（记得用 print 打印结果）"


@tool
def text_analyzer(text: str) -> str:
    """统计文本的字符数、行数和词数"""
    lines = text.count("\n") + 1
    return (
        f"字符数: {len(text)}，行数: {lines}，"
        f"词数(按空白切分): {len(text.split())}"
    )


# 工具定义...
tools = [python_executor, text_analyzer]
tool_node = ToolNode(tools)

# 模型绑定工具
llm_with_tools = llm.bind_tools(tools)

def call_model(state: AgentState):
    """调用模型决策"""
    messages = state["messages"]
    response = llm_with_tools.invoke(messages)
    return {"messages": [response], "iterations": 1}

def should_continue(state) -> Literal["tools", "__end__"]:
    """判断是否需要调用工具"""
    last_message = state["messages"][-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return "__end__"

# 构建图
workflow = StateGraph(AgentState)
workflow.add_node("agent", call_model)
workflow.add_node("tools", tool_node)

workflow.add_edge(START, "agent")
workflow.add_conditional_edges("agent", should_continue, {
    "tools": "tools",
    "__end__": END
})
workflow.add_edge("tools", "agent")

app = workflow.compile()
