"""
arXiv 搜索模块 - 免费、极稳定、覆盖 CS/数学/物理等领域
API 文档: https://info.arxiv.org/help/api/
支持批量获取最多2000篇
"""
import httpx
import re
import asyncio
from typing import Optional
from backend.search import PaperInfo, AuthorCandidate


class ArxivSearch:
    """arXiv API 封装 - 完全免费，每次最多2000条"""

    BASE_URL = "https://export.arxiv.org/api/query"

    @staticmethod
    async def search_by_title(query: str, limit: int = 10) -> list[PaperInfo]:
        """按标题搜索"""
        params = {
            "search_query": f'ti:"{query}"',
            "start": 0,
            "max_results": min(limit, 20),
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(ArxivSearch.BASE_URL, params=params)
            resp.raise_for_status()
        return ArxivSearch._parse_atom(resp.text)

    @staticmethod
    async def search_by_keyword(
        query: str,
        limit: int = 30,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
    ) -> list[PaperInfo]:
        """按关键词搜索（多批请求拼接以支持大量结果）"""
        actual_limit = min(limit, 2000)
        all_papers = []
        batch_size = 100  # arXiv 单次合理上限

        for start in range(0, actual_limit, batch_size):
            current_batch = min(batch_size, actual_limit - start)
            params = {
                "search_query": f"all:{query}",
                "start": start,
                "max_results": current_batch,
                "sortBy": "relevance",
                "sortOrder": "descending",
            }

            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.get(ArxivSearch.BASE_URL, params=params)
                    resp.raise_for_status()

                papers = ArxivSearch._parse_atom(resp.text)
                if not papers:
                    break
                all_papers.extend(papers)
                if len(papers) < current_batch:
                    break
                # arXiv 要求请求间隔至少 1 秒（高负载时建议 3 秒）
                await asyncio.sleep(1.2)
            except Exception:
                break

        # 年份过滤
        if year_from:
            all_papers = [p for p in all_papers if p.year >= year_from]
        if year_to:
            all_papers = [p for p in all_papers if p.year <= year_to]

        return all_papers[:actual_limit]

    @staticmethod
    async def search_by_author(
        author_name: str,
        limit: int = 30,
    ) -> list[PaperInfo]:
        """按作者搜索"""
        actual_limit = min(limit, 2000)
        all_papers = []
        batch_size = 100

        for start in range(0, actual_limit, batch_size):
            current_batch = min(batch_size, actual_limit - start)
            params = {
                "search_query": f'au:"{author_name}"',
                "start": start,
                "max_results": current_batch,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.get(ArxivSearch.BASE_URL, params=params)
                    resp.raise_for_status()

                papers = ArxivSearch._parse_atom(resp.text)
                if not papers:
                    break
                all_papers.extend(papers)
                if len(papers) < current_batch:
                    break
                await asyncio.sleep(1.2)
            except Exception:
                break

        return all_papers[:actual_limit]

    @staticmethod
    def _parse_atom(xml_text: str) -> list[PaperInfo]:
        papers = []
        entries = re.split(r"<entry>|</entry>", xml_text)
        for i in range(1, len(entries), 2):
            entry = entries[i]

            title = ArxivSearch._extract(entry, r"<title>(.*?)</title>")
            title = re.sub(r"\s+", " ", title).strip()

            abstract = ArxivSearch._extract(entry, r"<summary>(.*?)</summary>")
            abstract = re.sub(r"\s+", " ", abstract).strip()
            abstract = re.sub(r"<[^>]+>", "", abstract)

            authors = [
                n.strip() for n in re.findall(r"<name>(.*?)</name>", entry)
            ]

            full_id = ArxivSearch._extract(entry, r"<id>(.*?)</id>")
            arxiv_id = full_id.split("/abs/")[-1] if "/abs/" in full_id else ""

            published = ArxivSearch._extract(entry, r"<published>(\d{4})")
            year = int(published) if published else 0

            # 真实刊物来源（如 Science, Nature, NeurIPS 等）
            journal_ref = ArxivSearch._extract(entry, r"<arxiv:journal_ref[^>]*>(.*?)</arxiv:journal_ref>")
            venue = journal_ref or "arXiv"

            url = f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else ""
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf" if arxiv_id else ""

            if title:
                papers.append(
                    PaperInfo(
                        paper_id=arxiv_id,
                        title=title,
                        abstract=abstract,
                        authors=authors,
                        year=year,
                        citation_count=0,
                        url=url,
                        venue=venue,
                        pdf_url=pdf_url,
                        arxiv_id=arxiv_id,
                    )
                )
        return papers

    @staticmethod
    async def search_authors(author_name: str, limit: int = 10) -> list[AuthorCandidate]:
        """搜索arXiv上同名作者，按合作者关系聚类分人"""
        params = {
            "search_query": f'au:"{author_name}"',
            "start": 0,
            "max_results": 100,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(ArxivSearch.BASE_URL, params=params)
            resp.raise_for_status()

        entries = re.split(r"<entry>|</entry>", resp.text)
        paper_entries = [entries[i] for i in range(1, len(entries), 2) if entries[i].strip()]
        if not paper_entries:
            return []

        # 为每篇论文提取：coauthors（排除搜索名）、primary_category、affiliation
        q_lower = author_name.lower()
        paper_data = []
        for entry in paper_entries:
            all_names = [n.strip() for n in re.findall(r"<name>(.*?)</name>", entry)]
            coauthors = {n for n in all_names if n.lower() != q_lower}
            cat = ArxivSearch._extract(entry, r'<arxiv:primary_category[^>]*term="([^"]+)"')
            affil = ArxivSearch._extract(entry, r'<arxiv:affiliation[^>]*>(.*?)</arxiv:affiliation>')
            paper_data.append({
                "coauthors": coauthors,
                "category": cat or "unknown",
                "affiliation": affil,
            })

        # 基于合作者重叠的聚类：共享至少 1 个合作者即属于同一人
        parent = list(range(len(paper_data)))
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        def union(a, b):
            pa, pb = find(a), find(b)
            if pa != pb:
                parent[pa] = pb

        for i in range(len(paper_data)):
            for j in range(i + 1, len(paper_data)):
                if paper_data[i]["coauthors"] & paper_data[j]["coauthors"]:
                    union(i, j)

        # 按聚类分组
        clusters: dict[int, list] = {}
        for i in range(len(paper_data)):
            root = find(i)
            if root not in clusters:
                clusters[root] = []
            clusters[root].append(paper_data[i])

        # 为每个聚类生成候选（论文数 >= 2）
        cat_map = {"cs": "Computer Science", "stat": "Statistics", "math": "Mathematics",
                   "physics": "Physics", "q-bio": "Biology", "econ": "Economics", "eess": "Engineering"}
        candidates = []
        for idx, (root, papers) in enumerate(clusters.items()):
            if len(papers) < 2:
                continue
            # 取最常见的 affiliation 和 category
            cats = [p["category"] for p in papers]
            top_cat = max(set(cats), key=cats.count) if cats else "unknown"
            broad = top_cat.split(".")[0] if "." in top_cat else top_cat
            all_cats = sorted(set(cats))
            affils = [p["affiliation"] for p in papers if p["affiliation"]]
            top_affil = max(set(affils), key=affils.count) if affils else ""

            candidates.append(AuthorCandidate(
                author_id=f"arxiv:{q_lower.replace(' ', '_')}:cluster{idx}",
                name=author_name,
                affiliation=top_affil,
                paper_count=len(papers),
                citation_count=0,
                h_index=0,
                top_fields=[cat_map.get(broad, broad)] + all_cats[:2],
                source="arXiv",
            ))
        return candidates[:limit] if candidates else ArxivSearch._fallback_cluster(
            author_name, paper_data, limit, cat_map
        )

    @staticmethod
    def _fallback_cluster(author_name: str, paper_data: list, limit: int, cat_map: dict) -> list[AuthorCandidate]:
        """合作者聚类失败时，回退到按领域大类聚类"""
        q_lower = author_name.lower()
        cluster_map: dict[str, dict] = {}
        for p in paper_data:
            cat = p["category"]
            broad = cat.split(".")[0] if "." in cat else cat
            if broad not in cluster_map:
                cluster_map[broad] = {"count": 0, "subs": set(), "affils": set()}
            cluster_map[broad]["count"] += 1
            cluster_map[broad]["subs"].add(cat)
            if p["affiliation"]:
                cluster_map[broad]["affils"].add(p["affiliation"])

        candidates = []
        for i, (broad, info) in enumerate(cluster_map.items()):
            if info["count"] < 2:
                continue
            top_affil = sorted(info["affils"])[0] if info["affils"] else ""
            candidates.append(AuthorCandidate(
                author_id=f"arxiv:{q_lower.replace(' ', '_')}:{broad}:{i}",
                name=author_name,
                affiliation=top_affil,
                paper_count=info["count"],
                citation_count=0, h_index=0,
                top_fields=[cat_map.get(broad, broad)] + sorted(info["subs"])[:2],
                source="arXiv",
            ))
        return candidates[:limit]

    @staticmethod
    def _extract(text: str, pattern: str) -> str:
        m = re.search(pattern, text, re.DOTALL)
        return m.group(1).strip() if m else ""
