"""Flask 蓝图：提供 RAG 知识库的 REST API。

接口一览：
    POST /api/vector/upload_document   按服务器路径上传并处理文档
    POST /api/vector/upload_file       上传文件流（multipart/form-data）
    POST /api/vector/query             RAG 问答
    POST /api/vector/search            纯相似度搜索
    GET  /api/vector/collection_info   获取集合信息
    POST /api/vector/clear_collection  清空集合
"""

import os
import tempfile
from functools import wraps
from typing import Any, Callable, Optional, Tuple

from flask import Blueprint, Response, jsonify, request

from vector_db_manager import VectorDatabaseManager
from vector_retriever import VectorRetriever

vector_bp = Blueprint("vector", __name__, url_prefix="/api/vector")

_manager: Optional[VectorDatabaseManager] = None
_retriever: Optional[VectorRetriever] = None


def get_manager() -> VectorDatabaseManager:
    """懒加载管理器：缺少 API Key / Milvus 未启动时，不影响服务进程启动"""
    global _manager
    if _manager is None:
        _manager = VectorDatabaseManager()
    return _manager


def get_retriever() -> VectorRetriever:
    global _retriever
    if _retriever is None:
        _retriever = VectorRetriever(db_manager=get_manager())
    return _retriever


def _fail(message: str, status: int = 500) -> Tuple[Response, int]:
    return jsonify({"success": False, "error": message}), status


def api_errors(func: Callable[..., Any]) -> Callable[..., Any]:
    """统一异常处理：外部依赖不可用 -> 503，参数问题 -> 400，其余 -> 500"""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any):
        try:
            return func(*args, **kwargs)
        except RuntimeError as exc:
            return _fail(str(exc), 503)
        except (FileNotFoundError, ValueError) as exc:
            return _fail(str(exc), 400)
        except Exception as exc:
            return _fail(f"{type(exc).__name__}: {exc}", 500)

    return wrapper


def _payload() -> dict:
    return request.get_json(silent=True) or {}


def _collection_name(data: dict) -> Optional[str]:
    name = (data.get("collection_name") or "").strip()
    return name or None


def _source_payload(doc, score: float) -> dict:
    return {
        "content": doc.page_content,
        "score": round(float(score), 4),
        "source": doc.metadata.get("source", ""),
        "file_name": doc.metadata.get("file_name", ""),
        "page": doc.metadata.get("page"),
    }


@vector_bp.route("/upload_document", methods=["POST"])
@api_errors
def upload_document():
    """POST /api/vector/upload_document"""
    data = _payload()
    file_path = (data.get("file_path") or "").strip()
    if not file_path:
        return _fail("缺少参数 file_path", 400)
    if not os.path.isfile(file_path):
        return _fail(f"文件不存在: {file_path}", 400)

    collection_name = _collection_name(data)
    manager = get_manager()
    success = manager.process_file(file_path, collection_name)
    if not success:
        return _fail(f"文档没有可入库的文本内容: {file_path}", 400)

    return jsonify(
        {
            "success": True,
            "message": f"文档处理成功: {file_path}",
            "database_info": manager.get_database_info(collection_name),
        }
    )


@vector_bp.route("/upload_file", methods=["POST"])
@api_errors
def upload_file():
    """POST /api/vector/upload_file（表单字段 file，可选 collection_name）"""
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _fail("请通过表单字段 file 上传文件", 400)

    collection_name = (request.form.get("collection_name") or "").strip() or None
    suffix = os.path.splitext(upload.filename)[1]
    fd, temp_path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        upload.save(temp_path)
        manager = get_manager()
        success = manager.process_file(
            temp_path, collection_name, file_name=upload.filename
        )
        if not success:
            return _fail(f"文档没有可入库的文本内容: {upload.filename}", 400)
        info = manager.get_database_info(collection_name)
    finally:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass

    return jsonify(
        {
            "success": True,
            "message": f"文件上传并处理成功: {upload.filename}",
            "database_info": info,
        }
    )


@vector_bp.route("/query", methods=["POST"])
@api_errors
def query_documents():
    """POST /api/vector/query"""
    data = _payload()
    question = (data.get("question") or "").strip()
    if not question:
        return _fail("缺少参数 question", 400)

    collection_name = _collection_name(data)
    k = int(data.get("k", 5))
    result = get_retriever().answer_question(question, collection_name=collection_name, k=k)

    return jsonify(
        {
            "success": True,
            "question": question,
            "answer": result.answer,
            "confidence": result.confidence,
            "sources": [
                _source_payload(doc, score)
                for doc, score in zip(result.source_documents, result.scores)
            ],
        }
    )


@vector_bp.route("/search", methods=["POST"])
@api_errors
def search_documents():
    """POST /api/vector/search（只要相似度结果，不调用大模型）"""
    data = _payload()
    query = (data.get("query") or data.get("question") or "").strip()
    if not query:
        return _fail("缺少参数 query", 400)

    collection_name = _collection_name(data)
    k = int(data.get("k", 5))
    results = get_retriever().search_similar_content(
        query, collection_name=collection_name, k=k
    )

    return jsonify(
        {
            "success": True,
            "query": query,
            "count": len(results),
            "results": [_source_payload(doc, score) for doc, score in results],
        }
    )


@vector_bp.route("/collection_info", methods=["GET"])
@api_errors
def collection_info():
    """GET /api/vector/collection_info?collection_name=xxx"""
    collection_name = (request.args.get("collection_name") or "").strip() or None
    manager = get_manager()

    return jsonify(
        {
            "success": True,
            "database_info": manager.get_database_info(collection_name),
            "collections": manager.list_collections(),
        }
    )


@vector_bp.route("/clear_collection", methods=["POST"])
@api_errors
def clear_collection():
    """POST /api/vector/clear_collection"""
    data = _payload()
    collection_name = _collection_name(data)
    manager = get_manager()

    if not manager.clear_collection(collection_name):
        return _fail(f"集合不存在: {collection_name or manager.collection_name}", 404)

    return jsonify(
        {
            "success": True,
            "message": f"集合已清空: {collection_name or manager.collection_name}",
        }
    )
