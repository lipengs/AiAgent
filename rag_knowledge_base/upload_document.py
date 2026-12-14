"""独立上传脚本：把本地文档写入 Milvus。

使用前修改下面的 FILE_PATH，然后运行：python upload_document.py
"""

from vector_db_manager import VectorDatabaseManager

# 要入库的文档路径，支持 pdf / txt / md / docx / csv / xlsx
FILE_PATH = r"E:\20261128study\AiAgent\20161201\medical_docs.txt"
# 目标集合，None 表示使用 .env 中的 COLLECTION_NAME
COLLECTION_NAME = None


def main() -> None:
    manager = VectorDatabaseManager()

    print(f"正在处理文件：{FILE_PATH}")
    success = manager.process_file(FILE_PATH, COLLECTION_NAME)
    if not success:
        print("处理失败：文件中没有可入库的文本内容")
        return

    info = manager.get_database_info(COLLECTION_NAME)
    print("文档处理成功")
    print(f"  集合：{info['collection_name']}")
    print(f"  向量条数：{info['row_count']}")
    print(f"  存储：{info['backend']}（{info['persist_directory']}）")
    print(f"  嵌入模型：{info['embedding_model']}")


if __name__ == "__main__":
    main()
