"""
DeepSeek 摘要生成模块
调用 DeepSeek API 为论文生成中文摘要
"""
import httpx
from backend.config import config

# 摘要生成的系统提示
SUMMARY_SYSTEM_PROMPT = """你是一位资深的学术论文分析师。你的任务是为学术论文生成高质量的中文摘要。

请严格按照以下格式输出（Markdown格式）：

### 📄 论文摘要

**核心问题**：一句话说明论文要解决什么问题

**方法概述**：用2-3句话概括论文提出的方法或核心思路

**主要贡献**：
- 贡献点1
- 贡献点2
- 贡献点3（如有）

**关键发现**：最重要的实验结果或发现

**局限性与展望**（如有提及）：论文提到的不足或未来方向

要求：
1. 语言简洁、专业，使用中文
2. 如果只有摘要没有全文，基于摘要内容尽可能提取有用信息
3. 对于无法从文本中获取的信息，标注"文中未提及"
"""


class Summarizer:
    """DeepSeek 摘要生成器"""

    @staticmethod
    async def generate_summary(
        title: str,
        content: str,
        authors: list[str],
        year: int,
        venue: str,
        source: str,
    ) -> str:
        """调用 DeepSeek API 生成论文摘要"""
        # 构建用户消息
        content_label = {
            "pdf": "论文全文（PDF解析文本）",
            "arxiv_abstract": "arXiv论文摘要",
            "abstract": "论文摘要",
        }.get(source, "论文内容")

        user_message = f"""请为以下论文生成摘要：

**标题**：{title}
**作者**：{', '.join(authors) if authors else '未知'}
**年份**：{year if year else '未知'}
**发表来源**：{venue if venue else '未知'}
**内容来源**：{content_label}

**论文内容**：
{content[:10000]}
"""

        payload = {
            "model": config.DEEPSEEK_MODEL,
            "messages": [
                {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            "temperature": 0.3,
            "max_tokens": 2048,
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

        return result["choices"][0]["message"]["content"]
