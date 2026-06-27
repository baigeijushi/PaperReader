"""
论文推荐模块
使用 DeepSeek 对搜索到的论文进行质量评估，选出最优质的论文推荐
"""
import httpx
import json
from backend.config import config
from backend.search import PaperInfo

RECOMMEND_SYSTEM_PROMPT = """你是一位资深学术研究者，负责从一批论文中筛选出最具学术价值和研究潜力的论文。

评分标准（每项1-10分）：
1. **创新性**：研究思路或方法的新颖程度
2. **影响力**：对领域的潜在推动作用、引用量等
3. **实用性**：研究成果的实际应用价值
4. **严谨性**：研究方法论的完整性和可靠性

请严格按照以下JSON格式输出，不要包含任何其他文字：
```json
[
  {
    "rank": 1,
    "paper_id": "论文ID",
    "title": "论文标题",
    "scores": {"创新性": 9, "影响力": 8, "实用性": 7, "严谨性": 8},
    "total_score": 32,
    "reason": "一句话推荐理由"
  }
]
```

只输出JSON数组，按 total_score 降序排列。"""


class Recommender:
    """论文推荐引擎"""

    @staticmethod
    async def recommend(
        papers: list[dict],
        query: str,
        top_k: int = None,
    ) -> list[dict]:
        """
        从论文列表中选出最优质的 top_k 篇
        papers: 包含 title, abstract, citationCount, authors, year, venue, paper_id 的字典列表
        """
        if top_k is None:
            top_k = config.TOP_K_RECOMMEND

        if len(papers) <= top_k:
            # 论文数不多，直接全部返回（附默认排名）
            return Recommender._default_ranking(papers[:top_k])

        # 构建候选论文列表
        candidate_text = ""
        for i, p in enumerate(papers):
            candidate_text += (
                f"[{i}] ID:{p['paper_id']} | 标题:{p['title']} | "
                f"作者:{', '.join(p.get('authors', []))} | "
                f"年份:{p.get('year','?')} | 引用:{p.get('citation_count',0)} | "
                f"来源:{p.get('venue','未知')}\n"
                f"摘要:{p.get('abstract','')[:300]}\n\n"
            )

        user_message = f"""用户搜索领域：「{query}」

以下是搜索结果中的 {len(papers)} 篇论文，请从中选出最优质的 {top_k} 篇并排序：

{candidate_text[:15000]}
"""

        payload = {
            "model": config.DEEPSEEK_MODEL,
            "messages": [
                {"role": "system", "content": RECOMMEND_SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            "temperature": 0.3,
            "max_tokens": 4096,
        }

        headers = {
            "Authorization": f"Bearer {config.DEEPSEEK_API_KEY}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{config.DEEPSEEK_BASE_URL}/chat/completions",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            result = resp.json()

        # 解析 JSON 响应
        raw_text = result["choices"][0]["message"]["content"]

        try:
            # 提取 JSON 代码块
            if "```json" in raw_text:
                json_str = raw_text.split("```json")[1].split("```")[0]
            elif "```" in raw_text:
                json_str = raw_text.split("```")[1].split("```")[0]
            else:
                json_str = raw_text

            rankings = json.loads(json_str.strip())
        except (json.JSONDecodeError, IndexError):
            return Recommender._default_ranking(papers[:top_k])

        # 构建推荐结果（按排名连接原始论文数据）
        paper_map = {p["paper_id"]: p for p in papers}
        result = []
        for rank_item in rankings:
            pid = rank_item.get("paper_id", "")
            matched = paper_map.get(pid)
            if matched:
                matched["rank"] = rank_item.get("rank", 0)
                matched["total_score"] = rank_item.get("total_score", 0)
                matched["recommend_reason"] = rank_item.get("reason", "")
                matched["scores"] = rank_item.get("scores", {})
                result.append(matched)

        return result[:top_k]

    @staticmethod
    def _default_ranking(papers: list[dict]) -> list[dict]:
        """默认按引用量排序"""
        sorted_papers = sorted(
            papers, key=lambda p: p.get("citation_count", 0), reverse=True
        )
        for i, p in enumerate(sorted_papers):
            p["rank"] = i + 1
            p["total_score"] = p.get("citation_count", 0)
            p["recommend_reason"] = "按引用量默认排序"
            p["scores"] = {}
        return sorted_papers
