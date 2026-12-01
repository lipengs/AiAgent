import os

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma

# 以脚本所在目录为基准，避免受运行目录影响
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 1. 读取文档
with open(os.path.join(BASE_DIR, "medical_docs.txt"), "r", encoding="utf-8") as f:
    document = f.read()

# 2. 分块
# text_splitter = RecursiveCharacterTextSplitter(
#     chunk_size=200,
#     chunk_overlap=50,
#     separators=["\n\n", "\n", "。", "！", "？", "，"],
# )
# chunks = text_splitter.split_text(document)

# 2. 分块：每条【疾病】（空行分隔）单独成块，保证标题和正文不被拆开
chunks = [block.strip() for block in document.split("\n\n") if block.strip()]

# 3. 本地 embedding 模型（bge-small-zh-v1.5，中文检索效果好，512 维）
embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-small-zh-v1.5",
    encode_kwargs={"normalize_embeddings": True},
)

# 4. 写入本地 Chroma（自动持久化到 ./chroma_db）
vectorstore = Chroma.from_texts(
    texts=chunks,
    embedding=embeddings,
    persist_directory=os.path.join(BASE_DIR, "chroma_db"),
    collection_name="medical_rag",
)

print(f"成功索引了 {len(chunks)} 个文本块！")
print(f"当前库内条数: {vectorstore._collection.count()}")