"""
OpenAlex 搜索模块 - 免费、稳定、覆盖全学科的开放学术数据库
API 文档: https://docs.openalex.org/
支持分页获取最多2000篇论文
"""
import asyncio
import httpx
import re
from typing import Optional
from backend.search import PaperInfo, AuthorCandidate


class OpenAlexSearch:
    """OpenAlex API 封装 - 无需 API Key，10次/秒"""

    BASE_URL = "https://api.openalex.org"
    PER_PAGE = 200  # OpenAlex 单次最大 per_page

    @staticmethod
    async def search_by_title(query: str, limit: int = 10) -> list[PaperInfo]:
        """按标题精确搜索"""
        from urllib.parse import quote
        params: dict = {
            "filter": f"title.search:{quote(query)}",
            "per_page": min(limit, 50),
            "sort": "cited_by_count:desc",
        }
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{OpenAlexSearch.BASE_URL}/works", params=params)
            resp.raise_for_status()
        return OpenAlexSearch._parse_works(resp.json().get("results", []))

    @staticmethod
    async def search_by_keyword(
        query: str,
        limit: int = 30,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[PaperInfo]:
        """按关键词搜索（支持分页获取大量结果）"""
        all_works = []
        pages_needed = min((limit + OpenAlexSearch.PER_PAGE - 1) // OpenAlexSearch.PER_PAGE, 10)

        for page in range(1, pages_needed + 1):
            per_page = min(OpenAlexSearch.PER_PAGE, limit - len(all_works))
            params: dict = {
                "search": query,
                "per_page": per_page,
                "page": page,
                "sort": "cited_by_count:desc",
            }
            filter_parts = []
            if year_from:
                filter_parts.append(f"from_publication_date:{year_from}-01-01")
            if year_to:
                filter_parts.append(f"to_publication_date:{year_to}-12-31")
            if filter_parts:
                params["filter"] = ",".join(filter_parts)

            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.get(f"{OpenAlexSearch.BASE_URL}/works", params=params)
                    resp.raise_for_status()
                    data = resp.json()

                works = data.get("results", [])
                all_works.extend(works)

                if len(works) < per_page or len(all_works) >= limit:
                    break
                # API 速率限制：每秒最多10次，稳妥起见间隔0.15s
                await asyncio.sleep(0.15)
            except Exception:
                break

        return OpenAlexSearch._parse_works(all_works[:limit])

    @staticmethod
    async def search_by_author(
        author_name: str,
        limit: int = 30,
        author_id: Optional[str] = None,
    ) -> list[PaperInfo]:
        """按作者搜索（支持 author_id 精确搜索）"""
        if author_id:
            return await OpenAlexSearch._fetch_works_by_author_id(author_id, limit)

        # 搜索作者 ID
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{OpenAlexSearch.BASE_URL}/authors",
                params={"search": author_name, "per_page": 3},
            )
            resp.raise_for_status()
            author_data = resp.json()

        authors_list = author_data.get("results", [])
        if not authors_list:
            return []

        return await OpenAlexSearch._fetch_works_by_author_id(
            authors_list[0]["id"], limit
        )

    @staticmethod
    async def _fetch_works_by_author_id(author_id: str, limit: int) -> list[PaperInfo]:
        """通过作者 ID 分页获取论文"""
        all_works = []
        pages_needed = min((limit + OpenAlexSearch.PER_PAGE - 1) // OpenAlexSearch.PER_PAGE, 10)

        for page in range(1, pages_needed + 1):
            per_page = min(OpenAlexSearch.PER_PAGE, limit - len(all_works))
            params = {
                "filter": f"author.id:{author_id}",
                "per_page": per_page,
                "page": page,
                "sort": "cited_by_count:desc",
            }
            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.get(f"{OpenAlexSearch.BASE_URL}/works", params=params)
                    resp.raise_for_status()
                    data = resp.json()
                works = data.get("results", [])
                all_works.extend(works)
                if len(works) < per_page or len(all_works) >= limit:
                    break
                await asyncio.sleep(0.15)
            except Exception:
                break

        return OpenAlexSearch._parse_works(all_works[:limit])

    @staticmethod
    async def search_authors(author_name: str, limit: int = 10) -> list[AuthorCandidate]:
        """按姓名搜索作者候选列表（消歧专用，含名称匹配过滤）"""
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{OpenAlexSearch.BASE_URL}/authors",
                params={"search": author_name, "per_page": min(limit * 3, 200)},  # OpenAlex 最大 200
            )
            resp.raise_for_status()
            data = resp.json()

        # 名称匹配评分：按搜索词分词，算候选名命中率
        query_tokens = set(author_name.lower().split())

        candidates = []
        for a in data.get("results", []):
            display_name = a.get("display_name", "")
            name_lower = display_name.lower()

            # 过虑：至少有一个搜索词出现在名字中
            matched_tokens = [t for t in query_tokens if t in name_lower]
            if not matched_tokens:
                continue

            # 得分：命中词数越多越好，完全匹配加权
            match_score = len(matched_tokens) / len(query_tokens)
            if name_lower == author_name.lower():
                match_score += 10  # 精确匹配大幅加权

            # 机构（OpenAlex 用复数 last_known_institutions）
            affiliation = ""
            insts = a.get("last_known_institutions", []) or []
            if insts:
                affiliation = insts[0].get("display_name", "")

            # 研究领域
            topics = []
            for t in (a.get("topics", []) or [])[:3]:
                topic_name = (t.get("display_name", "") or
                              t.get("subfield", {}).get("display_name", "") or
                              t.get("field", {}).get("display_name", ""))
                if topic_name:
                    topics.append(topic_name)

            candidates.append((match_score, AuthorCandidate(
                author_id=a.get("id", ""),
                name=display_name,
                affiliation=affiliation,
                paper_count=a.get("works_count", 0) or 0,
                citation_count=a.get("cited_by_count", 0) or 0,
                h_index=a.get("h_index", 0) or 0 if "h_index" in a else 0,
                top_fields=topics,
                source="OpenAlex",
            )))

        # 按匹配得分降序，再按引用量降序
        candidates.sort(key=lambda x: (x[0], x[1].citation_count), reverse=True)
        return [c for _, c in candidates[:limit]]

    @staticmethod
    def _parse_works(works: list[dict]) -> list[PaperInfo]:
        papers = []
        for w in works:
            authors = [
                a.get("author", {}).get("display_name", "")
                for a in w.get("authorships", [])
            ]
            authors = [a for a in authors if a]

            abstract = ""
            inv_idx = w.get("abstract_inverted_index")
            if inv_idx:
                word_positions = []
                for word, positions in inv_idx.items():
                    for pos in positions:
                        word_positions.append((pos, word))
                word_positions.sort(key=lambda x: x[0])
                abstract = " ".join(w for _, w in word_positions)

            arxiv_id = ""
            landing_page_url = (
                w.get("primary_location", {}) or {}
            ).get("landing_page_url", "") or ""
            if "arxiv.org" in landing_page_url:
                m = re.search(r"arxiv\.org/abs/([\w.\-]+)", landing_page_url)
                if m:
                    arxiv_id = m.group(1)

            venue = (
                (w.get("primary_location", {}) or {})
                .get("source", {}) or {}
            ).get("display_name", "")

            paper_url = landing_page_url or w.get("doi", "")
            if paper_url and not paper_url.startswith("http"):
                paper_url = f"https://doi.org/{paper_url}"

            pdf_url = (w.get("open_access", {}) or {}).get("oa_url", "")

            papers.append(
                PaperInfo(
                    paper_id=w.get("id", ""),
                    title=w.get("title", ""),
                    abstract=abstract,
                    authors=authors,
                    year=w.get("publication_year", 0) or 0,
                    citation_count=w.get("cited_by_count", 0) or 0,
                    url=paper_url,
                    venue=venue,
                    pdf_url=pdf_url,
                    arxiv_id=arxiv_id,
                )
            )
        return papers
