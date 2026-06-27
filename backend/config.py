"""
配置模块 - 加载环境变量和应用配置
"""
import os
import re
from typing import Optional
from dotenv import load_dotenv

load_dotenv()


class Config:
    DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "")
    DEEPSEEK_BASE_URL: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    DEEPSEEK_MODEL: str = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    PORT: int = int(os.getenv("PORT", "8000"))
    SEMANTIC_SCHOLAR_API: str = "https://api.semanticscholar.org/graph/v1"

    # 每批搜索的论文数量上限（支持2000篇大规模检索）
    MAX_PAPERS_PER_SEARCH: int = 2000
    # 最多推荐的论文数
    TOP_K_RECOMMEND: int = 10

    # ========== 按领域分组的顶会/顶刊列表 ==========
    TOP_VENUES_BY_DOMAIN: dict[str, list[str]] = {
        # --- AI/机器学习 ---
        "AI/ML": [
            "NeurIPS", "NIPS", "ICML", "ICLR", "AAAI", "IJCAI", "UAI", "AISTATS",
            "COLT", "AAMAS", "ECAI",
            "JMLR", "Machine Learning Research",
            "JAIR", "Artificial Intelligence Research",
            "TMLR", "TPAMI", "Pattern Analysis and Machine Intelligence",
            "Artificial Intelligence", "Neural Computation",
            "Machine Learning Journal",
            "Nature Machine Intelligence",
        ],
        # --- NLP ---
        "NLP": [
            "ACL", "EMNLP", "NAACL", "COLING", "EACL", "TACL", "CL",
            "Computational Linguistics",
        ],
        # --- CV ---
        "CV": [
            "CVPR", "ICCV", "ECCV", "BMVC", "WACV", "IJCV",
        ],
        # --- 系统/网络 ---
        "Systems": [
            "OSDI", "SOSP", "NSDI", "SIGCOMM", "MobiCom", "SenSys",
            "ISCA", "MICRO", "HPCA", "ASPLOS", "PLDI", "POPL",
        ],
        # --- 安全 ---
        "Security": [
            "CCS", "S&P", "IEEE S&P", "USENIX Security", "NDSS",
            "CRYPTO", "EUROCRYPT",
        ],
        # --- 理论 ---
        "Theory": [
            "STOC", "FOCS", "SODA",
        ],
        # --- 数据挖掘/信息检索 ---
        "Data": [
            "SIGMOD", "VLDB", "ICDE", "KDD", "SIGIR", "WWW", "WSDM",
            "CIKM", "ICDM",
        ],
        # --- 机器人 ---
        "Robotics": [
            "ICRA", "IROS", "RSS",
        ],
        # --- 物理学 ---
        "Physics": [
            "Physical Review Letters", "Physical Review", "PRL", "PRX",
            "Nature Physics", "Nature Photonics", "Nature Materials",
            "Reviews of Modern Physics", "Astrophysical Journal",
        ],
        # --- 生物学 ---
        "Biology": [
            "Nature Genetics", "Nature Biotechnology", "Nature Methods",
            "Cell", "Cell Reports", "Cell Systems",
            "Genome Biology", "Genome Research",
            "Molecular Cell", "Developmental Cell", "Current Biology",
            "PLOS Biology", "eLife", "EMBO Journal",
        ],
        # --- 医学 ---
        "Medicine": [
            "The Lancet", "NEJM", "New England Journal of Medicine",
            "JAMA", "BMJ", "British Medical Journal",
            "Nature Medicine", "Science Translational Medicine",
            "Journal of Clinical Oncology", "Circulation",
            "Annals of Internal Medicine", "PLOS Medicine",
        ],
        # --- 化学 ---
        "Chemistry": [
            "Journal of the American Chemical Society", "JACS",
            "Angewandte Chemie", "Chemical Reviews",
            "Nature Chemistry", "Nature Catalysis",
            "Chemical Science", "ACS Catalysis",
        ],
        # --- 数学 ---
        "Mathematics": [
            "Annals of Mathematics", "Inventiones Mathematicae",
            "Journal of the AMS", "Acta Mathematica",
            "Duke Mathematical Journal",
        ],
        # --- 经济学 ---
        "Economics": [
            "American Economic Review", "Econometrica",
            "Journal of Political Economy", "Quarterly Journal of Economics",
            "Review of Economic Studies", "Journal of Finance",
            "Journal of Financial Economics", "Review of Financial Studies",
        ],
    }

    # 跨领域的综合顶刊（所有领域都适用）
    # 注意：不用缩写/部分词，用完整名称精确匹配
    TOP_VENUES_GENERAL: list[str] = [
        "Nature Communications", "Science Advances", "PNAS",
    ]

    # 单独列出的顶级综合期刊（精确全名匹配，避免误伤子刊）
    TOP_VENUES_FLAGSHIP: list[str] = [
        "Nature",    # 仅匹配 Nature 本身，不匹配 Nature Reviews 等
        "Science",   # 仅匹配 Science 本身，不匹配 Science Translational 等
    ]

    @classmethod
    def get_top_venues(cls, domain: Optional[str] = None) -> list[str]:
        """获取顶会列表"""
        venues = list(cls.TOP_VENUES_GENERAL) + list(cls.TOP_VENUES_FLAGSHIP)
        if domain and domain in cls.TOP_VENUES_BY_DOMAIN:
            venues.extend(cls.TOP_VENUES_BY_DOMAIN[domain])
        elif not domain:
            for vlist in cls.TOP_VENUES_BY_DOMAIN.values():
                venues.extend(vlist)
        return [v.lower() for v in venues]

    @classmethod
    def is_top_venue(cls, venue: str, domain: Optional[str] = None) -> bool:
        """判断是否为顶会/顶刊（领域限定 + 词边界精确匹配）"""
        if not venue:
            return False
        v_lower = venue.lower()

        # 旗舰期刊特殊处理：只做精确全名匹配
        FLAGSHIP = {f.lower() for f in cls.TOP_VENUES_FLAGSHIP}
        for top in cls.get_top_venues(domain):
            if top in FLAGSHIP:
                if v_lower == top:
                    return True
            else:
                if re.search(r'\b' + re.escape(top) + r'\b', v_lower):
                    return True
        return False


config = Config()
