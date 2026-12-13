"""独立问答脚本：在命令行完成一次 RAG 查询。

使用前修改下面的 QUESTION，然后运行：python query_system.py
"""

from vector_retriever import VectorRetriever

QUESTION = "高血压怎么治疗？"
COLLECTION_NAME = None  # None 表示使用 .env 中的 COLLECTION_NAME
TOP_K = 5


def main() -> None:
    retriever = VectorRetriever()

    result = retriever.answer_question(
        QUESTION,
        collection_name=COLLECTION_NAME,
        k=TOP_K,
    )

    print(f"问题：{QUESTION}\n")
    print(f"回答：{result.answer}\n")
    print(f"置信度：{result.confidence:.4f}")
    if result.source_documents:
        print("参考来源：")
        for i, (doc, score) in enumerate(
            zip(result.source_documents, result.scores), start=1
        ):
            preview = doc.page_content[:60].replace("\n", " ")
            print(f"  [{i}] 相似度 {score:.4f}  {preview}...")


if __name__ == "__main__":
    main()
