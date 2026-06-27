"""
论文内容抓取模块
优先获取 PDF 全文，解析失败则回退到摘要
"""
import httpx
import io
import re
from typing import Optional
from backend.search import PaperInfo


class PaperFetcher:
    """论文内容获取器"""

    @staticmethod
    async def fetch_paper_content(paper: PaperInfo) -> dict:
        """
        获取论文内容，返回 {"full_text": ..., "source": "pdf"|"abstract"|"arxiv_abstract"}
        """
        content = {"full_text": "", "source": "abstract"}

        # 策略1: 尝试从 arXiv 获取全文
        if paper.arxiv_id:
            full_text = await PaperFetcher._fetch_arxiv_full_text(paper.arxiv_id)
            if full_text:
                content["full_text"] = full_text
                content["source"] = "pdf"
                return content

        # 策略2: 尝试从 openAccessPdf URL 获取
        if paper.pdf_url:
            full_text = await PaperFetcher._fetch_pdf_text(paper.pdf_url)
            if full_text:
                content["full_text"] = full_text
                content["source"] = "pdf"
                return content

        # 策略3: 从 arXiv 获取摘要作为备选
        if paper.arxiv_id:
            arxiv_abstract = await PaperFetcher._fetch_arxiv_abstract(paper.arxiv_id)
            if arxiv_abstract:
                content["full_text"] = arxiv_abstract
                content["source"] = "arxiv_abstract"
                return content

        # 策略4: 回退到 Semantic Scholar 提供的摘要
        if paper.abstract:
            content["full_text"] = paper.abstract
            content["source"] = "abstract"

        return content

    @staticmethod
    async def _fetch_arxiv_full_text(arxiv_id: str) -> Optional[str]:
        """
        通过 arXiv API 下载 PDF 并提取文本
        使用 PyMuPDF (fitz) 解析 PDF
        """
        try:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
            return await PaperFetcher._fetch_pdf_text(pdf_url)
        except Exception:
            return None

    @staticmethod
    async def _fetch_pdf_text(pdf_url: str) -> Optional[str]:
        """下载 PDF 并提取文本内容"""
        try:
            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
                resp = await client.get(pdf_url)
                resp.raise_for_status()

            # 使用 PyMuPDF 解析 PDF
            import fitz  # PyMuPDF

            pdf_stream = io.BytesIO(resp.content)
            doc = fitz.open(stream=pdf_stream, filetype="pdf")

            full_text_parts = []
            for page in doc:
                text = page.get_text()
                if text.strip():
                    full_text_parts.append(text)

            doc.close()

            full_text = "\n".join(full_text_parts)
            # 截断过长的文本（DeepSeek 上下文限制）
            if len(full_text) > 12000:
                full_text = full_text[:12000] + "\n...[文本过长已截断]"

            return full_text if full_text.strip() else None

        except Exception:
            return None

    @staticmethod
    async def _fetch_arxiv_abstract(arxiv_id: str) -> Optional[str]:
        """通过 arXiv API 获取论文摘要"""
        try:
            api_url = f"https://export.arxiv.org/api/query?id_list={arxiv_id}&max_results=1"
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(api_url)
                resp.raise_for_status()

            text = resp.text
            # 提取 <summary> 标签内容
            match = re.search(r"<summary>(.*?)</summary>", text, re.DOTALL)
            if match:
                summary = match.group(1).strip()
                # 清理 HTML 标签
                summary = re.sub(r"<[^>]+>", "", summary)
                return summary
            return None
        except Exception:
            return None
