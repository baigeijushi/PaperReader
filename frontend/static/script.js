/**
 * PaperReader - 前端交互逻辑
 * 处理搜索表单、SSE 流式进度、结果渲染
 */

document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('searchForm');
    const searchBtn = document.getElementById('searchBtn');
    const queryInput = document.getElementById('queryInput');
    const progressSection = document.getElementById('progressSection');
    const progressFill = document.getElementById('progressFill');
    const progressPercent = document.getElementById('progressPercent');
    const progressMessage = document.getElementById('progressMessage');
    const resultsContainer = document.getElementById('resultsContainer');
    const modeRadios = document.querySelectorAll('input[name="mode"]');

    let isSearching = false;
    let selectedAuthorId = null;
    let selectedAuthorName = null;

    // 切换搜索模式时，重置作者选择
    modeRadios.forEach(r => r.addEventListener('change', () => {
        selectedAuthorId = null;
        selectedAuthorName = null;
    }));

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (isSearching) return;

        const query = queryInput.value.trim();
        if (!query) return;

        const mode = form.querySelector('input[name="mode"]:checked')?.value || 'keyword';

        // 作者模式：先消歧
        if (mode === 'author' && !selectedAuthorId) {
            await resolveAuthorDisambiguation(query);
            return;
        }

        // 执行搜索
        await doSearch(query, mode);
    });

    /**
     * 作者消歧：搜索候选作者并展示选择界面
     */
    async function resolveAuthorDisambiguation(authorName) {
        isSearching = true;
        searchBtn.disabled = true;
        searchBtn.innerHTML = '<span class="btn-icon">⏳</span><span>查找作者...</span>';
        resultsContainer.innerHTML = '';
        progressSection.classList.remove('hidden');
        setProgress(10, `正在搜索作者「${escapeHtml(authorName)}」的候选信息...`);

        try {
            const params = new URLSearchParams();
            params.append('author_name', authorName);
            // 领域过滤时需要更大范围搜索，确保有足够候选人
            const domainVal = form.querySelector('select[name="domain"]')?.value;
            params.append('limit', domainVal ? '50' : '15');
            if (domainVal) params.append('domain', domainVal);

            const resp = await fetch('/api/search-authors', {
                method: 'POST',
                body: params,
            });
            const data = await resp.json();

            progressSection.classList.add('hidden');

            if (!data.success || !data.candidates || data.candidates.length === 0) {
                resultsContainer.innerHTML = `
                    <div class="empty-state">
                        <div class="empty-icon">🔍</div>
                        <p>未找到匹配「${escapeHtml(authorName)}」的作者</p>
                        <p style="font-size:0.85rem;color:#94a3b8;">请尝试更完整的姓名或英文全拼</p>
                    </div>`;
                return;
            }

            showAuthorCandidates(data.candidates, authorName);

        } catch (err) {
            showError('作者搜索失败：' + (err.message || '网络错误'));
        } finally {
            isSearching = false;
            searchBtn.disabled = false;
            searchBtn.innerHTML = '<span class="btn-icon">🔍</span><span>开始检索</span>';
        }
    }

    /**
     * 展示作者候选列表供用户选择
     */
    function showAuthorCandidates(candidates, searchName) {
        let html = `<div class="candidate-section">
            <h3>🔎 找到 ${candidates.length} 位同名作者，请选择：</h3>
            <p class="candidate-hint">选择后系统将精确检索该作者的论文</p>`;

        candidates.forEach((c, i) => {
            const fields = (c.top_fields && c.top_fields.length > 0)
                ? c.top_fields.slice(0, 3).map(f => `<span class="field-tag">${escapeHtml(f)}</span>`).join('')
                : '';
            const hIndex = c.h_index > 0 ? `<span class="meta-badge">h-index: ${c.h_index}</span>` : '';

            html += `
            <div class="candidate-card" data-author-id="${escapeHtml(c.author_id)}" data-author-name="${escapeHtml(c.name)}">
                <div class="candidate-rank">${i + 1}</div>
                <div class="candidate-info">
                    <div class="candidate-name">${escapeHtml(c.name)}</div>
                    <div class="candidate-affiliation">🏛 ${escapeHtml(c.affiliation || '未知机构')}</div>
                    <div class="candidate-meta">
                        <span>📄 ${c.paper_count} 篇论文</span>
                        <span>📊 引用 ${(c.citation_count || 0).toLocaleString()}</span>
                        ${hIndex}
                    </div>
                    ${fields ? `<div class="candidate-fields">${fields}</div>` : ''}
                    <div class="candidate-source">数据来源：${escapeHtml(c.source)}</div>
                </div>
            </div>`;
        });

        html += `<div class="candidate-actions">
            <button class="btn-secondary" id="cancelAuthorBtn">取消</button>
        </div></div>`;

        resultsContainer.innerHTML = html;

        // 绑定点击事件
        document.querySelectorAll('.candidate-card').forEach(card => {
            card.addEventListener('click', () => {
                selectedAuthorId = card.dataset.authorId;
                selectedAuthorName = card.dataset.authorName;
                // 高亮选中
                document.querySelectorAll('.candidate-card').forEach(c => c.classList.remove('selected'));
                card.classList.add('selected');
                // 自动搜索
                doSearch(selectedAuthorName, 'author');
            });
        });

        document.getElementById('cancelAuthorBtn').addEventListener('click', () => {
            selectedAuthorId = null;
            selectedAuthorName = null;
            resultsContainer.innerHTML = '';
        });
    }

    /**
     * 执行搜索
     */
    async function doSearch(query, mode) {
        resultsContainer.innerHTML = '';
        progressSection.classList.remove('hidden');
        setProgress(0, '正在初始化...');

        const formData = new FormData(form);
        const params = new URLSearchParams();
        for (const [key, val] of formData.entries()) {
            if (val) params.append(key, val);
        }
        // 注入选定的 author_id
        if (mode === 'author' && selectedAuthorId) {
            params.set('query', selectedAuthorName);
            params.set('author_id', selectedAuthorId);
        }

        try {
            await streamSearch(params);
        } catch (err) {
            showError(err.message || '请求失败，请检查网络连接');
        } finally {
            isSearching = false;
            searchBtn.disabled = false;
            searchBtn.innerHTML = '<span class="btn-icon">🔍</span><span>开始检索</span>';
        }
    }

    /**
     * 通过 SSE 流式处理完整流程
     */
    async function streamSearch(params) {
        const resp = await fetch('/api/search-and-summarize', {
            method: 'POST',
            body: params,
        });

        if (!resp.ok) {
            throw new Error(`服务器错误 (${resp.status})`);
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let totalPapers = 0;
        let currentPaper = 0;

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            let eventType = 'message';
            for (const line of lines) {
                if (line.startsWith('event: ')) {
                    eventType = line.slice(7).trim();
                    continue;
                }
                if (line.startsWith('data: ')) {
                    const dataStr = line.slice(6);
                    try {
                        const data = JSON.parse(dataStr);
                        handleSSEEvent(eventType, data);
                    } catch (e) {
                        console.warn('JSON parse error:', e);
                    }
                }
            }
        }
    }

    /**
     * 处理 SSE 事件
     */
    function handleSSEEvent(eventType, data) {
        switch (eventType) {
            case 'progress':
                handleProgress(data);
                break;
            case 'summary':
                handleSummary(data);
                break;
            case 'complete':
                handleComplete(data);
                break;
            case 'error':
                showError(data.message);
                break;
        }
    }

    function handleProgress(data) {
        const stage = data.stage;
        setProgressMessage(data.message);

        switch (stage) {
            case 'searching':
                setProgress(5, data.message);
                break;
            case 'searched':
                totalPapers = data.total || 0;
                setProgress(15, data.message);
                break;
            case 'ranking':
                setProgress(25, data.message);
                break;
            case 'ranked':
                setProgress(30, data.message);
                break;
            case 'summarizing':
                currentPaper = data.current || 0;
                totalPapers = data.total || totalPapers;
                // 30%~95% 用于摘要阶段
                const pct = totalPapers > 0
                    ? 30 + Math.round((currentPaper / totalPapers) * 65)
                    : 50;
                setProgress(pct, data.message);
                break;
        }
    }

    function handleSummary(data) {
        // 实时渲染单篇论文摘要
        appendPaperCard(data);
    }

    function handleComplete(data) {
        setProgress(100, data.message);
        // 2秒后隐藏进度条
        setTimeout(() => {
            progressSection.classList.add('hidden');
        }, 2000);
    }

    function setProgress(pct, msg) {
        progressFill.style.width = `${pct}%`;
        progressPercent.textContent = `${pct}%`;
        if (msg) setProgressMessage(msg);
    }

    function setProgressMessage(msg) {
        progressMessage.textContent = msg;
    }

    function showError(msg) {
        progressSection.classList.add('hidden');
        resultsContainer.innerHTML = `
            <div class="error-state">⚠️ ${escapeHtml(msg)}</div>
        `;
    }

    /**
     * 渲染单篇论文卡片
     */
    function appendPaperCard(paper) {
        const rank = paper.rank || 0;
        const rankClass = rank === 1 ? 'rank-1' : rank === 2 ? 'rank-2' : rank === 3 ? 'rank-3' : 'rank-other';

        // 内容来源标签
        const sourceLabels = {
            'pdf': ['source-pdf', '📄 全文解析'],
            'abstract': ['source-abstract', '📝 仅摘要'],
            'arxiv_abstract': ['source-arxiv', '📋 arXiv摘要'],
        };
        const [sourceClass, sourceText] = sourceLabels[paper.content_source] || ['source-abstract', '📝 摘要'];

        // 引用数徽章
        const citationHtml = paper.citation_count > 0
            ? `<span class="citation-badge">📊 引用 ${paper.citation_count}</span>`
            : '';

        const card = document.createElement('div');
        card.className = 'paper-card';
        card.innerHTML = `
            <div class="paper-header">
                <span class="paper-rank ${rankClass}">#${rank}</span>
                <span class="paper-title">
                    ${paper.url ? `<a href="${escapeHtml(paper.url)}" target="_blank" rel="noopener">${escapeHtml(paper.title)}</a>` : escapeHtml(paper.title)}
                </span>
            </div>
            <div class="paper-meta">
                <span>👤 ${escapeHtml((paper.authors || []).slice(0, 3).join(', '))}${paper.authors && paper.authors.length > 3 ? ' 等' : ''}</span>
                <span>📅 ${paper.year || '未知'}</span>
                ${paper.venue ? `<span>📰 ${escapeHtml(paper.venue)}</span>` : ''}
                ${citationHtml}
            </div>
            <span class="content-source-tag ${sourceClass}">${sourceText}</span>
            <div class="paper-summary">${renderMarkdown(paper.summary || '')}</div>
        `;

        resultsContainer.appendChild(card);
        card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    /**
     * 简易 Markdown 渲染
     */
    function renderMarkdown(text) {
        if (!text) return '<p style="color:#94a3b8;">摘要生成中...</p>';

        let html = escapeHtml(text);

        // 粗体
        html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

        // 标题
        html = html.replace(/^### (.+)$/gm, '<h4>$1</h4>');
        html = html.replace(/^## (.+)$/gm, '<h3>$1</h3>');

        // 无序列表
        html = html.replace(/^- (.+)$/gm, '<li>$1</li>');
        html = html.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');

        // 换行
        html = html.replace(/\n\n/g, '</p><p>');
        html = html.replace(/\n/g, '<br>');

        return `<p>${html}</p>`;
    }

    function escapeHtml(str) {
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }
});
