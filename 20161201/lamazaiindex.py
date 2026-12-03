from llama_index.core import VectorStoreIndex, SimpleDirectoryReader
from llama_index.core.node_parser import SemanticSplitterNodeParser, SentenceSplitter
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.postprocessor.sbert_rerank import SentenceTransformerRerank

embed = HuggingFaceEmbedding(model_name="BAAI/bge-small-zh-v1.5")

# 对照组：句子分块 vs 语义分块，直接可 A/B
splitter = SentenceSplitter(chunk_size=512, chunk_overlap=0)
# splitter = SemanticSplitterNodeParser(buffer_size=1, breakpoint_percentile_threshold=95, embed_model=embed)

docs = SimpleDirectoryReader("./docs").load_data()
index = VectorStoreIndex.from_documents(docs, embed_model=embed, transformations=[splitter])
qe = index.as_query_engine(
    similarity_top_k=10,
    node_postprocessors=[SentenceTransformerRerank(model="BAAI/bge-reranker-base", top_n=3)],
)
print(qe.query("你的问题"))
