'use strict';

(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n, digits = 2) => Number.isFinite(Number(n)) && n !== null && n !== undefined ? Number(n).toLocaleString('zh-CN', { maximumFractionDigits: digits }) : '—';
  const compact = (n) => { if (n === null || n === undefined) return '—'; const v = Number(n); return v >= 1e6 ? `${fmt(v / 1e6, 2)}M` : v >= 1e4 ? `${fmt(v / 1e3, 1)}k` : fmt(v, 0); };
  const fitValue = (value, log10) => value !== null && value !== undefined ? fmt(value) : log10 !== null && log10 !== undefined && Number.isFinite(Number(log10)) ? `10^${fmt(log10, 2)}` : '—';
  const short = (s, max = 22) => { const str = String(s ?? '—'); return str.length > max ? `${str.slice(0, Math.ceil(max / 2))}…${str.slice(-Math.floor(max / 2))}` : str; };
  const profileNames = { balanced: '平衡因子', close: '相近因子', small: '较小因子', smooth: 'p − 1 光滑' };
  const statusNames = { queued: '排队中', running: '计算中', completed: '已完成', failed: '任务失败', cancelled: '已停止', factored: '分解成功', prime: '素性检查通过', exhausted: '预算耗尽', not_found: '未找到因子', timeout: '时间预算耗尽' };
  const algorithms = {
    adaptive: { name: '自适应调度', description: '根据样本结构与剩余预算组合分解方法，返回每次尝试的真实记录。' },
    round_robin: { name: '轮转调度', description: '为候选方法分配阶段预算并轮转尝试；总时间与操作预算仍然生效。' },
    trial: { name: '试除法', description: '依次检验小整数是否整除 n，适合作为基线及发现很小的因子。' },
    fermat: { name: 'Fermat 分解', description: '寻找 n = a² − b²，在两个素因子非常接近时通常表现较好。' },
    rho: { name: 'Pollard ρ', description: '通过模迭代序列的碰撞与最大公因数寻找因子，可选择 Brent 优化。' },
    pminus1: { name: 'Pollard p − 1', description: '利用素因子 p 的 p − 1 为 B₁ 光滑数的结构；效果高度依赖样本。' },
    pplus1: { name: 'Williams p + 1', description: '利用 Lucas 序列与素因子 p 的 p + 1 光滑结构，参数选择会影响结果。' },
    ecm: { name: '椭圆曲线法 ECM', description: '在复合模数上进行椭圆曲线运算，利用不可逆分母寻找因子。本项目实现第一阶段。' },
    qs: { name: '二次筛法 QS', description: '收集光滑关系、构建指数奇偶矩阵并寻找平方同余；本项目为基础教学实现。' },
  };
  const nameOf = (id) => algorithms[id]?.name || String(id ?? '—');
  const state = { page: 'single', singleId: null, batchId: null, singleToken: 0, batchToken: 0, single: null, batch: null, operations: [], position: 0, playing: null, view: 'arithmetic', selectedEvent: null, lastGenerated: null };
  const colors = ['#228b76', '#7184ad', '#c28e50', '#7c9e59', '#a27998', '#5d9da5', '#b96a62', '#526f4a', '#a9a265'];
  let toastTimer;

  async function api(url, options = {}) {
    const response = await fetch(url, { ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } });
    const type = response.headers.get('Content-Type') || '';
    const data = type.includes('json') ? await response.json() : { error: await response.text() };
    if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : data.message || `请求失败（${response.status}）`);
    return data;
  }
  const post = (url, body) => api(url, { method: 'POST', body: JSON.stringify(body) });
  function message(error) { $('global-message').textContent = error?.message || String(error); $('global-message').classList.remove('hidden'); }
  function clearMessage() { $('global-message').classList.add('hidden'); }
  function toast(text) { $('toast').textContent = text; $('toast').classList.remove('hidden'); clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.add('hidden'), 3500); }
  function setChip(id, status) { const el = $(id); el.textContent = statusNames[status] || status; el.className = `status-chip ${status === 'factored' || status === 'completed' ? 'success' : status === 'running' || status === 'queued' ? 'running' : status === 'failed' ? 'danger' : status === 'exhausted' || status === 'not_found' || status === 'cancelled' ? 'warning' : 'neutral'}`; }
  function checked(container) { return [...$(container).querySelectorAll('input:checked')].map((n) => n.value); }
  function switchPage(page, scroll = true) {
    if (!['single', 'batch', 'help'].includes(page)) page = 'single';
    state.page = page;
    document.querySelectorAll('.page').forEach((el) => el.classList.toggle('active', el.id === `page-${page}`));
    document.querySelectorAll('[data-page]').forEach((el) => el.classList.toggle('active', el.dataset.page === page));
    $('page-crumb').textContent = { single: '单次分解', batch: '批量实验', help: '方法与帮助' }[page];
    history.replaceState(null, '', `#${page}`);
    if (scroll) window.scrollTo({ top: 0, behavior: 'auto' });
  }
  function updateBits() {
    const value = $('n-input').value.trim();
    if (!/^\d+$/.test(value) || value.length > 2000) { $('n-bits').textContent = '请输入有效十进制正整数'; return; }
    try { const n = BigInt(value); $('n-bits').textContent = `${n.toString(2).length} bit · ${n.toString().length} 位十进制数`; } catch { $('n-bits').textContent = '输入格式不正确'; }
  }
  function positiveInteger(value, label) { if (!/^\d+$/.test(value) || BigInt(value) < 2n) throw new Error(`${label}必须是大于 1 的十进制整数。`); return BigInt(value).toString(); }
  function exportLinks(prefix, id) {
    const base = `/api/jobs/${encodeURIComponent(id)}/export?format=`;
    if (prefix === 'single') { $('export-json').href = base + 'json'; $('export-trace').href = base + 'jsonl'; $('export-report').href = base + 'report'; $('single-exports').classList.remove('hidden'); }
    else { $('batch-export-csv').href = base + 'csv'; $('batch-export-json').href = base + 'json'; $('batch-export-report').href = base + 'report'; $('batch-exports').classList.remove('hidden'); }
  }
  function busy(kind, yes) {
    $(`run-${kind}`).disabled = yes;
    $(`cancel-${kind}`).classList.toggle('hidden', !yes);
    if (kind === 'single') { $('single-progress').classList.toggle('hidden', !yes); $('generate-button').disabled = yes; }
    else $('batch-progress').classList.toggle('hidden', !yes);
  }
  async function poll(kind, id, token) {
    let transientErrors = 0;
    while (state[`${kind}Token`] === token) {
      try {
        const job = await api(`/api/jobs/${encodeURIComponent(id)}`);
        transientErrors = 0;
        if (state[`${kind}Token`] !== token) return;
        setChip(`${kind}-status`, job.status);
        if (kind === 'batch' && job.progress) {
          const done = Number(job.progress.done || 0), total = Number(job.progress.total || 0);
          $('batch-progress-text').textContent = `${done} / ${total}`;
          $('batch-progress-fill').style.width = `${total ? Math.min(100, done / total * 100) : 0}%`;
        }
        if (['completed', 'cancelled', 'failed'].includes(job.status)) {
          busy(kind, false);
          if (job.error) message(new Error(typeof job.error === 'string' ? job.error : JSON.stringify(job.error)));
          if (job.result) { if (kind === 'single') renderSingle(job.result); else renderBatch(job.result); exportLinks(kind, id); }
          else if (kind === 'single') $('factor-result').innerHTML = `<div class="empty-result"><div class="empty-symbol">∅</div><h3>${esc(statusNames[job.status] || job.status)}</h3><p>${esc(job.error || '本任务没有可显示的结果。')}</p></div>`;
          return;
        }
      } catch (error) {
        transientErrors += 1;
        if (transientErrors >= 5) { busy(kind, false); message(new Error(`暂时无法读取任务：${error.message}。任务可能仍在后台计算，可从实验记录重新打开。`)); return; }
      }
      await new Promise((resolve) => setTimeout(resolve, 450));
    }
  }
  async function runSingle(event) {
    event.preventDefault(); clearMessage();
    try {
      const n = positiveInteger($('n-input').value.trim(), '待分解整数');
      const payload = { n, algorithm: $('algorithm').value, time_limit: Number($('time-limit').value), max_ops: Number($('max-ops').value), seed: Number($('seed').value), trace_mode: $('trace-mode').value, params: { B1: Number($('b1').value), curves: Number($('curves').value), brent: $('brent').checked } };
      pauseReplay(); busy('single', true); setChip('single-status', 'queued'); $('single-exports').classList.add('hidden');
      const job = await post('/api/jobs', payload); state.singleId = job.id; const token = ++state.singleToken;
      poll('single', job.id, token);
    } catch (error) { busy('single', false); setChip('single-status', 'failed'); message(error); }
  }
  async function cancel(kind) {
    const id = state[`${kind}Id`]; if (!id) return;
    try { $(`cancel-${kind}`).disabled = true; await post(`/api/jobs/${encodeURIComponent(id)}/cancel`, {}); toast('停止请求已发送，正在收集已完成的数据。'); } catch (error) { message(error); } finally { $(`cancel-${kind}`).disabled = false; }
  }
  function renderSingle(result) {
    state.single = result; state.selectedEvent = null; pauseReplay(); setChip('single-status', result.status);
    const n = String(result.n ?? ''), factors = result.factors || [];
    if (result.status === 'factored' && factors.length >= 2) {
      let proof = false;
      try { proof = factors.reduce((p, q) => p * BigInt(String(q)), 1n) === BigInt(n); } catch { /* Display the supplied result without a false verification. */ }
      $('factor-result').className = 'factor-result';
      $('factor-result').innerHTML = `<div class="result-n" title="${esc(n)}">n = ${esc(n)}</div><div class="factor-equation">${factors.map((p, i) => `<span class="factor-box"><small>${i === 0 ? '因子 p' : i === 1 ? '因子 q' : `因子 ${i + 1}`}</small>${esc(p)}</span>`).join('<span class="equation-sign">×</span>')}</div><div class="proof-line">${proof ? '✓ 已校验所有因子乘积等于输入 n' : '因子乘积校验未通过，请检查导出数据'}</div>`;
    } else {
      const explanation = { prime: '素性检查通过。本平台的大整数素性判断采用概率测试；请查看导出结果中的判定信息。', exhausted: '已达到实验预算。可以增加预算或使用适合样本结构的算法；这不能证明整数难以分解。', not_found: '本次尝试没有找到非平凡因子。可更换算法、种子或增加预算继续实验。', cancelled: '任务已停止。以下指标和追踪保留了实际完成的计算。' };
      $('factor-result').className = 'factor-result'; $('factor-result').innerHTML = `<div class="result-n">n = ${esc(n)}</div><h3>${esc(statusNames[result.status] || result.status)}</h3><p class="result-explanation">${esc(result.reason || result.message || explanation[result.status] || '请结合操作记录与导出数据查看本次计算的完整状态。')}</p>`;
    }
    const metrics = result.metrics || {}, counts = metrics.counts || {};
    $('metric-time').innerHTML = `${fmt(result.elapsed_ms)}<small> ms</small>`;
    $('metric-ops').textContent = compact(metrics.operations);
    $('metric-mults').textContent = compact(['mul', 'sqr', 'mulmod', 'sqrmod'].reduce((s, k) => s + Number(counts[k] || 0), 0));
    const bytes = metrics.estimated_peak_bytes;
    $('metric-memory').innerHTML = bytes === null || bytes === undefined ? '—' : Number(bytes) < 1024 ? `${fmt(Number(bytes), 0)}<small> B</small>` : `${fmt(Number(bytes) / 1024, 1)}<small> KiB</small>`;
    $('result-detail').classList.remove('hidden');
    $('result-detail').innerHTML = `<span>${esc(nameOf(result.algorithm))} · ${fmt(result.bits, 0)} bit</span><span>算术耗时 ${fmt(result.arithmetic_ms)} ms</span><span>追踪开销 ${fmt(metrics.trace_overhead_ms)} ms</span><span>种子 ${esc(result.seed ?? '—')}</span><span>后端 ${esc(result.backend ?? '本地')}</span><span title="${esc(Object.entries(counts).map(([k, v]) => `${k}: ${v}`).join(' · '))}">gcd ${fmt(counts.gcd ?? 0, 0)} · powmod ${fmt(counts.powmod ?? 0, 0)}</span>`;
    const all = new Map();
    (result.trace || []).forEach((op, i) => all.set(String(op.op_id ?? `t${i}`), op));
    (result.events || []).forEach((e, i) => { if (e.operation && typeof e.operation === 'object') { const op = e.operation; const id = String(op.op_id ?? e.op_id ?? `e${i}`); if (!all.has(id)) all.set(id, { ...op, op_id: op.op_id ?? e.op_id, event_record: true }); } });
    state.operations = [...all.values()].sort((a, b) => Number(a.op_id || 0) - Number(b.op_id || 0));
    state.position = Math.max(0, state.operations.length - 1);
    $('trace-count').textContent = `${fmt((result.trace || []).length, 0)} 条操作 · ${fmt((result.events || []).length, 0)} 个事件`;
    $('replay-range').max = String(Math.max(0, state.operations.length - 1));
    for (const id of ['replay-range', 'replay-toggle', 'replay-step']) $(id).disabled = state.operations.length === 0;
    $('trace-notice').textContent = `${result.trace_mode === 'off' ? '本次已关闭逐操作追踪；关键算法事件可能仍可显示。' : result.trace_mode === 'full' ? '本次使用完整记录模式。' : '本次使用采样模式，仅记录部分操作和关键事件。'}${result.trace_truncated ? ' 有操作未写入主 trace（采样或记录上限）。' : ''} 操作计数独立于记录条数；事件附带的操作快照可用于定位采样间隙。`;
    updateTraceFilters(); renderTraceTable(); renderAttempts(result.attempts || []); renderReplay();
  }
  function renderAttempts(attempts) {
    $('attempts-card').classList.toggle('hidden', !attempts.length);
    $('attempts-list').innerHTML = attempts.map((a, i) => `<div class="attempt-row"><span class="attempt-number">${String(i + 1).padStart(2, '0')}</span><div>${esc(nameOf(a.algorithm || a.id || a.name))}<span class="attempt-details"> · ${esc(statusNames[a.status] || a.status || '')}</span><div class="attempt-details">${a.operations !== undefined ? `${fmt(a.operations, 0)} 次操作` : a.metrics?.operations !== undefined ? `${fmt(a.metrics.operations, 0)} 次操作` : ''}${a.reason ? ` · ${esc(a.reason)}` : ''}</div></div><span class="attempt-time">${fmt(a.elapsed_ms)} ms</span></div>`).join('');
  }
  function updateTraceFilters() {
    const traces = state.single?.trace || [];
    $('trace-algorithm').innerHTML = '<option value="all">全部算法</option>' + [...new Set(traces.map((r) => r.algorithm).filter(Boolean))].map((id) => `<option value="${esc(id)}">${esc(nameOf(id))}</option>`).join('');
    $('trace-operation').innerHTML = '<option value="all">全部操作</option>' + [...new Set(traces.map((r) => r.op).filter(Boolean))].map((op) => `<option value="${esc(op)}">${esc(op)}</option>`).join('');
  }
  function renderTraceTable() {
    const traces = state.single?.trace || [], alg = $('trace-algorithm').value, operation = $('trace-operation').value;
    const filtered = traces.filter((r) => (alg === 'all' || r.algorithm === alg) && (operation === 'all' || r.op === operation));
    $('trace-table-count').textContent = `${fmt(filtered.length, 0)} 条`;
    const current = state.operations[state.position];
    $('trace-tbody').innerHTML = filtered.slice(0, 500).map((r) => { const index = state.operations.findIndex((x) => x === r || String(x.op_id) === String(r.op_id)); return `<tr data-index="${index}" tabindex="0" class="${current && current.op_id === r.op_id ? 'selected' : ''}"><td class="mono">${esc(r.op_id)}</td><td>${esc(nameOf(r.algorithm))}</td><td class="mono">${esc(r.op)}</td><td class="mono">${esc(r.a_bits ?? '—')} / ${esc(r.b_bits ?? '—')} / ${esc(r.result_bits ?? '—')}</td><td class="mono">${fmt(Number(r.duration_ns || 0) / 1000, 2)} µs</td></tr>`; }).join('') || '<tr><td colspan="5" class="table-empty">当前筛选没有操作记录</td></tr>';
  }
  function selectedOperation() {
    const event = state.selectedEvent;
    const op = event?.operation || state.operations[state.position];
    if (!op && !event) { $('selected-operation').textContent = '选择一条操作记录，查看操作数、结果与计时。'; return; }
    const eventInfo = event ? `<div>事件 ${esc(event.kind || event.type || '记录')} · ${esc(event.algorithm || state.view)}${event.relation_op_id !== undefined ? ` · <button type="button" class="text-button" data-operation-id="${esc(event.relation_op_id)}">关系操作 #${esc(event.relation_op_id)} ↗</button>` : ''}${event.kind === 'eliminate' ? ' · GF(2) 记账步骤' : ''}</div>` : '';
    const header = op ? `#${esc(op.op_id ?? event?.op_id ?? '—')} · ${esc(nameOf(op.algorithm))} · ${esc(op.op || '操作')} · ${fmt(Number(op.duration_ns || 0) / 1000, 3)} µs · ${fmt(op.elapsed_ms)} ms` : '该事件未关联操作快照';
    const values = op ? ['a', 'b', 'result'].filter((k) => op[k] !== undefined && op[k] !== null).map((k) => `<div>${k} = ${esc(op[k])}</div>`).join('') : '';
    const fields = event ? Object.entries(event).filter(([k]) => !['operation', 'op_id', 'algorithm', 'kind'].includes(k)).map(([k, v]) => `<div>${esc(k)} = ${esc(typeof v === 'object' ? JSON.stringify(v) : v)}</div>`).join('') : '';
    $('selected-operation').innerHTML = `${eventInfo}<div>${header}${op?.event_record ? ' · 事件操作快照' : ''}</div>${values || fields ? `<div class="operation-values">${values}${fields}</div>` : ''}`;
  }
  function pauseReplay() { if (state.playing) clearInterval(state.playing); state.playing = null; $('replay-toggle').textContent = '▶'; $('replay-toggle').setAttribute('aria-label', '播放追踪'); }
  function renderReplay() {
    $('replay-range').value = String(state.position);
    $('replay-position').textContent = state.operations.length ? `${state.position + 1} / ${state.operations.length}` : '0 / 0';
    selectedOperation(); renderVisual();
    document.querySelectorAll('#trace-tbody tr.selected').forEach((r) => r.classList.remove('selected'));
    document.querySelector(`#trace-tbody tr[data-index="${state.position}"]`)?.classList.add('selected');
  }
  function selectOperation(index) { if (index < 0 || index >= state.operations.length) return; pauseReplay(); state.position = index; state.selectedEvent = null; renderReplay(); }
  function selectEvent(index) { const event = state.single?.events?.[index]; if (!event) return; pauseReplay(); state.selectedEvent = event; const indexOf = state.operations.findIndex((op) => String(op.op_id) === String(event.op_id ?? event.operation?.op_id)); if (indexOf >= 0) state.position = indexOf; renderReplay(); }
  function emptyVisual(title, text) { return `<div class="visual-empty-note"><b>${esc(title)}</b><span>${esc(text)}</span></div>`; }
  function svgAxis(maxX, maxY, yLabel, xLabel = '操作 ID', width = 640, height = 215) {
    const left = 47, right = width - 19, top = 24, bottom = height - 36;
    let svg = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(yLabel)}轨迹"><text x="${left}" y="12" class="svg-legend">${esc(yLabel)}</text>`;
    for (let i = 0; i <= 4; i++) { const y = bottom - (bottom - top) * i / 4; svg += `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}" stroke="#e9eee2" stroke-dasharray="3 4"/><text x="${left - 7}" y="${y + 3}" text-anchor="end" class="svg-label">${esc(fmt(maxY * i / 4, maxY > 10 ? 0 : 2))}</text>`; }
    for (let i = 0; i <= 4; i++) { const x = left + (right - left) * i / 4; svg += `<text x="${x}" y="${bottom + 17}" text-anchor="middle" class="svg-label">${esc(compact(maxX * i / 4))}</text>`; }
    svg += `<text x="${right}" y="${height - 3}" text-anchor="end" class="svg-legend">${esc(xLabel)}</text>`;
    return { svg, left, right, top, bottom, x: (v) => left + (right - left) * v / (maxX || 1), y: (v) => bottom - (bottom - top) * v / (maxY || 1) };
  }
  function renderArithmetic() {
    const records = state.operations;
    if (!records.length) return emptyVisual('尚无算术追踪', '运行实验并启用追踪后，显示实际记录的操作数位宽。');
    const maxX = Math.max(1, ...records.map((r, i) => Number(r.op_id ?? i + 1))), maxY = Math.max(1, ...records.map((r) => Math.max(Number(r.a_bits || 0), Number(r.result_bits || 0))));
    const a = svgAxis(maxX, maxY, '操作数位宽 / bit');
    const current = records[state.position];
    const visible = records.slice(0, state.position + 1); const stride = Math.max(1, Math.ceil(visible.length / 500)); const points = visible.filter((_, i) => i % stride === 0 || i === visible.length - 1);
    const path = (key) => points.filter((r) => r[key] !== undefined).map((r, i) => `${i ? 'L' : 'M'}${a.x(Number(r.op_id || 0)).toFixed(2)},${a.y(Number(r[key] || 0)).toFixed(2)}`).join(' ');
    a.svg += `<path d="${path('a_bits')}" fill="none" stroke="#b6c8a6" stroke-width="1.4"/><path d="${path('result_bits')}" fill="none" stroke="#428c67" stroke-width="1.7"/>`;
    if (current) { const x = a.x(Number(current.op_id || 0)); a.svg += `<line x1="${x}" x2="${x}" y1="${a.top}" y2="${a.bottom}" stroke="#658e57" stroke-dasharray="3 3"/><circle cx="${x}" cy="${a.y(Number(current.result_bits || 0))}" r="4" fill="#347d57" stroke="white" stroke-width="2"/>`; }
    a.svg += '<rect x="450" y="8" width="10" height="3" fill="#b6c8a6"/><text x="465" y="12" class="svg-legend">操作数 A</text><rect x="530" y="8" width="10" height="3" fill="#428c67"/><text x="545" y="12" class="svg-legend">结果</text></svg>';
    return a.svg;
  }
  function eventsFor(kind) {
    const currentId = state.operations[state.position]?.op_id;
    return (state.single?.events || []).map((event, index) => ({ ...event, _index: index })).filter((event) => (event.algorithm === kind || String(event.kind || event.type || '').toLowerCase().includes(kind)) && (currentId === undefined || event.op_id === undefined || Number(event.op_id) <= Number(currentId)));
  }
  function renderRho() {
    const events = eventsFor('rho');
    const values = events.filter((e) => e.x !== undefined || e.y !== undefined);
    if (!values.length) return events.length ? renderEventTiles(events, 'ρ') : emptyVisual('尚无 ρ 迭代事件', '选择 Pollard ρ 或包含该算法的调度任务。此处仅显示被记录的真实状态。');
    let n; try { n = BigInt(state.single.n); } catch { return renderEventTiles(values, 'ρ'); }
    const norm = (v) => { try { return Number((BigInt(String(v)) * 1000000n) / (n || 1n)) / 1000000; } catch { return null; } };
    const maxX = Math.max(1, ...values.map((e, i) => Number(e.iteration ?? e.iter ?? e.step ?? i + 1)));
    const a = svgAxis(maxX, 1, '状态值 / n（归一化）', '已记录迭代序号');
    ['x', 'y'].forEach((key, c) => { let first = true; const path = values.map((e, i) => { const v = norm(e[key]); if (v === null) return ''; const p = `${first ? 'M' : 'L'}${a.x(Number(e.iteration ?? e.iter ?? e.step ?? i + 1)).toFixed(2)},${a.y(Math.min(1, Math.max(0, v))).toFixed(2)}`; first = false; return p; }).join(' '); a.svg += `<path d="${path}" fill="none" stroke="${c ? '#9baf79' : '#3d8867'}" stroke-width="1.5"/>`; });
    const gcdKind = (e) => { try { const g = BigInt(String(e.gcd ?? e.g ?? 1)); return g === n ? 'collision' : g > 1n && g < n ? 'factor' : ''; } catch { return ''; } };
    values.filter((e, i) => gcdKind(e) || i % Math.max(1, Math.ceil(values.length / 100)) === 0).forEach((e, i) => { const v = norm(e.x ?? e.y); if (v === null) return; const xi = values.indexOf(e), hit = gcdKind(e); const x = a.x(Number(e.iteration ?? e.iter ?? e.step ?? xi + 1)), y = a.y(v); a.svg += `<circle data-event="${e._index}" tabindex="0" role="button" aria-label="迭代事件 ${xi + 1}${hit === 'factor' ? '，命中非平凡因子' : hit === 'collision' ? '，全碰撞 gcd 等于 n' : ''}" cx="${x}" cy="${y}" r="${hit ? 5 : 3}" fill="${hit === 'factor' ? '#ba6954' : hit === 'collision' ? '#c29b4e' : '#3d8867'}" stroke="${hit ? '#ffffff' : 'none'}" stroke-width="1.5" style="cursor:pointer"><title>${esc(JSON.stringify({ x: e.x, y: e.y, gcd: e.gcd ?? e.g, iteration: e.iteration, state: hit === 'factor' ? 'nontrivial factor' : hit === 'collision' ? 'gcd = n; collision' : 'iterating' }))}</title></circle>${hit ? `<text x="${Math.min(a.right - 42, Math.max(a.left, x + 7))}" y="${Math.max(a.top + 9, y - 9)}" class="svg-label" style="fill:${hit === 'factor' ? '#a35b49' : '#aa8337'}">${hit === 'factor' ? '1 &lt; gcd &lt; n' : 'gcd = n'}</text>` : ''}`; });
    a.svg += '<text x="440" y="12" class="svg-legend">深绿 x · 浅绿 y · 红 因子 · 金 全碰撞</text></svg>';
    return a.svg;
  }
  function renderEventTiles(events, label) {
    return `<div class="event-grid">${events.slice(-80).map((e, i) => { const hit = String(e.kind || '').includes('factor') || (e.factor !== undefined && String(e.factor) !== '1'); const number = e.curve ?? e.curve_index ?? e.curve_id ?? e.index ?? i + 1; return `<button type="button" class="event-tile ${hit ? 'hit' : ''} ${state.selectedEvent && state.selectedEvent === state.single.events[e._index] ? 'selected' : ''}" data-event="${e._index}"><span>${esc(label)} · ${esc(e.kind || e.type || '记录')}</span><strong>${esc(typeof number === 'object' ? i + 1 : number)}</strong><span>${e.factor ? `因子 ${esc(short(e.factor, 14))}` : e.B1 !== undefined ? `B₁ = ${esc(e.B1)}` : e.stage !== undefined ? `阶段 ${esc(e.stage)}` : `操作 #${esc(e.op_id ?? '—')}`}</span></button>`; }).join('')}</div>`;
  }
  function parityOf(event) {
    const p = event.parity ?? event.parity_vector ?? event.parity_mask ?? event.mask ?? event.relation?.parity;
    if (Array.isArray(p)) return p.map((v) => Number(v) & 1);
    if (p !== undefined && p !== null) { try { let mask = BigInt(String(p)); const out = []; do { out.push(Number(mask & 1n)); mask >>= 1n; } while (mask > 0n && out.length < 300); return out; } catch { return null; } }
    return null;
  }
  function renderQs() {
    const events = eventsFor('qs'), relations = events.filter((e) => (e.kind === 'relation' || Array.isArray(e.exponents)) && parityOf(e));
    if (!relations.length) return events.length ? renderEventTiles(events, 'QS') : emptyVisual('尚无 QS 关系记录', '选择二次筛法后，此处将呈现真实关系的指数奇偶矩阵。');
    const base = events.find((e) => Array.isArray(e.bases))?.bases || events.find((e) => Array.isArray(e.factor_base))?.factor_base || state.single?.factor_base || [];
    const all = relations.map((e) => ({ event: e, parity: parityOf(e) }));
    const cols = Math.min(30, Math.max(base.length, ...all.map((r) => r.parity.length))), rows = all.slice(-Math.min(25, all.length));
    const eliminates = events.filter((e) => e.kind === 'eliminate' && parityOf(e)), eliminationRows = eliminates.slice(-16).map((event) => ({ event, parity: parityOf(event) }));
    const header = `<div class="matrix-columns" style="grid-template-columns:repeat(${cols},18px)">${Array.from({ length: cols }, (_, i) => `<span title="因子基 ${esc(base[i] ?? `列 ${i}`)}">${esc(short(base[i] ?? i, 4))}</span>`).join('')}</div>`;
    const matrix = (source, elimination = false) => `<div class="matrix-wrap"><div class="matrix-labels">${elimination ? '行 / 主元' : '关系'}<br>${source.map((r) => `<button class="text-button" data-event="${r.event._index}" title="${esc(elimination ? `关系 R${Number(r.event.row) + 1}，主元列 ${r.event.pivot}，parity=${r.event.parity}，来源操作 #${r.event.relation_op_id ?? r.event.op_id}` : `x=${r.event.x ?? '—'}, Q(x)=${r.event.q ?? r.event.Q ?? r.event.value ?? '—'}`)}">${elimination ? `R${Number(r.event.row) + 1} / ${r.event.pivot}` : `R${Number(r.event.row ?? relations.indexOf(r.event)) + 1}`}</button><br>`).join('')}</div><div>${header}<div class="matrix-grid" style="grid-template-columns:repeat(${cols},18px)">${source.map((r) => Array.from({ length: cols }, (_, i) => `<button class="matrix-cell ${(r.parity[i] || 0) % 2 ? 'one' : ''} ${elimination && Number(r.event.pivot) === i ? 'pivot' : ''}" data-event="${r.event._index}" aria-label="${elimination ? '消元步骤' : '关系'}，列 ${i}，奇偶值 ${r.parity[i] || 0}" title="${elimination && Number(r.event.pivot) === i ? '当前主元 · ' : ''}奇偶值 ${r.parity[i] || 0}"></button>`).join('')).join('')}</div></div><div class="matrix-legend">■ 奇数指数<br>□ 偶数指数${elimination ? '<br>边框：当前主元' : ''}<br>实际记录 ${elimination ? eliminates.length : all.length} ${elimination ? '步' : '条关系'}<br>显示末 ${source.length} 行<br>最多 30 列</div></div>`;
    return `<div class="qs-panels"><div class="matrix-panel-heading">关系指数奇偶矩阵 <span>真实光滑关系</span></div>${matrix(rows)}<div class="matrix-panel-heading">GF(2) 消元状态 <span>记录的 XOR 前状态 · 位掩码记账</span></div>${eliminationRows.length ? matrix(eliminationRows, true) : '<p class="matrix-empty">当前回放位置尚无消元事件。</p>'}<div class="matrix-footer">点击单元格查看原始 parity、pivot 与来源关系操作。消元位掩码不计入代理大整数算术次数。</div></div>`;
  }
  function renderVisual() {
    if (state.view === 'arithmetic') { $('visual-caption').textContent = '实际记录 · 操作数位宽'; $('visual-stage').innerHTML = renderArithmetic(); }
    else if (state.view === 'rho') { $('visual-caption').textContent = '真实迭代 · 点击状态点'; $('visual-stage').innerHTML = renderRho(); }
    else if (state.view === 'ecm') { $('visual-caption').textContent = '曲线 / 阶段事件 · 点击查看'; const events = eventsFor('ecm'); $('visual-stage').innerHTML = events.length ? renderEventTiles(events, 'ECM') : emptyVisual('尚无 ECM 曲线事件', '运行 ECM 后查看实际曲线参数、阶段进度与命中因子；不构造虚拟群阶树。'); }
    else { $('visual-caption').textContent = '真实关系 · 指数奇偶矩阵'; $('visual-stage').innerHTML = renderQs(); }
  }
  async function runBatch(event) {
    event.preventDefault(); clearMessage();
    const bits = checked('batch-bits').map(Number), profiles = checked('batch-profiles'), algs = checked('batch-algorithms');
    if (!bits.length || !profiles.length || !algs.length) { message(new Error('请至少选择一个位数、一种样本结构和一个算法。')); return; }
    try {
      busy('batch', true); setChip('batch-status', 'queued'); $('batch-exports').classList.add('hidden'); $('batch-progress-text').textContent = '准备实验…'; $('batch-progress-fill').style.width = '0%';
      const job = await post('/api/jobs', { kind: 'batch', bits, profiles, repeats: Number($('batch-repeats').value), algorithms: algs, time_limit: Number($('batch-time').value), max_ops: Number($('batch-ops').value), seed: Number($('batch-seed').value), trace_mode: 'off' });
      state.batchId = job.id; const token = ++state.batchToken; poll('batch', job.id, token);
    } catch (error) { busy('batch', false); setChip('batch-status', 'failed'); message(error); }
  }
  function renderBatch(result) {
    state.batch = result; const summary = Array.isArray(result.summary) ? result.summary : result.summary?.groups || [];
    const rows = result.rows || []; $('batch-row-count').textContent = `${fmt(rows.length, 0)} 次运行`;
    $('batch-tbody').innerHTML = summary.map((s) => `<tr><td>${esc(nameOf(s.algorithm))}</td><td class="mono">${fmt(s.bits, 0)}</td><td>${esc(profileNames[s.profile] || s.profile)}</td><td class="mono">${fmt(s.successes, 0)} / ${fmt(s.runs, 0)} <span style="color:#a4af98">(${fmt(Number(s.success_rate || 0) * 100, 1)}%)</span>${s.censored_runs !== undefined ? `<div style="font-size:8px;color:#9ba88e">预算截断 ${fmt(s.censored_runs, 0)} 次</div>` : ''}</td><td class="mono">${fmt(s.median_ms)} ms</td><td class="mono">${fmt(s.t50_ms)} / ${fmt(s.t90_ms)} ms</td><td class="mono">${fmt(s.median_operations, 0)}</td></tr>`).join('') || '<tr><td colspan="7" class="table-empty">任务没有可汇总的测量结果</td></tr>';
    $('batch-time-chart').innerHTML = batchChart(summary, 'median_ms'); $('batch-success-chart').innerHTML = batchChart(summary, 'success_rate');
    const fits = result.fits || [];
    $('batch-fits').innerHTML = fits.length ? fits.map((f) => `<div class="fit-entry"><strong>${esc(nameOf(f.algorithm))} · ${esc(profileNames[f.profile] || f.profile || '')}</strong><p>拟合点 ${fmt(Array.isArray(f.points) ? f.points.length : f.points, 0)} · 斜率 ${fmt(f.slope, 5)} · R² ${fmt(f.r_squared, 4)}</p>${f.extrapolations?.length ? `<div class="table-scroll"><table><thead><tr><th>目标位数</th><th>预测耗时 / ms</th><th>模型区间 / ms</th></tr></thead><tbody>${f.extrapolations.map((p) => `<tr><td>${esc(p.bits)}</td><td>${fitValue(p.predicted_ms, p.log10_ms)}</td><td>${fitValue(p.lower_ms, p.log10_lower_ms)} – ${fitValue(p.upper_ms, p.log10_upper_ms)}</td></tr>`).join('')}</tbody></table></div>` : ''}<p>${esc(f.warning || '有限样本的统计外推；不适用于实际 RSA 安全认证。')}</p></div>`).join('') : '当前结果没有满足拟合条件的数据。增加有效位数点和重复次数后可继续比较；预算耗尽样本不能直接当作完成时间。';
  }
  function batchChart(summary, metric) {
    if (!summary.length) return emptyVisual('尚无统计结果', '完成批量实验后展示实际测量值。');
    const groups = [...new Set(summary.map((s) => `${s.algorithm}|${s.profile}`))];
    const bits = [...new Set(summary.map((s) => Number(s.bits)))].sort((a, b) => a - b);
    const maxY = metric === 'success_rate' ? 100 : Math.max(1, ...summary.map((s) => Number(s[metric] || 0))) * 1.12;
    const width = 580, height = 205, left = 49, right = width - 20, top = 15, bottom = 168;
    const x = (bit) => bits.length === 1 ? (left + right) / 2 : left + (right - left) * (bits.indexOf(Number(bit))) / (bits.length - 1);
    const y = (value) => bottom - (bottom - top) * value / maxY;
    let svg = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${metric === 'success_rate' ? '分解成功率' : '分解耗时'}实测图">`;
    for (let i = 0; i <= 4; i++) { const v = maxY * i / 4; svg += `<line x1="${left}" x2="${right}" y1="${y(v)}" y2="${y(v)}" stroke="#eaf0e2" stroke-dasharray="3 4"/><text x="${left - 8}" y="${y(v) + 3}" text-anchor="end" class="svg-label">${esc(fmt(v, metric === 'success_rate' ? 0 : 1))}${metric === 'success_rate' ? '%' : ''}</text>`; }
    bits.forEach((bit) => { svg += `<text x="${x(bit)}" y="188" text-anchor="middle" class="svg-label">${bit} bit</text>`; });
    groups.forEach((group, index) => { const color = colors[index % colors.length], values = summary.filter((s) => `${s.algorithm}|${s.profile}` === group && s[metric] !== null && s[metric] !== undefined).sort((a, b) => Number(a.bits) - Number(b.bits)); const vOf = (s) => Number(s[metric]) * (metric === 'success_rate' ? 100 : 1); svg += `<path d="${values.map((s, i) => `${i ? 'L' : 'M'}${x(s.bits)},${y(vOf(s))}`).join(' ')}" stroke="${color}" stroke-width="1.5" fill="none"/>`; values.forEach((s) => { svg += `<circle cx="${x(s.bits)}" cy="${y(vOf(s))}" r="3.5" fill="${color}" stroke="white" stroke-width="1.4"><title>${esc(`${nameOf(s.algorithm)} / ${profileNames[s.profile] || s.profile} / ${s.bits} bit：${fmt(vOf(s))}${metric === 'success_rate' ? '%' : ' ms'}`)}</title></circle>`; }); });
    return `${svg}</svg><div class="batch-legend">${groups.map((group, i) => { const [alg, profile] = group.split('|'); return `<span><i style="background:${colors[i % colors.length]}"></i>${esc(nameOf(alg))} / ${esc(profileNames[profile] || profile)}</span>`; }).join('')}</div>`;
  }
  async function showHistory() {
    $('history-dialog').showModal(); $('history-list').textContent = '正在读取…';
    try {
      const result = await api('/api/history'); const jobs = result.jobs || [];
      $('history-list').innerHTML = jobs.map((j) => `<div class="history-row"><div><strong>${j.kind === 'batch' ? '批量实验' : esc(nameOf(j.algorithm))}</strong><p>${esc(short(j.n || j.id, 40))}</p><p>${esc(j.created_at ? new Date(j.created_at).toLocaleString('zh-CN', { hour12: false }) : '')} · ${esc(statusNames[j.status] || j.status)}</p></div><button class="button button-secondary" data-history-id="${esc(j.id)}" data-kind="${j.kind === 'batch' ? 'batch' : 'single'}">打开 →</button></div>`).join('') || '<p class="field-help">尚无实验记录。完成一次实验后可以在这里重新查看。</p>';
    } catch (error) { $('history-list').textContent = error.message; }
  }
  async function openHistory(id, kind) {
    try {
      const job = await api(`/api/jobs/${encodeURIComponent(id)}`); $('history-dialog').close(); switchPage(kind); ++state[`${kind}Token`]; busy(kind, false);
      state[`${kind}Id`] = id;
      if (job.result) { if (kind === 'single') { renderSingle(job.result); $('n-input').value = String(job.result.n); updateBits(); } else renderBatch(job.result); exportLinks(kind, id); setChip(`${kind}-status`, job.result.status || job.status); }
      else if (job.status === 'running' || job.status === 'queued') { busy(kind, true); const token = ++state[`${kind}Token`]; poll(kind, id, token); }
      else { setChip(`${kind}-status`, job.status); toast(job.error || '该任务未生成可查看的结果。'); }
    } catch (error) { message(error); }
  }
  async function generate() {
    clearMessage(); $('generate-button').disabled = true;
    try {
      const result = await post('/api/generate', { bits: Number($('generate-bits').value), profile: $('generate-profile').value, seed: Number($('seed').value) });
      state.lastGenerated = result; $('n-input').value = String(result.n); updateBits();
      $('generate-note').textContent = `样本已生成 · p=${result.p} · q=${result.q} · seed=${result.seed ?? $('seed').value}`;
      toast(`${result.bits ?? $('generate-bits').value} bit ${profileNames[result.profile] || ''}样本已载入。`);
    } catch (error) { message(error); } finally { $('generate-button').disabled = false; }
  }
  async function initialize() {
    $('algorithm-guide').innerHTML = Object.values(algorithms).map((a) => `<div class="algorithm-guide-item"><h3>${esc(a.name)}</h3><p>${esc(a.description)}</p></div>`).join('');
    try {
      const info = await api('/api/info');
      (info.algorithms || []).forEach((a) => { algorithms[a.id] = { ...algorithms[a.id], ...a }; });
      $('backend-label').textContent = `${info.backend || 'Python'} · v${info.version || '1.0'}`;
      $('algorithm-description').textContent = algorithms[$('algorithm').value]?.description || '';
      $('algorithm-guide').innerHTML = Object.values(algorithms).map((a) => `<div class="algorithm-guide-item"><h3>${esc(a.name)}</h3><p>${esc(a.description)}</p></div>`).join('');
    } catch (error) { $('backend-label').textContent = '后端连接失败'; message(new Error(`无法连接计算服务：${error.message}。请通过项目启动脚本打开平台。`)); }
    updateBits(); switchPage(location.hash.slice(1) || 'single', false);
  }
  document.querySelectorAll('[data-page]').forEach((button) => button.addEventListener('click', () => switchPage(button.dataset.page)));
  document.querySelector('.brand').addEventListener('click', (event) => { event.preventDefault(); switchPage('single'); });
  $('n-input').addEventListener('input', updateBits);
  $('single-form').addEventListener('submit', runSingle);
  $('batch-form').addEventListener('submit', runBatch);
  $('algorithm').addEventListener('change', () => $('algorithm-description').textContent = algorithms[$('algorithm').value]?.description || '');
  $('generate-button').addEventListener('click', generate);
  $('demo-button').addEventListener('click', () => { $('n-input').value = '1000036000099'; $('algorithm').value = 'adaptive'; $('algorithm').dispatchEvent(new Event('change')); updateBits(); $('generate-note').textContent = '内置示例：1000003 × 1000033，可用 Fermat 或自适应调度快速分解。'; toast('已载入默认小规模示例。'); });
  $('cancel-single').addEventListener('click', () => cancel('single')); $('cancel-batch').addEventListener('click', () => cancel('batch'));
  document.querySelectorAll('[data-view]').forEach((button) => button.addEventListener('click', () => { state.view = button.dataset.view; document.querySelectorAll('[data-view]').forEach((b) => b.classList.toggle('active', b === button)); renderVisual(); }));
  $('replay-range').addEventListener('input', (event) => selectOperation(Number(event.target.value)));
  $('replay-step').addEventListener('click', () => selectOperation(Math.min(state.operations.length - 1, state.position + 1)));
  $('replay-toggle').addEventListener('click', () => {
    if (state.playing) { pauseReplay(); return; } if (!state.operations.length) return;
    if (state.position >= state.operations.length - 1) state.position = 0;
    state.selectedEvent = null; $('replay-toggle').textContent = 'Ⅱ'; $('replay-toggle').setAttribute('aria-label', '暂停追踪');
    state.playing = setInterval(() => { if (state.position >= state.operations.length - 1) { pauseReplay(); return; } state.position++; renderReplay(); }, 180);
  });
  $('trace-algorithm').addEventListener('change', renderTraceTable); $('trace-operation').addEventListener('change', renderTraceTable);
  $('trace-tbody').addEventListener('click', (event) => { const row = event.target.closest('[data-index]'); if (row) selectOperation(Number(row.dataset.index)); });
  $('trace-tbody').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { const row = event.target.closest('[data-index]'); if (row) { event.preventDefault(); selectOperation(Number(row.dataset.index)); } } });
  $('visual-stage').addEventListener('click', (event) => { const el = event.target.closest('[data-event]'); if (el) selectEvent(Number(el.dataset.event)); });
  $('visual-stage').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { const el = event.target.closest('[data-event]'); if (el) { event.preventDefault(); selectEvent(Number(el.dataset.event)); } } });
  $('selected-operation').addEventListener('click', (event) => { const el = event.target.closest('[data-operation-id]'); if (!el) return; const index = state.operations.findIndex((operation) => String(operation.op_id) === el.dataset.operationId); if (index >= 0) selectOperation(index); else toast('该操作不在主追踪中；当前事件的操作快照与 relation_op_id 已显示。'); });
  $('history-button').addEventListener('click', showHistory); $('close-history').addEventListener('click', () => $('history-dialog').close());
  $('history-dialog').addEventListener('click', (event) => { const b = event.target.closest('[data-history-id]'); if (b) openHistory(b.dataset.historyId, b.dataset.kind); });
  window.addEventListener('hashchange', () => switchPage(location.hash.slice(1), false));
  initialize();
})();
