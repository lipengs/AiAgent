# 假设我们用一个常见的 Embedding 模型 (如 OpenAI 或 HuggingFace)
from sentence_transformers import SentenceTransformer
import numpy as np


# model = SentenceTransformer('all-MiniLM-L6-v2')

# # 我们的数据
# texts = ["我想买个手机", "苹果新款多少钱", "今天天气不错"]

# # 变成向量 (Embeddings)
# vectors = model.encode(texts)

# print(f"这句话：'{texts[0]}'")
# # 打印前5个数字看看，其实后面还有几百个，代表它的精确坐标
# print(f"变成了坐标：{vectors[0][:5]} ...") 

# # 结果示意：
# # 这句话：'我想买个手机'
# # 变成了坐标：[-0.023, 0.542, -0.112, 0.004, 0.887] ...



# 假设这是数据库里的两句话的坐标
vec_phone = np.array([0.9, 0.1]) # "苹果手机"
vec_weather = np.array([0.1, 0.9]) # "今天下雨"

# 用户的查询
query = "我想买个新iPhone"
vec_query = np.array([0.88, 0.12]) # 它的坐标跟 "苹果手机" 很像

# 这里的“点乘”就是那把尺子（简化版余弦相似度）
score_phone = np.dot(vec_query, vec_phone)
score_weather = np.dot(vec_query, vec_weather)

print(f"跟'手机'的相似度: {score_phone:.2f}")   # 结果很高，比如 0.85
print(f"跟'天气'的相似度: {score_weather:.2f}") # 结果很低，比如 0.15

# 结论：数据库应该返回 "苹果手机" 这条数据