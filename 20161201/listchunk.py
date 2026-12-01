import chromadb

client = chromadb.PersistentClient(path=r"E:\pythonAll\20161201\chroma_db")
col = client.get_collection("medical_rag")

print("总块数:", col.count())

# 分页读取全部块
data = col.get(limit=10, offset=0, include=["documents", "metadatas"])
for i, (doc, meta) in enumerate(zip(data["documents"], data["metadatas"])):
    print(f"---- 第 {i+1} 块 ----")
    print(doc)
    print("metadata:", meta)