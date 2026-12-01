from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-small-zh-v1.5",   # 中文检索效果好，512 维
    encode_kwargs={"normalize_embeddings": True},
)
vs = Chroma(
    persist_directory=r"E:\pythonAll\20161201\chroma_db",
    embedding_function=embeddings,
    collection_name="medical_rag",
)

# 返回 (文档, 距离)，距离越小越相关
for doc, score in vs.similarity_search_with_score("高血压怎么治疗", k=3):
    print(f"[距离 {score:.4f}] {doc.page_content}")