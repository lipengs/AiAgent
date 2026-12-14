"""向量数据库管理器：负责 RAG 的写入流程（加载 -> 切分 -> 向量化 -> 存入 Chroma）。"""

import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import chromadb
from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from document_loader import DocumentLoader

load_dotenv()


class VectorDatabaseManager:
    """Chroma 本地库连接、文档处理（加载 + 切分）与向量存储"""

    def __init__(
        self,
        persist_directory: Optional[str] = None,
        collection_name: Optional[str] = None,
        embedding_model: Optional[str] = None,
        chunk_size: int = 500,
        chunk_overlap: int = 50,
    ):
        # 1. 配置参数：默认把数据落在项目目录下的 chroma_db/
        default_dir = Path(__file__).with_name("chroma_db")
        self.persist_directory = str(
            Path(persist_directory or os.getenv("CHROMA_DIR") or default_dir).resolve()
        )
        self.collection_name = collection_name or os.getenv("COLLECTION_NAME", "agent_rag")
        self.embedding_model = embedding_model or os.getenv(
            "EMBEDDING_MODEL", "text-embedding-v1"
        )

        # 2. 初始化嵌入模型（云embedding需要 Key，无 Key 时自动回退本地模型）
        self._init_embeddings()

        # 3. 初始化文本切分器
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""],
        )

        self.document_loader = DocumentLoader()
        self._vectorstores: Dict[str, Chroma] = {}
        self._client: Optional[chromadb.ClientAPI] = None

        # 4. 初始化 Chroma（失败不阻塞进程，调用具体方法时再报错）
        self.connected = False
        self.connection_error = ""
        self._connect_to_chroma()

    def _init_embeddings(self) -> None:
        api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
        provider = os.getenv("EMBEDDING_PROVIDER", "").strip().lower()
        use_local = provider == "local" or not api_key or api_key.startswith("sk-placeholder")

        if use_local:
            # 本地嵌入：BAAI/bge-small-zh-v1.5（中文小模型，512 维，无需联网）
            from langchain_huggingface import HuggingFaceEmbeddings

            self.embedding_model = os.getenv("LOCAL_EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
            self.embeddings = HuggingFaceEmbeddings(
                model_name=self.embedding_model,
                model_kwargs={"local_files_only": True},
                encode_kwargs={"normalize_embeddings": True},
            )
            return

        from langchain_community.embeddings import DashScopeEmbeddings

        self.embeddings = DashScopeEmbeddings(
            model=self.embedding_model,
            dashscope_api_key=api_key,
        )

    def _connect_to_chroma(self) -> None:
        try:
            Path(self.persist_directory).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=self.persist_directory)
            self._client.list_collections()
            self.connected = True
            self.connection_error = ""
        except Exception as exc:  # 本地库初始化失败，统一转成可读提示
            self._client = None
            self.connected = False
            self.connection_error = (
                f"无法初始化 Chroma 本地库 {self.persist_directory}：{exc}"
            )
            print(f"[警告] {self.connection_error}")

    def _ensure_connected(self) -> chromadb.ClientAPI:
        if not self.connected:
            self._connect_to_chroma()
        if not self.connected or self._client is None:
            raise RuntimeError(self.connection_error)
        return self._client

    def _collection_names(self) -> List[str]:
        client = self._ensure_connected()
        return [getattr(item, "name", str(item)) for item in client.list_collections()]

    # ------------------------------------------------------------------
    # 文档处理：加载 -> 切分
    # ------------------------------------------------------------------
    def load_document(self, file_path: str, file_name: str = "") -> List[Document]:
        """加载单个文件，PDF 会按页返回多个 Document"""
        return self.document_loader.load(file_path, file_name=file_name)

    def split_documents(self, documents: List[Document]) -> List[Document]:
        """把长文档切分为小块"""
        return self.text_splitter.split_documents(documents)

    def process_file(
        self,
        file_path: str,
        collection_name: Optional[str] = None,
        file_name: str = "",
    ) -> bool:
        """处理单个文件：加载 -> 切分 -> 存入向量数据库"""
        documents = self.load_document(file_path, file_name=file_name)
        split_docs = self.split_documents(documents)
        if not split_docs:
            print(f"[提示] {file_path} 中没有可入库的文本内容")
            return False

        self.add_documents_to_db(split_docs, collection_name)
        return True

    # ------------------------------------------------------------------
    # 向量存储
    # ------------------------------------------------------------------
    def _get_vectorstore(self, collection_name: Optional[str] = None) -> Chroma:
        target = collection_name or self.collection_name
        if target not in self._vectorstores:
            client = self._ensure_connected()
            kwargs = {}
            if target not in self._collection_names():
                # 新集合统一用 cosine，和 SIMILARITY_THRESHOLD 的语义保持一致
                kwargs["collection_metadata"] = {"hnsw:space": "cosine"}
            self._vectorstores[target] = Chroma(
                client=client,
                collection_name=target,
                embedding_function=self.embeddings,
                **kwargs,
            )
        return self._vectorstores[target]

    def add_documents_to_db(
        self,
        documents: List[Document],
        collection_name: Optional[str] = None,
    ) -> None:
        """将文档写入 Chroma：集合不存在时自动创建"""
        vectorstore = self._get_vectorstore(collection_name)
        vectorstore.add_documents(documents)

    def search(
        self,
        query: str,
        k: int = 5,
        collection_name: Optional[str] = None,
    ) -> List[Tuple[Document, float]]:
        """相似度搜索，返回 [(文档, 相似度)]；Chroma 返回距离，这里转成相似度（越大越相似）"""
        target = collection_name or self.collection_name
        if target not in self._collection_names():
            return []

        results = self._get_vectorstore(target).similarity_search_with_score(query, k=k)
        converted = [(doc, 1.0 - float(distance)) for doc, distance in results]
        return sorted(converted, key=lambda item: item[1], reverse=True)

    # ------------------------------------------------------------------
    # 集合管理
    # ------------------------------------------------------------------
    def get_database_info(self, collection_name: Optional[str] = None) -> Dict[str, object]:
        target = collection_name or self.collection_name
        client = self._ensure_connected()

        names = self._collection_names()
        exists = target in names
        row_count = 0
        if exists:
            row_count = int(client.get_collection(target).count())
        return {
            "collection_name": target,
            "exists": exists,
            "row_count": row_count,
            "backend": "Chroma",
            "persist_directory": self.persist_directory,
            "embedding_model": self.embedding_model,
            "llm_model": os.getenv("LLM_MODEL", "qwen-plus"),
        }

    def list_collections(self) -> List[str]:
        return self._collection_names()

    def clear_collection(self, collection_name: Optional[str] = None) -> bool:
        """删除整个集合（不可恢复），集合不存在时返回 False"""
        target = collection_name or self.collection_name
        client = self._ensure_connected()
        if target not in self._collection_names():
            return False

        client.delete_collection(target)
        self._vectorstores.pop(target, None)
        return True
