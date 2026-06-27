"""
主应用入口 - FastAPI Web 服务
支持多搜索源自动切换 + 作者消歧 + 领域限定 + 顶会过滤 + 2000篇大容量检索
"""
import asyncio
from pathlib import Path
from fastapi import FastAPI, Request, Form
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional
import json

from backend.config import config
from backend.search import SemanticScholarSearch, PaperInfo, AuthorCandidate
from backend.search_openalex import OpenAlexSearch
from backend.search_arxiv import ArxivSearch
from backend.fetcher import PaperFetcher
from backend.summarizer import Summarizer
from backend.recommender import Recommender

app = FastAPI(title="PaperReader - 智能论文检索与推荐", version="1.0.0")

BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "frontend" / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "frontend" / "static")), name="static")


class SearchRequest(BaseModel):
    query: str
    mode: str = "keyword"
    paper_limit: int = 30
    recommend_top: int = 10
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    top_venues_only: bool = False
    author_id: Optional[str] = None
    domain: Optional[str] = None


# ===================== 领域 → 精准关键词映射 =====================

DOMAIN_KEYWORDS: dict[str, str] = {
    "AI/ML":     "deep learning neural network reinforcement learning large language model generative adversarial computer vision few-shot zero-shot transfer learning contrastive learning diffusion model graph neural multi-agent speech recognition natural language",
    "NLP":       "natural language processing computational linguistics machine translation text generation language model named entity sentiment analysis",
    "CV":        "computer vision object detection image segmentation visual recognition image classification instance segmentation",
    "Systems":   "operating system distributed system file system database",
    "Security":  "cryptography protocol network security authentication",
    "Theory":    "computational complexity approximation algorithm graph theory",
    "Physics":   "quantum mechanics particle physics astrophysics cosmology",
    "Biology":   "genomics molecular biology gene expression cell",
    "Medicine":  "clinical trial randomized controlled disease treatment",
    "Chemistry": "molecule synthesis catalytic reaction material",
    "Mathematics": "theorem proof algebraic geometry topology",
    "Economics": "econometrics market equilibrium financial",
}


# ===================== 统一搜索（自动切换源） =====================


async def unified_search(
    query: str,
    mode: str,
    paper_limit: int,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    author_id: Optional[str] = None,
    domain: Optional[str] = None,
) -> tuple[list[PaperInfo], str]:
    """
    并行搜索三个源，轮询合并，确保各源论文平等展示。
    """
    effective_query = query
    if mode != "title" and domain and domain in DOMAIN_KEYWORDS:
        effective_query = f"{query} {DOMAIN_KEYWORDS[domain]}"

    limit_per_source = max(paper_limit // 2, 20)

    async def fetch_openalex():
        if mode == "title":
            return await OpenAlexSearch.search_by_title(query, limit=limit_per_source)
        if mode == "author":
            return await OpenAlexSearch.search_by_author(query, limit=limit_per_source, author_id=author_id)
        return await OpenAlexSearch.search_by_keyword(effective_query, limit=limit_per_source, year_from=year_from, year_to=year_to)

    async def fetch_arxiv():
        if mode == "title":
            return await ArxivSearch.search_by_title(query, limit=limit_per_source)
        if mode == "author":
            return await ArxivSearch.search_by_author(query, limit=limit_per_source)
        return await ArxivSearch.search_by_keyword(effective_query, limit=limit_per_source, year_from=year_from, year_to=year_to)

    async def fetch_semantic():
        if mode == "title":
            return await SemanticScholarSearch.search_by_title(query, limit=limit_per_source)
        if mode == "author":
            return await SemanticScholarSearch.search_by_author(query, limit=limit_per_source, author_id=author_id)
        return await SemanticScholarSearch.search_by_keyword(effective_query, limit=limit_per_source, year_from=year_from, year_to=year_to)

    results = await asyncio.gather(
        fetch_openalex(), fetch_arxiv(), fetch_semantic(),
        return_exceptions=True,
    )
    oa_papers = results[0] if not isinstance(results[0], Exception) else []
    arx_papers = results[1] if not isinstance(results[1], Exception) else []
    ss_papers = results[2] if not isinstance(results[2], Exception) else []

    seen_titles = {}
    merged = []
    max_len = max(len(oa_papers), len(arx_papers), len(ss_papers))
    for i in range(max_len):
        for papers in (oa_papers, arx_papers, ss_papers):
            if i < len(papers):
                p = papers[i]
                key = p.title[:80].lower().strip()
                if key not in seen_titles:
                    seen_titles[key] = len(merged)
                    merged.append(p)
                else:
                    existing = merged[seen_titles[key]]
                    if _venue_is_better(p.venue, existing.venue):
                        existing.venue = p.venue
                if len(merged) >= paper_limit:
                    return merged, "OpenAlex + arXiv + Semantic Scholar"

    return merged, "OpenAlex + arXiv + Semantic Scholar"


def filter_top_venues(papers: list[PaperInfo], domain: Optional[str] = None) -> list[PaperInfo]:
    """过滤仅保留顶会/顶刊论文（可按领域限定）"""
    return [p for p in papers if config.is_top_venue(p.venue, domain=domain)]


def _venue_is_better(new_venue: str, old_venue: str) -> bool:
    """判断 new_venue 是否比 old_venue 更好（有值 > 空 > arXiv）"""
    if not old_venue or old_venue.lower() == "arxiv":
        return bool(new_venue and new_venue.lower() != "arxiv")
    return False


# ===================== 页面路由 =====================


@app.get("/")
async def index(request: Request):
    import time
    return templates.TemplateResponse(request, "index.html", {"version": int(time.time())})


# ===================== API 路由 =====================


@app.post("/api/search-authors")
async def search_authors(
    author_name: str = Form(...),
    limit: int = Form(10),
    domain: Optional[str] = Form(None),
):
    """作者消歧：双源合并 + 领域筛选"""
    try:
        candidates: list[AuthorCandidate] = []
        seen_ids = set()

        # 源1: arXiv（优先，避免被截断）
        try:
            for c in await ArxivSearch.search_authors(author_name, limit=limit):
                if c.author_id not in seen_ids:
                    seen_ids.add(c.author_id)
                    candidates.append(c)
        except Exception:
            pass

        try:
            for c in await OpenAlexSearch.search_authors(author_name, limit=limit * 3):
                if c.author_id not in seen_ids:
                    seen_ids.add(c.author_id)
                    candidates.append(c)
        except Exception:
            pass

        try:
            for c in await SemanticScholarSearch.search_authors_by_name(author_name, limit=limit * 3):
                if c.author_id not in seen_ids:
                    seen_ids.add(c.author_id)
                    candidates.append(c)
        except Exception:
            pass

        # 领域筛选：候选人的研究领域需匹配所选领域
        if domain and domain in DOMAIN_KEYWORDS:
            kw_string = DOMAIN_KEYWORDS[domain]
            domain_keywords = set(kw_string.lower().split())
            candidates = [
                c for c in candidates
                if _author_matches_domain(c, domain_keywords, kw_string)
            ]

        candidates.sort(key=lambda c: (0 if c.affiliation else 1, -c.citation_count))

        return {
            "success": True,
            "query": author_name,
            "total": min(len(candidates), limit),
            "candidates": [
                {
                    "author_id": c.author_id,
                    "name": c.name,
                    "affiliation": c.affiliation,
                    "paper_count": c.paper_count,
                    "citation_count": c.citation_count,
                    "h_index": c.h_index,
                    "top_fields": c.top_fields,
                    "source": c.source,
                }
                for c in candidates[:limit]
            ],
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/search")
async def search_papers(
    query: str = Form(...),
    mode: str = Form("keyword"),
    paper_limit: int = Form(30),
    recommend_top: int = Form(10),
    year_from: Optional[int] = Form(None),
    year_to: Optional[int] = Form(None),
    top_venues_only: bool = Form(False),
    author_id: Optional[str] = Form(None),
    domain: Optional[str] = Form(None),
):
    """搜索论文（不含摘要）"""
    try:
        papers, source = await unified_search(
            query, mode, paper_limit, year_from, year_to, author_id, domain
        )
        pre_filter_count = len(papers)
        if top_venues_only:
            papers = filter_top_venues(papers, domain)
        results = [_paper_to_dict(p) for p in papers]
        return {
            "success": True,
            "query": query,
            "mode": mode,
            "source": source,
            "total": len(results),
            "pre_filter_total": pre_filter_count,
            "top_venues_only": top_venues_only,
            "papers": results,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/search-and-summarize")
async def search_and_summarize(
    query: str = Form(...),
    mode: str = Form("keyword"),
    paper_limit: int = Form(30),
    recommend_top: int = Form(10),
    year_from: Optional[int] = Form(None),
    year_to: Optional[int] = Form(None),
    top_venues_only: bool = Form(False),
    author_id: Optional[str] = Form(None),
    domain: Optional[str] = Form(None),
):
    """完整流程：搜索 → 过滤 → 排序 → 摘要（SSE流式）"""
    async def event_stream():
        try:
            yield _sse_event("progress", {
                "stage": "searching",
                "message": f"正在多源搜索「{query}」（上限 {paper_limit} 篇）...",
            })

            papers, source = await unified_search(
                query, mode, paper_limit, year_from, year_to, author_id, domain
            )

            if not papers:
                yield _sse_event("error", {"message": "未找到相关论文，请尝试换关键词"})
                return

            yield _sse_event("progress", {
                "stage": "searched",
                "message": f"从 {source} 找到 {len(papers)} 篇论文" +
                          ("，正在过滤顶会..." if top_venues_only else "，正在进行质量评估..."),
                "total": len(papers),
                "source": source,
            })

            if top_venues_only:
                papers = filter_top_venues(papers, domain)
                if not papers:
                    yield _sse_event("error", {
                        "message": "顶会过滤后无结果，请关闭「只看顶会」或切换领域重试"
                    })
                    return
                yield _sse_event("progress", {
                    "stage": "filtered",
                    "message": f"顶会过滤后剩余 {len(papers)} 篇，正在进行质量评估...",
                    "total": len(papers),
                })

            paper_dicts = [_paper_to_dict(p) for p in papers]

            yield _sse_event("progress", {
                "stage": "ranking",
                "message": "DeepSeek 正在评估论文质量并排序...",
            })

            ranked = await Recommender.recommend(paper_dicts, query, top_k=recommend_top)
            yield _sse_event("progress", {
                "stage": "ranked",
                "message": f"已选出最优质的 {len(ranked)} 篇论文",
                "top_k": len(ranked),
            })

            for i, paper in enumerate(ranked):
                yield _sse_event("progress", {
                    "stage": "summarizing",
                    "message": f"正在生成第 {i+1}/{len(ranked)} 篇摘要：{paper['title'][:60]}...",
                    "current": i + 1,
                    "total": len(ranked),
                })

                temp_paper = PaperInfo(
                    paper_id=paper["paper_id"],
                    title=paper["title"],
                    abstract=paper.get("abstract", ""),
                    authors=paper.get("authors", []),
                    year=paper.get("year", 0),
                    citation_count=paper.get("citation_count", 0),
                    url=paper.get("url", ""),
                    venue=paper.get("venue", ""),
                    pdf_url=paper.get("pdf_url", ""),
                    arxiv_id=paper.get("arxiv_id", ""),
                )

                content = await PaperFetcher.fetch_paper_content(temp_paper)
                summary = await Summarizer.generate_summary(
                    title=paper["title"],
                    content=content["full_text"],
                    authors=paper.get("authors", []),
                    year=paper.get("year", 0),
                    venue=paper.get("venue", ""),
                    source=content["source"],
                )

                summary_item = {**paper, "summary": summary, "content_source": content["source"]}
                yield _sse_event("summary", summary_item)

            yield _sse_event("complete", {
                "message": f"分析完成！共推荐 {len(ranked)} 篇论文",
                "total": len(ranked),
            })

        except Exception as e:
            yield _sse_event("error", {"message": f"处理出错：{str(e)}"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ===================== 辅助函数 =====================


def _author_matches_domain(candidate: AuthorCandidate, domain_keywords: set[str], kw_string: str) -> bool:
    """从候选人字段中提取2-3词短语，与领域关键词匹配"""
    all_text = " ".join([f.lower() for f in candidate.top_fields])
    if candidate.affiliation:
        all_text += " " + candidate.affiliation.lower()

    # 单字匹配
    text_words = all_text.split()
    if domain_keywords & set(text_words):
        return True

    # 从字段文本提取 2-3 词连续短语，检查是否命中领域关键词
    for i in range(len(text_words) - 1):
        phrase2 = text_words[i] + " " + text_words[i+1]
        if phrase2 in kw_string:
            return True
        if i < len(text_words) - 2:
            phrase3 = phrase2 + " " + text_words[i+2]
            if phrase3 in kw_string:
                return True

    return False


def _paper_to_dict(p: PaperInfo) -> dict:
    return {
        "paper_id": p.paper_id,
        "title": p.title,
        "abstract": p.abstract,
        "authors": p.authors,
        "year": p.year,
        "citation_count": p.citation_count,
        "url": p.url,
        "venue": p.venue,
        "pdf_url": p.pdf_url,
        "arxiv_id": p.arxiv_id,
    }


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# ===================== 启动入口 =====================

if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import threading

    def open_browser():
        webbrowser.open(f"http://127.0.0.1:{config.PORT}")

    threading.Timer(1.5, open_browser).start()
    uvicorn.run("backend.main:app", host="127.0.0.1", port=config.PORT, reload=True)
