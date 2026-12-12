"""ReAct Agent 最小实现：先手写循环，再对照 LangGraph

适用问题需要「两步工具调用」：
    AAPL 股价多少？买 3 股一共多少钱？
    第 1 轮：查股价 -> 189.5
    第 2 轮：算总价 -> 568.5
    第 3 轮：给最终答案

运行：python 09_react_loop.py
"""
import ast
import operator as op
import os
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from typing_extensions import TypedDict

load_dotenv(Path(__file__).resolve().parents[1] / "langchain20261202" / ".env")

llm = ChatOpenAI(
    model="deepseek-chat",
    temperature=0,
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)


# ---------------------------------------------------------------------------
# 工具：一个查数据，一个做计算，故意设计成必须分两步
# ---------------------------------------------------------------------------
@tool
def get_stock_price(symbol: str) -> str:
    """查询股票当前价格（美元）。symbol 例如 AAPL、TSLA"""
    prices = {"AAPL": 189.5, "TSLA": 250.0}
    return str(prices.get(symbol.upper(), "未知股票"))


_BIN_OPS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.Pow: op.pow,
}
_UNARY_OPS = {ast.USub: op.neg, ast.UAdd: op.pos}


def _eval_node(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.BinOp):
        return _BIN_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.UnaryOp):
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    raise ValueError(f"不支持的表达式: {ast.dump(node)}")


@tool
def calculator(expression: str) -> str:
    """计算数学表达式，支持 + - * / **，例如：189.5 * 3"""
    value = _eval_node(ast.parse(expression, mode="eval").body)
    return f"{expression} = {value}"


TOOLS = {t.name: t for t in (get_stock_price, calculator)}
llm_with_tools = llm.bind_tools(list(TOOLS.values()))

SYSTEM_PROMPT = (
    "你是一个严谨的助手。需要数据或计算时必须调用工具，"
    "不要自己猜测数字。拿到结果后直接用中文给出最终答案。"
)
QUESTION = "AAPL 现在股价多少？我想买 3 股，一共要花多少钱？"


# ---------------------------------------------------------------------------
# 第 1 部分：不用任何框架，手写 ReAct 循环
# 只看这一部分就能明白：ReAct = 循环 + 模型决策 + 工具执行 + 历史累积
# ---------------------------------------------------------------------------
def run_react_by_hand(question: str, max_steps: int = 5) -> str:
    messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=question)]

    for step in range(1, max_steps + 1):
        print(f"\n----- 手写版 第 {step} 轮 -----")

        ai = llm_with_tools.invoke(messages)
        messages.append(ai)

        # Thought：模型这一步的想法（可能为空）
        if ai.content:
            print(f"[Thought] {ai.content}")

        # 没有 tool_calls，说明模型认为可以回答了，循环结束
        if not ai.tool_calls:
            print(f"[Answer ] {ai.content}")
            return ai.content

        # Action + Observation：执行每个工具，把结果塞回历史
        for call in ai.tool_calls:
            name, args = call["name"], call["args"]
            print(f"[Action ] {name}({args})")
            observation = str(TOOLS[name].invoke(args))
            print(f"[Observe] {observation}")
            messages.append(
                ToolMessage(content=observation, tool_call_id=call["id"], name=name)
            )

    return "达到最大轮次仍未得到答案"


# ---------------------------------------------------------------------------
# 第 2 部分：同样的逻辑，用 LangGraph 图实现
# 对照第 1 部分：agent 节点 = 调模型，tools 节点 = 执行工具，条件边 = 是否继续
# ---------------------------------------------------------------------------
class ReActState(TypedDict):
    messages: Annotated[list, add_messages]


def agent_node(state: ReActState):
    response = llm_with_tools.invoke(state["messages"])
    return {"messages": [response]}


def should_continue(state: ReActState) -> Literal["tools", "__end__"]:
    last = state["messages"][-1]
    return "tools" if getattr(last, "tool_calls", None) else "__end__"


graph = StateGraph(ReActState)
graph.add_node("agent", agent_node)
graph.add_node("tools", ToolNode(list(TOOLS.values())))
graph.add_edge(START, "agent")
graph.add_conditional_edges(
    "agent", should_continue, {"tools": "tools", "__end__": END}
)
graph.add_edge("tools", "agent")
app = graph.compile()


def run_react_with_graph(question: str) -> str:
    print("\n===== LangGraph 版：按节点打印每次状态更新 =====")
    initial = {
        "messages": [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=question),
        ]
    }
    for update in app.stream(initial, stream_mode="updates"):
        for node, data in update.items():
            msgs = data.get("messages", [])
            for m in msgs:
                calls = getattr(m, "tool_calls", None)
                if calls:
                    print(f"[{node}] 模型要求行动: {[c['name'] for c in calls]}")
                elif m.type == "tool":
                    print(f"[{node}] 观察结果: {m.content}")
                else:
                    print(f"[{node}] 模型回复: {m.content}")
    final = app.invoke(initial)
    return final["messages"][-1].content


if __name__ == "__main__":
    print("问题:", QUESTION)

    answer_1 = run_react_by_hand(QUESTION)

    answer_2 = run_react_with_graph(QUESTION)

    print("\n===== 两种实现结果对比 =====")
    print("手写版   :", answer_1)
    print("LangGraph:", answer_2)
