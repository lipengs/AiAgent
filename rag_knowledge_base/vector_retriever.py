"""向量检索器：负责 RAG 的读取流程（相似度搜索 + 调用大模型生成回答）。"""

import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from dotenv import load_dotenv
from langchain_core.documents import Document
from openai import OpenAI

from vector_db_manager import VectorDatabaseManager

load_dotenv()

DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

SYSTEM_PROMPT = """你是一个智能助手。请基于提供的【参考资料】回答用户的问题。
要求：
1. 优先使用参考资料中的信息，不要编造资料中不存在的细节；
2. 如果参考资料为空或与问题无关，可以说明「知识库中未找到相关内容」，并谨慎使用通用知识回答；
3. 回答使用简体中文，条理清晰。"""


@dataclass
class AnswerResult:
    """RAG 问答结果"""

    answer: str
    source_documents: List[Document] = field(default_factory=list)
    scores: List[float] = field(default_factory=list)
    confidence: float = 0.0


class VectorRetriever:
    """检索 + 生成"""

    def __init__(
        self,
        db_manager: Optional[VectorDatabaseManager] = None,
        similarity_threshold: Optional[float] = None,
        llm_model: Optional[str] = None,
    ):
        self.db_manager = db_manager or VectorDatabaseManager()

        threshold = similarity_threshold
        if threshold is None:
            threshold = float(os.getenv("SIMILARITY_THRESHOLD", "0.5"))
        self.similarity_threshold = threshold
        self.llm_model = llm_model or os.getenv("LLM_MODEL", "qwen-plus")

        # 优先用 LLM_API_KEY / LLM_BASE_URL，未配置时回落到 DashScope
        api_key = (
            os.getenv("LLM_API_KEY", "").strip()
            or os.getenv("DASHSCOPE_API_KEY", "").strip()
        )
        if not api_key or api_key.startswith("sk-placeholder"):
            raise RuntimeError(
                "未配置可用的 DASHSCOPE_API_KEY 或 LLM_API_KEY，请先在 .env 中填写"
            )
        base_url = os.getenv("LLM_BASE_URL", "").strip() or DASHSCOPE_BASE_URL
        self.llm_client = OpenAI(api_key=api_key, base_url=base_url)

    # ------------------------------------------------------------------
    # 检索
    # ------------------------------------------------------------------
    def search_similar_content(
        self,
        query: str,
        collection_name: Optional[str] = None,
        k: int = 5,
    ) -> List[Tuple[Document, float]]:
        """搜索相似内容，并按相似度阈值过滤"""
        search_results = self.db_manager.search(
            query=query,
            k=k,
            collection_name=collection_name,
        )
        return [
            (doc, float(score))
            for doc, score in search_results
            if float(score) >= self.similarity_threshold
        ]

    # ------------------------------------------------------------------
    # 问答
    # ------------------------------------------------------------------
    def answer_question(
        self,
        question: str,
        collection_name: Optional[str] = None,
        k: int = 5,
    ) -> AnswerResult:
        """RAG 核心逻辑：检索 -> 构建上下文 -> LLM 生成"""
        relevant_docs = self.search_similar_content(
            query=question,
            collection_name=collection_name,
            k=k,
        )

        context_parts = [
            f"参考资料{i + 1}（来源：{doc.metadata.get('file_name', '未知')}）：\n{doc.page_content}"
            for i, (doc, _) in enumerate(relevant_docs)
        ]
        context = "\n\n".join(context_parts)

        answer = self._generate_answer_with_llm(question, context)
        scores = [score for _, score in relevant_docs]

        return AnswerResult(
            answer=answer,
            source_documents=[doc for doc, _ in relevant_docs],
            scores=scores,
            confidence=round(max(scores), 4) if scores else 0.0,
        )

    def _generate_answer_with_llm(self, question: str, context: str) -> str:
        """调用 DashScope 兼容模式接口（qwen-plus）生成回答"""
        response = self.llm_client.chat.completions.create(
            model=self.llm_model,
            temperature=0.3,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"问题：{question}\n\n【参考资料】：\n{context or '（无）'}",
                },
            ],
        )
        return response.choices[0].message.content or ""
