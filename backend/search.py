"""
Semantic Scholar 搜索模块
支持按研究领域（关键词）或作者姓名搜索论文
"""
import asyncio
import httpx
from dataclasses import dataclass, field
from typing import Optional
from backend.config import config


@dataclass
class PaperInfo:
    """论文基本信息"""
    paper_id: str
    title: str
    abstract: str = ""
    authors: list[str] = field(default_factory=list)
    year: int = 0
    citation_count: int = 0
    url: str = ""
    venue: str = ""
    pdf_url: str = ""
    arxiv_id: str = ""


@dataclass
class AuthorCandidate:
    """作者消歧候选信息"""
    author_id: str
    name: str
    affiliation: str = ""
    paper_count: int = 0
    citation_count: int = 0
    h_index: int = 0
    top_fields: list[str] = field(default_factory=list)
    source: str = ""  # OpenAlex / Semantic Scholar


async def _request_with_retry(
    url: str,
    params: dict,
    max_retries: int = 3,
    timeout: int = 30,
) -> dict:
    """带重试和速率限制处理的 HTTP GET 请求"""
    for attempt in range(max_retries):
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, params=params)
            if resp.status_code == 429:
                wait = (attempt + 1) * 3  # 3s, 6s, 9s 指数退避
                await asyncio.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
    resp.raise_for_status()  # 最后一次重试仍失败则抛出异常


class SemanticScholarSearch:
    """Semantic Scholar API 封装"""

    BASE_URL = config.SEMANTIC_SCHOLAR_API

    # 请求字段：获取论文的详细信息
    PAPER_FIELDS = (
        "paperId,title,abstract,authors,year,citationCount,"
        "url,venue,journal,externalIds,openAccessPdf,publicationTypes"
    )

    @staticmethod
    async def search_by_title(query: str, limit: int = 10) -> list[PaperInfo]:
        """按标题搜索"""
        url = f"{SemanticScholarSearch.BASE_URL}/paper/search"
        params = {"query": query, "limit": min(limit, 20), "fields": SemanticScholarSearch.PAPER_FIELDS}
        data = await _request_with_retry(url, params)
        return SemanticScholarSearch._parse_papers(data.get("data", []))

    @staticmethod
    async def search_by_keyword(
        query: str,
        limit: int = 30,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[PaperInfo]:
        """按关键词/研究领域搜索论文"""
        url = f"{SemanticScholarSearch.BASE_URL}/paper/search"
        params: dict = {
            "query": query,
            "limit": min(limit, config.MAX_PAPERS_PER_SEARCH),
            "fields": SemanticScholarSearch.PAPER_FIELDS,
            "sort": "citationCount:desc",  # 按引用量排序
        }
        if year_from:
            params["year"] = f"{year_from}-{year_to or ''}"

        data = await _request_with_retry(url, params)
        return SemanticScholarSearch._parse_papers(data.get("data", []))

    @staticmethod
    async def search_by_author(
        author_name: str,
        limit: int = 30,
        author_id: Optional[str] = None,
    ) -> list[PaperInfo]:
        """按作者姓名搜索论文（支持直接用 author_id 精确搜索）"""
        if author_id:
            # 直接用 author_id 搜索论文
            papers_url = f"{SemanticScholarSearch.BASE_URL}/author/{author_id}/papers"
            papers_data = await _request_with_retry(
                papers_url,
                {
                    "limit": min(limit, config.MAX_PAPERS_PER_SEARCH),
                    "fields": SemanticScholarSearch.PAPER_FIELDS,
                },
            )
            return SemanticScholarSearch._parse_papers(papers_data.get("data", []))

        # 旧逻辑：先搜作者再搜论文
        # 第一步：搜索作者 ID
        author_url = f"{SemanticScholarSearch.BASE_URL}/author/search"
        author_data = await _request_with_retry(author_url, {"query": author_name, "limit": 3})

        authors = author_data.get("data", [])
        if not authors:
            return []

        # 第二步：获取排名最高的作者的论文
        author_id = authors[0]["authorId"]
        papers_url = f"{SemanticScholarSearch.BASE_URL}/author/{author_id}/papers"
        papers_data = await _request_with_retry(
            papers_url,
            {
                "limit": min(limit, config.MAX_PAPERS_PER_SEARCH),
                "fields": SemanticScholarSearch.PAPER_FIELDS,
            },
        )

        return SemanticScholarSearch._parse_papers(papers_data.get("data", []))

    @staticmethod
    async def search_authors_by_name(
        author_name: str,
        limit: int = 10,
    ) -> list[AuthorCandidate]:
        """按姓名搜索作者候选列表（用于消歧）"""
        author_url = f"{SemanticScholarSearch.BASE_URL}/author/search"
        author_data = await _request_with_retry(
            author_url,
            params={"query": author_name, "limit": limit},
        )

        candidates = []
        for a in author_data.get("data", []):
            # 提取机构
            affiliation = ""
            if a.get("affiliations"):
                affiliation = a["affiliations"][-1]  # 最近一个机构

            # 提取研究领域
            papers_data = a.get("papers", []) or []
            top_fields = list({p.get("title", "")[:50] for p in papers_data[:3]})

            candidates.append(AuthorCandidate(
                author_id=str(a.get("authorId", "")),
                name=a.get("name", author_name),
                affiliation=affiliation,
                paper_count=a.get("paperCount", 0) or 0,
                citation_count=a.get("citationCount", 0) or 0,
                h_index=a.get("hIndex", 0) or 0,
                top_fields=top_fields,
                source="Semantic Scholar",
            ))
        return candidates

    @staticmethod
    def _parse_papers(raw_papers: list[dict]) -> list[PaperInfo]:
        """解析 API 返回的原始论文数据"""
        papers = []
        for p in raw_papers:
            # 解析作者名
            author_names = [a.get("name", "") for a in p.get("authors", [])]

            # 提取 PDF URL
            pdf_url = ""
            open_access = p.get("openAccessPdf")
            if open_access and open_access.get("url"):
                pdf_url = open_access["url"]

            # 提取 arXiv ID
            arxiv_id = ""
            external_ids = p.get("externalIds", {}) or {}
            arxiv_id = external_ids.get("ArXiv", "")

            # 构建 URL
            paper_url = p.get("url", "")
            if not paper_url and arxiv_id:
                paper_url = f"https://arxiv.org/abs/{arxiv_id}"

            # 会议/期刊名
            venue = ""
            journal = p.get("journal", {}) or {}
            if journal.get("name"):
                venue = journal["name"]
            elif p.get("venue"):
                venue = p.get("venue", "")

            papers.append(
                PaperInfo(
                    paper_id=p.get("paperId", ""),
                    title=p.get("title", ""),
                    abstract=p.get("abstract", "") or "",
                    authors=author_names,
                    year=p.get("year", 0) or 0,
                    citation_count=p.get("citationCount", 0) or 0,
                    url=paper_url,
                    venue=venue,
                    pdf_url=pdf_url,
                    arxiv_id=arxiv_id,
                )
            )
        return papers
