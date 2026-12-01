import os

import chromadb

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "chroma_db")

client = chromadb.PersistentClient(path=DB_DIR)
col = client.get_collection("medical_rag")

print("总块数:", col.count())

# 分页读取全部块
data = col.get(limit=10, offset=0, include=["documents", "metadatas"])
for i, (doc, meta) in enumerate(zip(data["documents"], data["metadatas"])):
    print(f"---- 第 {i+1} 块 ----")
    print(doc)
    print("metadata:", meta)