# PaperReader — AI 驱动的学术论文检索与推荐系统

输入研究领域、作者姓名或论文标题，自动在 **OpenAlex + arXiv + Semantic Scholar** 三个数据库中并行检索，用 **DeepSeek** 生成中文摘要并筛选最优质的论文推荐给你。

---

## 功能特性

- **三种搜索模式**：关键词/领域、作者姓名（含同名消歧）、论文标题
- **三源并行检索**：OpenAlex、arXiv、Semantic Scholar 同时查询，轮询合并
- **领域限定**：13 个研究领域可选，搜索自动匹配领域关键词
- **顶会过滤**：按领域匹配顶会/顶刊列表，一键过滤低质量刊物
- **DeepSeek 摘要**：对每篇论文生成结构化中文摘要
- **作者消歧**：按合作者关系聚类，区分同名不同人
- **大容量检索**：单次最多 2000 篇
- **Web 界面**：SSE 流式推送，实时展示搜索进度和结果

---

## 快速开始

### 1. 环境要求

- Python 3.10+
- Windows / macOS / Linux

### 2. 安装依赖

```bash
pip install fastapi uvicorn jinja2 python-multipart httpx python-dotenv pymupdf aiofiles
```

### 3. 配置 DeepSeek API Key

复制 `.env.example` 为 `.env`，填入你的 API Key：

```
DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
PORT=8000
```

> API Key 从 [platform.deepseek.com/api_keys](https://platform.deepseek.com/api_keys) 获取。DeepSeek 按 token 计费，建议先用少量论文测试。

### 4. 启动

```bash
python -c "from backend.main import app; import uvicorn; uvicorn.run(app, host='127.0.0.1', port=8000)"
```

浏览器访问 `http://127.0.0.1:8000`。

---

## 项目结构

```
paperreader/
├── backend/
│   ├── main.py              # FastAPI 主服务 + 所有路由
│   ├── config.py            # 配置文件（顶会列表、API Key 等）
│   ├── search.py            # Semantic Scholar 搜索
│   ├── search_openalex.py   # OpenAlex 搜索
│   ├── search_arxiv.py      # arXiv 搜索 + 作者消歧聚类
│   ├── fetcher.py           # PDF 全文解析
│   ├── summarizer.py        # DeepSeek 摘要生成
│   └── recommender.py       # 论文质量评估与推荐
├── frontend/
│   ├── templates/index.html # Web 界面
│   └── static/
│       ├── style.css
│       └── script.js
├── start.bat                # Windows 一键启动脚本
├── .env.example             # 配置文件模板
└── requirements.txt
```

---

## 三种搜索模式

| 模式 | 用途 | 示例 |
|------|------|------|
| **关键词/领域** | 搜索某个领域的高引论文 | `continual learning` + AI/ML 领域 |
| **作者姓名** | 查某位研究者的全部论文 | `Geoffrey Hinton`（自动消歧同名者） |
| **论文标题** | 按标题精确查找某篇论文 | 粘贴完整标题直接定位 |

---

## 搜索源说明

三个学术数据库**无需额外注册**，完全免费：

| 数据库 | 覆盖面 | 特点 |
|--------|--------|------|
| **OpenAlex** | 全学科 2.5 亿+ 论文 | 引用数据完整，有 AI 摘要 |
| **arXiv** | CS/数学/物理预印本 | 极稳定，可直取 PDF 全文 |
| **Semantic Scholar** | 2 亿+ 论文 | CS/生物医学领域深入 |

搜索时三源并行，结果轮询合并。同一篇论文在多个源中出现时，自动用更好的刊物信息覆盖。

---

## 顶会/顶刊池配置

所有顶会列表在 `backend/config.py` 中，按领域分组：

```python
TOP_VENUES_BY_DOMAIN = {
    "AI/ML": ["NeurIPS", "ICML", "ICLR", "AAAI", "CVPR", ...],
    "Medicine": ["The Lancet", "NEJM", "JAMA", "Nature Medicine", ...],
    ...
}
```

你可以按需增删自己的领域刊物。匹配规则是**词边界不区分大小写**，`"ICML"` 会匹配 `"Proceedings of ICML 2024"`。

---

## 领域关键词配置

`backend/config.py` 中的 `DOMAIN_KEYWORDS` 控制搜索时的领域限定词：

```python
"AI/ML": "deep learning neural network reinforcement learning ..."
"Medicine": "clinical trial randomized controlled disease treatment"
```

选择领域后，这些词会自动追加到搜索词中，提高精度。

---

## 常见问题

**Q: 作者搜不到？**
- 尝试输入完整英文全拼（名在前姓在后）
- 检查是否选了正确的领域
- arXiv 上的研究者需要在 OpenAlex 或 Semantic Scholar 中有收录才能被消歧搜到

**Q: 论文 venue 显示 "arXiv"？**
- arXiv 论文的刊物信息来自 `journal_ref` 字段，作者不一定填写
- 如果 OpenAlex/Semantic Scholar 有该论文的正确刊物名，系统会自动覆盖

**Q: Semantic Scholar 报 429？**
- 免费版限速 100 次/5 分钟，等几分钟即可恢复

**Q: 搜索结果太少？**
- 增大「搜索数量」（最高 2000 篇）
- 关闭「只看顶会」
- 尝试更宽泛的关键词

---

## 依赖项

| 包 | 用途 |
|----|------|
| FastAPI + Uvicorn | Web 服务 |
| Jinja2 | HTML 模板 |
| httpx | 异步 HTTP 客户端 |
| PyMuPDF | PDF 全文解析 |
| python-dotenv | 环境变量加载 |

---

## License

MIT
