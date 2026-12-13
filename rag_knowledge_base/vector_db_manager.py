"""向量数据库管理器：负责 RAG 的写入流程（加载 -> 切分 -> 向量化 -> 存入 Milvus）。"""

import os
from typing import Dict, List, Optional, Tuple

from dotenv import load_dotenv
from langchain_community.embeddings import DashScopeEmbeddings
from langchain_core.documents import Document
from langchain_milvus import Milvus
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pymilvus import MilvusClient

from document_loader import DocumentLoader

load_dotenv()


class VectorDatabaseManager:
    """Milvus 连接、文档处理（加载 + 切分）与向量存储"""

    def __init__(
        self,
        milvus_host: Optional[str] = None,
        milvus_port: Optional[str] = None,
        collection_name: Optional[str] = None,
        embedding_model: Optional[str] = None,
        chunk_size: int = 500,
        chunk_overlap: int = 50,
    ):
        # 1. 配置参数
        self.milvus_host = milvus_host or os.getenv("MILVUS_HOST", "127.0.0.1")
        self.milvus_port = str(milvus_port or os.getenv("MILVUS_PORT", "19530"))
        self.collection_name = collection_name or os.getenv("COLLECTION_NAME", "agent_rag")
        self.embedding_model = embedding_model or os.getenv("EMBEDDING_MODEL", "text-embedding-v1")
        self.connection_args = {"host": self.milvus_host, "port": self.milvus_port}
        # 使用 COSINE 相似度：分数越大越相似，与 SIMILARITY_THRESHOLD 的语义一致
        self.index_params = {
            "index_type": "FLAT",
            "metric_type": "COSINE",
            "params": {},
        }

        # 2. 初始化嵌入模型（DashScope text-embedding-v1，1536 维）
        self._init_embeddings()

        # 3. 初始化文本切分器
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""],
        )

        self.document_loader = DocumentLoader()
        self._vectorstores: Dict[str, Milvus] = {}
        self._client: Optional[MilvusClient] = None

        # 4. 连接 Milvus（失败不阻塞进程，调用具体方法时再报错）
        self.connected = False
        self.connection_error = ""
        self._connect_to_milvus()

    def _init_embeddings(self) -> None:
        api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "未配置 DASHSCOPE_API_KEY，请先在 .env 中填写阿里云百炼 API Key"
            )
        self.embeddings = DashScopeEmbeddings(
            model=self.embedding_model,
            dashscope_api_key=api_key,
        )

    def _connect_to_milvus(self) -> None:
        try:
            self._client = MilvusClient(
                uri=f"http://{self.milvus_host}:{self.milvus_port}",
                timeout=3,
            )
            self._client.list_collections()
            self.connected = True
            self.connection_error = ""
        except Exception as exc:  # 连接失败属于外部依赖问题，这里统一转成可读提示
            self._client = None
            self.connected = False
            self.connection_error = (
                f"无法连接 Milvus {self.milvus_host}:{self.milvus_port}：{exc}。"
                "请先执行 docker-compose up -d 启动服务"
            )
            print(f"[警告] {self.connection_error}")

    def _ensure_connected(self) -> MilvusClient:
        if not self.connected:
            self._connect_to_milvus()
        if not self.connected or self._client is None:
            raise RuntimeError(self.connection_error)
        return self._client

    # ------------------------------------------------------------------
    # 文档处理：加载 -> 切分
    # ------------------------------------------------------------------
    def load_document(self, file_path: str) -> List[Document]:
        """加载单个文件，PDF 会按页返回多个 Document"""
        return self.document_loader.load(file_path)

    def split_documents(self, documents: List[Document]) -> List[Document]:
        """把长文档切分为小块"""
        return self.text_splitter.split_documents(documents)

    def process_file(self, file_path: str, collection_name: Optional[str] = None) -> bool:
        """处理单个文件：加载 -> 切分 -> 存入向量数据库"""
        documents = self.load_document(file_path)
        split_docs = self.split_documents(documents)
        if not split_docs:
            print(f"[提示] {file_path} 中没有可入库的文本内容")
            return False

        self.add_documents_to_db(split_docs, collection_name)
        return True

    # ------------------------------------------------------------------
    # 向量存储
    # ------------------------------------------------------------------
    def _get_vectorstore(self, collection_name: Optional[str] = None) -> Milvus:
        target = collection_name or self.collection_name
        if target not in self._vectorstores:
            self._ensure_connected()
            self._vectorstores[target] = Milvus(
                embedding_function=self.embeddings,
                collection_name=target,
                connection_args=self.connection_args,
                index_params=self.index_params,
            )
        return self._vectorstores[target]

    def add_documents_to_db(
        self,
        documents: List[Document],
        collection_name: Optional[str] = None,
    ) -> None:
        """将文档写入 Milvus：集合已存在则追加，否则新建"""
        target = collection_name or self.collection_name
        client = self._ensure_connected()

        if client.has_collection(target):
            vectorstore = self._get_vectorstore(target)
            vectorstore.add_documents(documents)
        else:
            vectorstore = Milvus.from_documents(
                documents=documents,
                embedding=self.embeddings,
                collection_name=target,
                connection_args=self.connection_args,
                index_params=self.index_params,
            )
        self._vectorstores[target] = vectorstore

    def search(
        self,
        query: str,
        k: int = 5,
        collection_name: Optional[str] = None,
    ) -> List[Tuple[Document, float]]:
        """相似度搜索，返回 [(文档, 相似度)]，COSINE 下分数越大越相似"""
        target = collection_name or self.collection_name
        client = self._ensure_connected()
        if not client.has_collection(target):
            return []

        results = self._get_vectorstore(target).similarity_search_with_score(query, k=k)
        return sorted(results, key=lambda item: item[1], reverse=True)

    # ------------------------------------------------------------------
    # 集合管理
    # ------------------------------------------------------------------
    def get_database_info(self, collection_name: Optional[str] = None) -> Dict[str, object]:
        target = collection_name or self.collection_name
        client = self._ensure_connected()

        exists = client.has_collection(target)
        row_count = 0
        if exists:
            stats = client.get_collection_stats(target)
            row_count = int(stats.get("row_count", 0))
        return {
            "collection_name": target,
            "exists": exists,
            "row_count": row_count,
            "milvus": f"{self.milvus_host}:{self.milvus_port}",
            "embedding_model": self.embedding_model,
            "llm_model": os.getenv("LLM_MODEL", "qwen-plus"),
        }

    def list_collections(self) -> List[str]:
        client = self._ensure_connected()
        return list(client.list_collections())

    def clear_collection(self, collection_name: Optional[str] = None) -> bool:
        """删除整个集合（不可恢复），集合不存在时返回 False"""
        target = collection_name or self.collection_name
        client = self._ensure_connected()
        if not client.has_collection(target):
            return False

        client.drop_collection(target)
        self._vectorstores.pop(target, None)
        return True
