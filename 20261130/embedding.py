import os

from openai import OpenAI
from pinecone import Pinecone, ServerlessSpec

EMBED_MODEL = "text-embedding-3-small"
EMBED_DIM = 1536
INDEX_NAME = "my-rag-index"

pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
openai_client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

if not pc.has_index(INDEX_NAME):
    pc.create_index(
        name=INDEX_NAME,
        dimension=EMBED_DIM,
        metric="cosine",
        spec=ServerlessSpec(cloud="aws", region="us-east-1"),
    )

index = pc.Index(INDEX_NAME)


def embed(texts: list[str]) -> list[list[float]]:
    resp = openai_client.embeddings.create(model=EMBED_MODEL, input=texts)
    return [item.embedding for item in resp.data]


chunks = [
    ("doc1_chunk1", "阿司匹林是一种非甾体抗炎药，常用于解热镇痛和抗血小板聚集。"),
    ("doc1_chunk2", "阿司匹林的常见副作用包括胃肠道不适、出血风险增加和过敏反应。"),
]

vectors = embed([text for _, text in chunks])

index.upsert(
    vectors=[
        (chunk_id, vector, {"text": text})
        for (chunk_id, text), vector in zip(chunks, vectors)
    ]
)

question = "阿司匹林有什么副作用？"
query_vector = embed([question])[0]

results = index.query(vector=query_vector, top_k=2, include_metadata=True)

print(f"问题：{question}")
for match in results.matches:
    print(f"{match.score:.4f}  {match.metadata['text']}")
