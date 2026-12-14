"""文档加载器：把 PDF / TXT / Markdown / DOCX / CSV / Excel 统一转换为 LangChain Document。"""

from pathlib import Path
from typing import Callable, Dict, List

import docx2txt
import pandas as pd
from langchain_core.documents import Document
from pypdf import PdfReader


class DocumentLoader:
    """多格式文档加载，统一返回 Document 列表"""

    SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx", ".csv", ".xlsx", ".xls"}

    def load(self, file_path: str, file_name: str = "") -> List[Document]:
        """加载文档；file_name 用于覆盖元数据里展示的文件名（如上传时的原始文件名）"""
        path = Path(file_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"文件不存在: {path}")

        ext = path.suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"不支持的文件类型: {ext}，支持: {sorted(self.SUPPORTED_EXTENSIONS)}"
            )

        loaders: Dict[str, Callable[[Path], List[Document]]] = {
            ".pdf": self._load_pdf,
            ".txt": self._load_text,
            ".md": self._load_text,
            ".docx": self._load_docx,
            ".csv": self._load_csv,
            ".xlsx": self._load_excel,
            ".xls": self._load_excel,
        }
        documents = loaders[ext](path)

        for doc in documents:
            doc.metadata.setdefault("source", str(path.resolve()))
            doc.metadata.setdefault("file_name", path.name)
            if file_name:
                # 上传场景下临时文件名没有意义，统一替换成原始文件名
                doc.metadata["file_name"] = file_name
                doc.metadata["source"] = file_name

        return [doc for doc in documents if doc.page_content.strip()]

    @staticmethod
    def _load_pdf(path: Path) -> List[Document]:
        documents = []
        for page_number, page in enumerate(PdfReader(str(path)).pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                documents.append(Document(page_content=text, metadata={"page": page_number}))
        return documents

    @staticmethod
    def _load_text(path: Path) -> List[Document]:
        # 中文 txt 常见 utf-8 / gbk 两种编码，逐一尝试
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return [Document(page_content=path.read_text(encoding=encoding))]
            except UnicodeDecodeError:
                continue
        return [Document(page_content=path.read_bytes().decode("utf-8", errors="ignore"))]

    @staticmethod
    def _load_docx(path: Path) -> List[Document]:
        text = docx2txt.process(str(path)) or ""
        return [Document(page_content=text.strip())]

    @staticmethod
    def _load_csv(path: Path) -> List[Document]:
        frame = pd.read_csv(path, dtype=str).fillna("")
        return [DocumentLoader._frame_to_document(frame, "CSV")]

    @staticmethod
    def _load_excel(path: Path) -> List[Document]:
        sheets = pd.read_excel(path, sheet_name=None, dtype=str)
        documents = []
        for sheet_name, frame in sheets.items():
            frame = frame.fillna("")
            documents.append(DocumentLoader._frame_to_document(frame, f"工作表 {sheet_name}"))
        return documents

    @staticmethod
    def _frame_to_document(frame: pd.DataFrame, title: str) -> Document:
        """把表格逐行拼成「列名: 值」的文本，便于模型理解"""
        lines = [f"【{title}】共 {len(frame)} 行"]
        for index, row in frame.iterrows():
            row_text = "，".join(f"{column}: {row[column]}" for column in frame.columns)
            lines.append(f"第 {index + 1} 行：{row_text}")
        return Document(page_content="\n".join(lines))
