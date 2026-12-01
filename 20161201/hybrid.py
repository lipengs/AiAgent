import os

import jieba
from rank_bm25 import BM25Okapi

from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "chroma_db")
COLLECTION = "medical_rag"

# ============ 准备：读取原始文本块（必须和建库时的切分方式一致）============
with open(os.path.join(BASE_DIR, "medical_docs.txt"), "r", encoding="utf-8") as f:
    document = f.read()
chunks = [b.strip() for b in document.split("\n\n") if b.strip()]
content_to_idx = {c: i for i, c in enumerate(chunks)}  # 用内容反查下标


# ============ 第 1 路：BM25 关键词检索 ============
# 中文没有空格，必须先用 jieba 分词再喂给 BM25
tokenized_corpus = [jieba.lcut(c) for c in chunks]
bm25 = BM25Okapi(tokenized_corpus)


def bm25_search(query: str, top_k: int = 5):
    scores = bm25.get_scores(jieba.lcut(query))
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    return [(i, scores[i]) for i in ranked[:top_k] if scores[i] > 0]

phone = '''12345646'''

# ============ 第 2 路：向量语义检索 ============
embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-small-zh-v1.5",
    encode_kwargs={"normalize_embeddings": True},
)
vs = Chroma(
    persist_directory=DB_DIR,
    embedding_function=embeddings,
    collection_name=COLLECTION,
)


def vector_search(query: str, top_k: int = 5):
    docs = vs.similarity_search(query, k=top_k)
    result = []
    for d in docs:
        idx = content_to_idx.get(d.page_content)
        if idx is not None:  # 找不到说明分块和建库不一致，跳过
            result.append((idx, None))
    return result


# ============ 融合：RRF（Reciprocal Rank Fusion 倒数排名融合）============
# 只看“排名”，不比较两路分数尺度（BM25 和向量距离没法直接相加）
def rrf_fuse(rankings, weights=None, k: int = 60):
    if weights is None:
        weights = [1.0] * len(rankings)
    scores = {}
    for ranking, w in zip(rankings, weights):
        for rank, (idx, _) in enumerate(ranking, start=1):
            scores[idx] = scores.get(idx, 0.0) + w / (k + rank)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


def hybrid_search(query: str, top_k: int = 3):
    bm25_rank = bm25_search(query, top_k=top_k * 2)
    vector_rank = vector_search(query, top_k=top_k * 2)
    # 想偏向某一路就改 weights，比如 [0.3, 0.7] 更偏语义
    fused = rrf_fuse([bm25_rank, vector_rank], weights=[0.5, 0.5])
    return [(chunks[idx], score) for idx, score in fused[:top_k]]


if __name__ == "__main__":
    query = "高血压怎么治疗"

    print("===== BM25（关键词）=====")
    for idx, s in bm25_search(query, 3):
        print(f"[{s:.3f}] {chunks[idx][:50]}")

    print("\n===== 向量（语义）=====")
    for idx, _ in vector_search(query, 3):
        print(f"  {chunks[idx][:50]}")

    print("\n===== 混合检索（RRF 融合）=====")
    for text, score in hybrid_search(query, 3):
        print(f"[RRF {score:.5f}] {text[:60].replace(chr(10), ' ')}")
