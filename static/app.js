const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

let toastTimer;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('on'), 2600);
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  const ct = res.headers.get('content-type') || '';
  if (!ct.includes('application/json')) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}：${text.slice(0, 200)}`);
  }
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

/* ---------------- 图表 ---------------- */
function vBars(el, items, opts = {}) {
  if (!items.length) { el.innerHTML = '<div class="muted small">暂无数据</div>'; return; }
  const W = 560, H = 190, pad = 28, bottom = 34;
  const max = Math.max(...items.map(d => d.value)) || 1;
  const bw = Math.min(46, (W - pad) / items.length - 8);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" font-size="11">`;
  items.forEach((d, i) => {
    const x = pad + i * ((W - pad) / items.length) + 4;
    const h = Math.max(1, (d.value / max) * (H - bottom - 16));
    const y = H - bottom - h;
    svg += `<rect x="${x}" y="${y}" width="${bw}" height="${h}" rx="3" fill="${opts.color || '#2f6fed'}" opacity=".85"><title>${esc(d.label)}: ${d.value}</title></rect>`;
    if (items.length <= 14) {
      svg += `<text x="${x + bw / 2}" y="${H - bottom + 13}" text-anchor="middle" fill="#6b7280">${esc(d.label)}</text>`;
    }
    if (d.value > 0) {
      svg += `<text x="${x + bw / 2}" y="${y - 4}" text-anchor="middle" fill="#6b7280">${d.value}</text>`;
    }
  });
  svg += `<line x1="${pad}" y1="${H - bottom}" x2="${W}" y2="${H - bottom}" stroke="#e6e9ee"/></svg>`;
  el.innerHTML = svg;
}

function hBars(el, items, opts = {}) {
  if (!items.length) { el.innerHTML = '<div class="muted small">暂无数据</div>'; return; }
  const max = Math.max(...items.map(d => d.value)) || 1;
  el.innerHTML = items.map(d => `
    <div style="display:grid;grid-template-columns:120px 1fr 54px;gap:8px;align-items:center;margin:6px 0;font-size:13px">
      <span title="${esc(d.label)}">${esc(d.label)}</span>
      <span class="bar"><i style="width:${Math.max(2, d.value / max * 100)}%;background:${opts.color || '#2f6fed'}"></i></span>
      <span class="num" style="text-align:right;font-variant-numeric:tabular-nums">${d.value}</span>
    </div>`).join('');
}

function heatTable(el, t) {
  if (!t.years.length) { el.innerHTML = '<div class="muted small">暂无数据</div>'; return; }
  const flat = t.matrix.flat();
  const max = Math.max(...flat) || 1;
  let html = '<div style="overflow:auto"><table class="data heat"><tr><th>题型</th>' +
    t.years.map(y => `<th>${y}</th>`).join('') + '<th>合计</th></tr>';
  t.qtypes.forEach((q, i) => {
    html += `<tr><td>${esc(q)}</td>`;
    t.years.forEach((y, j) => {
      const v = t.matrix[i][j];
      const a = v ? 0.08 + 0.82 * (v / max) : 0;
      const bg = v ? `background:rgba(47,111,237,${a.toFixed(2)});color:${a > 0.55 ? '#fff' : '#1f2430'}` : 'color:#c3c9d4';
      html += `<td style="${bg}">${v}</td>`;
    });
    html += `<td class="num">${t.totals[q]}</td></tr>`;
  });
  html += '</table></div>';
  el.innerHTML = html;
}

/* ---------------- 概览 ---------------- */
async function loadOverview() {
  const ov = await api('/api/overview');
  const years = ov.year_min && ov.year_max ? `${ov.year_min}–${ov.year_max}` : '—';
  $('#kpis').innerHTML = [
    ['题目总量', ov.total, `${ov.papers} 套卷 · ${ov.regions} 个地区`],
    ['去重后', ov.unique, `重复率 ${(ov.dup_rate * 100).toFixed(1)}%`],
    ['年份覆盖', years, `${Object.keys(ov.years).length} 个年度`],
    ['含图题', ov.with_img, '图形/公式已本地化'],
  ].map(([l, v, h]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div><div class="hint">${h}</div></div>`).join('');

  // 空库首次运行：别让人对着一堆 0 发呆
  const fbox = $('#firstRunBox');
  if (fbox) {
    if (!ov.total) {
      fbox.hidden = false;
      fbox.innerHTML = `<div class="card">
        <h2>题库还是空的<span class="sub">三步就能用起来</span></h2>
        <div class="small">
          <div>1. 把手里卷子放进项目下的 <b>待上传\\</b> 文件夹（.md / .csv / .xlsx 都行）。</div>
          <div>2. 运行 <b>后台上传.py</b>（Windows 双击 <b>后台上传.bat</b>），窗口里会打印"新增几题、重复几题"。</div>
          <div>3. 回本页按 F5 刷新，就有数据了；再去「命题预测」点一次「重新训练模型」。</div>
          <div class="muted" style="margin-top:8px">没有现成题库？本项目配套的开源真题库可按 README 的「数据从哪来」一节获取，导入后即为 5 万题库。</div>
        </div>
      </div>`;
    } else {
      fbox.hidden = true;
      fbox.innerHTML = '';
    }
  }

  vBars($('#yearChart'), Object.entries(ov.years).map(([y, n]) => ({ label: y.slice(2), value: n })));
  hBars($('#moduleChart'), Object.entries(ov.modules).map(([k, v]) => ({ label: k, value: v })), { color: '#1f9d6b' });

  const m = ov.model;
  $('#modelBox').innerHTML = m ? `
    <div>训练于 ${esc(m.trained_at || '—')}　训练 ${m.train_rows} 行 / 测试 ${m.test_rows} 行</div>
    <div style="margin-top:8px">出现概率 AUC：<b>${m.appear_auc ?? '—'}</b>　<span class="muted">规则基线 ${m.appear_auc_rule ?? '—'}</span></div>
    <div>题量 MAE：<b>${m.blend_mae_rounded}</b>　<span class="muted">均值基线 ${m.baseline_mae}</span></div>
    <div>Top3 命中：<b>${m.blend_top3_hit ?? '—'}</b>　<span class="muted">均值基线 ${m.baseline_top3_hit ?? '—'}</span></div>`
    : '<div>还没训练。到「命题预测」点一次<b>重新训练模型</b>。</div>';

  $('#uploadBox').innerHTML = (ov.uploads || []).length
    ? ov.uploads.map(u => `<div>${esc(u.filename)}　新增 <b>${u.n_new}</b> / 重复 ${u.n_dup}　<span class="muted">${esc(u.created_at)}</span></div>`).join('')
    : '<div>还没有导入记录</div>';

  fillSelect($('#boardRegion'), ['全部', ...ov.region_list.map(r => r.region)]);
  fillSelect($('#predRegion'), ['国考', ...ov.region_list.map(r => r.region).filter(r => r !== '国考')]);
  fillSelect($('#paperRegion'), ['国考', ...ov.region_list.map(r => r.region).filter(r => r !== '国考')]);
  fillSelect($('#brRegion'), ['全部', ...ov.region_list.map(r => r.region)]);
  fillSelect($('#brModule'), ['全部', ...Object.keys(ov.modules)]);
  fillSelect($('#ansRegion'), ['全部', ...ov.region_list.map(r => r.region)]);
  fillSelect($('#quizRegion'), ['全部', ...ov.region_list.map(r => r.region)]);
  fillSelect($('#quizModule'), ['全部', ...Object.keys(ov.modules)]);
  fillSelect($('#recRegion'), ['全部', ...ov.region_list.map(r => r.region)]);
  fillSelect($('#recModule'), ['全部', ...Object.keys(ov.modules)]);
  const fh = $('#footHealth');
  if (fh) fh.textContent = `题库 ${ov.total} 题 · ${ov.model ? '模型已训练' : '模型未训练'} · 数据在 data/`;
  return ov;
}

function fillSelect(sel, items, keep = true) {
  if (!sel) return;
  const cur = sel.value;
  sel.innerHTML = items.map(v => `<option>${esc(v)}</option>`).join('');
  if (keep && items.includes(cur)) sel.value = cur;
}

/* ---------------- 看板 ---------------- */
async function loadBoard() {
  const region = $('#boardRegion').value || '全部';
  const module = $('#boardModule').value || '全部';
  const d = await api(`/api/matrix?region=${encodeURIComponent(region)}&module=${encodeURIComponent(module)}`);
  fillSelect($('#boardModule'), ['全部', ...d.modules]);
  $('#boardModule').value = module;
  heatTable($('#boardHeat'), d.type_year);
  const mv = d.module_year;
  $('#boardModules').innerHTML = mv.modules.map((m, i) => {
    const tot = mv.matrix[i].reduce((a, b) => a + b, 0);
    return `<div style="margin:10px 0"><div style="font-size:13px;margin-bottom:4px">${esc(m)}　<span class="muted">${tot} 题</span></div>
      <div style="display:flex;gap:3px;align-items:flex-end;height:56px">${mv.matrix[i].map((v, j) => {
        const max = Math.max(...mv.matrix[i]) || 1;
        return `<div title="${mv.years[j]}: ${v}" style="flex:1;height:${Math.max(2, v / max * 54)}px;background:#2f6fed;opacity:.75;border-radius:2px"></div>`;
      }).join('')}</div>
      <div class="muted small">${mv.years[0]} → ${mv.years[mv.years.length - 1]}</div></div>`;
  }).join('');
}

/* ---------------- 答案分布（蒙题参考） ---------------- */
function optRows(pack) {
  const maxPct = Math.max(...Object.values(pack.pct), 26);
  return ['A', 'B', 'C', 'D'].map(k => `
    <div style="display:grid;grid-template-columns:22px 1fr 58px;gap:8px;align-items:center;margin:5px 0;font-size:13px">
      <span style="font-weight:${k === pack.best ? 700 : 400}">${k}</span>
      <span class="bar"><i style="width:${Math.max(2, pack.pct[k] / maxPct * 100)}%;
        background:${k === pack.best ? '#1f9d6b' : '#adb9cc'}"></i></span>
      <span class="num" style="text-align:right">${pack.pct[k].toFixed(1)}%</span>
    </div>`).join('');
}

let ansLevel = 'module';
let ansLast = null;

async function loadAnswers(level) {
  if (level) ansLevel = level;
  const region = $('#ansRegion').value || '全部';
  const yf = +$('#ansScope').value || 0;
  $$('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.level === ansLevel));
  $('#ansSummary').innerHTML = '<div class="card loading">统计中…</div>';
  try {
    const d = await api(`/api/answers?region=${encodeURIComponent(region)}&year_from=${yf}&level=${ansLevel}`);
    ansLast = d;
    renderAnswers(d);
  } catch (e) {
    $('#ansSummary').innerHTML = `<div class="card"><div class="warn">统计失败：${esc(e.message)}</div></div>`;
  }
}

function renderAnswers(d) {
  const o = d.overall;
  if (!o || !o.n) {
    $('#ansSummary').innerHTML = '<div class="card"><div class="warn">'
      + '题库里还没有可统计的单选题（答案需是 A–D 单个字母）。先按概览页的提示导入卷子。</div></div>';
    if ($('#ansModuleCards')) $('#ansModuleCards').innerHTML = '';
    if ($('#ansMatrix')) $('#ansMatrix').innerHTML = '';
    if ($('#ansQtypeTable')) $('#ansQtypeTable').innerHTML = '';
    return;
  }
  const span = d.year_from ? `${d.year_from} 年起` : '全部年份';

  $('#ansSummary').innerHTML = `
    <div class="kpis">
      <div class="kpi"><div class="label">统计样本</div><div class="value">${o.n}</div><div class="hint">${esc(d.region)} · ${span}</div></div>
      <div class="kpi"><div class="label">全库最常出现</div><div class="value">${o.best}</div><div class="hint">占比 ${o.pct[o.best] ?? 0}%　基准 25%</div></div>
      <div class="kpi"><div class="label">最多比基准高</div><div class="value">${o.delta_pp > 0 ? '+' : ''}${o.delta_pp}pp</div><div class="hint">pp = 百分点</div></div>
      <div class="kpi"><div class="label">40 题全蒙能多对</div><div class="value">${o.gain40}</div><div class="hint">相对四选一平均</div></div>
    </div>`;

  $('#ansModuleCards').innerHTML = d.modules.map(m => `
      <div class="card">
        <h2>${esc(m.module)}<span class="sub">${m.n} 题 · 建议蒙 <b style="color:#1f9d6b">${m.best}</b></span></h2>
        ${optRows(m)}
        ${m.warn ? `<div class="muted small" style="margin-top:6px">${esc(m.warn)}</div>` : ''}
      </div>`).join('');

  // 省 × 模块 矩阵
  const mods = d.mods;
  let html = '<table class="data"><tr><th>地区</th>' + mods.map(m => `<th>${esc(m)}</th>`).join('') + '</tr>';
  d.regions.forEach(reg => {
    const row = d.cells[reg];
    if (!row) return;
    html += `<tr><td class="nowrap">${esc(reg)}</td>`;
    mods.forEach(m => {
      const c = row[m];
      if (!c || !c.n) { html += '<td class="muted">—</td>'; return; }
      const a = Math.min(0.85, Math.max(0, (c.delta_pp) / 12 * 0.8));
      const tip = `A ${c.pct.A}% / B ${c.pct.B}% / C ${c.pct.C}% / D ${c.pct.D}%（${c.n} 题）`;
      html += `<td title="${esc(tip)}" class="num" style="white-space:nowrap;
        background:rgba(31,157,107,${a.toFixed(2)});color:${a > 0.5 ? '#fff' : '#1f2430'}">
        <b>${c.best}</b> <span style="font-size:11px;opacity:.85">${c.pct[c.best]}%</span></td>`;
    });
    html += '</tr>';
  });
  html += '</table>';
  $('#ansMatrix').innerHTML = html;

  $('#ansNote').innerHTML = `
    <b>怎么用</b>：完全不会、又必须选一个时，按该省该模块的“最常出现字母”蒙，比随手蒙略好一点，但仅此而已。
    全库的偏差只有 1–4 个百分点（最极端是资料分析/数量关系的 B 约 28.5%），
    折算到 40 道题，理论上能多对 1–2 题。<b>它会做的题，仍然应该正常做</b>。<br>
    <b>统计口径</b>：${span}，${esc(d.region)}，${o.n} 道单选；四选一均等基准 25%。
    样本低于 200 题的组合（浅色格/带提示的模块）波动很大，不要当规律用。`;

  renderQtypeTable(d);

  const isQ = ansLevel === 'qtype';
  $('#ansModuleView').style.display = isQ ? 'none' : '';
  $('#ansQtypeView').style.display = isQ ? '' : 'none';
}

/* 题型级蒙题：22 个细类，按样本降序 */
function renderQtypeTable(d) {
  const span = d.year_from ? `${d.year_from} 年起` : '全部年份';
  const rows = (d.qtypes || []).map(t => {
    const cells = ['A', 'B', 'C', 'D'].map(k =>
      `<td class="num"${k === t.best ? ' style="background:#eafaf2;font-weight:700"' : ''}>${Number(t.pct[k] ?? 0).toFixed(1)}</td>`).join('');
    const bestTxt = (t.best && t.best !== '—') ? `<b style="color:#1f9d6b">${t.best}</b>` : '<span class="muted">—</span>';
    const dlt = (t.delta_pp === null || t.delta_pp === undefined)
      ? '<span class="muted">—</span>'
      : `${Number(t.delta_pp) > 0 ? '+' : ''}${Number(t.delta_pp).toFixed(1)}pp`;
    return `<tr>
      <td class="nowrap"><b>${esc(t.qtype)}</b></td>
      <td class="nowrap muted">${esc(t.module)}</td>
      <td class="num">${t.n}</td>${cells}
      <td class="num">${bestTxt}</td>
      <td class="num">${dlt}</td>
      <td class="small muted">${esc(t.warn || '')}</td>
    </tr>`;
  }).join('');

  $('#ansQtypeTable').innerHTML = `<table class="data">
    <tr><th>题型</th><th>模块</th><th>样本 n</th><th>A%</th><th>B%</th><th>C%</th><th>D%</th>
    <th>建议蒙</th><th>偏差</th><th>提示</th></tr>${rows}</table>`;

  $('#ansQtypeNote').innerHTML = `
    <b>口径</b>：只统计 A/B/C/D 单字母单选，${esc(d.region)}，${span}，共 <b>${d.total_n}</b> 题；
    「建议蒙」= 该题型里出现最多的字母，「偏差」= 它比四选一均等基准 25% 高几个百分点（pp）。
    n&lt;200 标「样本偏少」，n&lt;50 只显示分布、不给建议。<br>
    <b>别夸大</b>：最大偏差通常只有几个百分点，折算到 10 道题也就多对 0.5 题左右；
    像「倍数」这种 n=20 的题型偏差看着很大，那是样本太少带来的抖动，不是规律。
    会做的题，还是正常做。`;
}

/* ---------------- 预测 ---------------- */
function trendBadge(t) {
  const cls = (t === '上升' || t === '新增') ? 'up' : (t === '下降' || t === '冷门') ? 'down' : 'flat';
  const arrow = (t === '上升' || t === '新增') ? '↑' : (t === '下降' || t === '冷门') ? '↓' : '→';
  return `<span class="badge ${cls}">${arrow} ${t}</span>`;
}

async function doPredict() {
  const region = $('#predRegion').value;
  const year = $('#predYear').value;
  $('#predResult').innerHTML = '<div class="card loading">正在计算…（首次会慢几秒）</div>';
  try {
    const r = await api(`/api/predict?region=${encodeURIComponent(region)}&year=${year}`);
    if (r.error) throw new Error(r.error);
    renderPredict(r);
  } catch (e) {
    const msg = e.message || '计算失败';
    const tip = /训练|样本|年份|没有/.test(msg)
      ? '<div class="muted small" style="margin-top:8px">提示：预测用的是本地训练的模型（data/model_*.json）。'
        + '新环境第一次使用时，先点上面的「重新训练模型」——至少需要 5 个年度、100 行以上的样本（最后 1–2 年留作验证）。</div>'
      : '';
    $('#predResult').innerHTML = `<div class="card"><div class="warn">${esc(msg)}</div>${tip}</div>`;
  }
}

function renderPredict(r) {
  const m = r.metrics || {};
  const maxP = Math.max(...r.items.map(i => i.pred_count)) || 1;
  const rows = r.items.map(it => `
    <tr>
      <td>${esc(it.module)}</td>
      <td>${esc(it.qtype)}</td>
      <td class="num"><b>${it.pred_count_int}</b></td>
      <td class="num">${it.p_appear >= 0.995 ? '≈100%' : it.p_appear < 0.01 ? '&lt;1%' : (it.p_appear * 100).toFixed(0) + '%'}</td>
      <td style="min-width:120px"><div class="bar"><i style="width:${Math.max(2, it.pred_count / maxP * 100)}%"></i></div></td>
      <td class="num">${(it.pred_share * 100).toFixed(1)}%</td>
      <td class="num">${it.history.join(' / ')}</td>
      <td>${trendBadge(it.trend)}</td>
    </tr>`).join('');

  $('#predResult').innerHTML = `
    ${r.warning ? `<div class="card"><div class="warn">⚠ ${esc(r.warning)}</div></div>` : ''}
    <div class="kpis">
      <div class="kpi"><div class="label">预测总题量</div><div class="value">${r.total_pred}</div><div class="hint">${esc(r.region)} ${r.target_year} 年</div></div>
      <div class="kpi"><div class="label">出现概率 AUC</div><div class="value">${m.appear_auc ?? '—'}</div><div class="hint">规则基线 ${m.appear_auc_rule ?? '—'}</div></div>
      <div class="kpi"><div class="label">题量 MAE</div><div class="value">${m.blend_mae_rounded ?? '—'}</div><div class="hint">均值基线 ${m.baseline_mae ?? '—'}</div></div>
      <div class="kpi"><div class="label">Top3 命中</div><div class="value">${m.blend_top3_hit ?? '—'}</div><div class="hint">均值基线 ${m.baseline_top3_hit ?? '—'}</div></div>
    </div>
    <div class="card">
      <h2>模块分布<span class="sub">预测题量</span></h2>
      ${Object.entries(r.by_module).map(([k, v]) => `
        <div style="display:grid;grid-template-columns:120px 1fr 60px;gap:8px;align-items:center;margin:6px 0">
          <span>${esc(k)}</span>
          <span class="bar"><i style="width:${v / Math.max(...Object.values(r.by_module)) * 100}%;background:#1f9d6b"></i></span>
          <span class="num" style="text-align:right">${v}</span>
        </div>`).join('')}
    </div>
    <div class="card">
      <h2>题型热度表<span class="sub">出现概率 = 该题型明年会不会考；预计题量 = 考的话大概几道</span></h2>
      <div style="overflow:auto"><table class="data">
        <tr><th>模块</th><th>题型</th><th>预计题量</th><th>出现概率</th><th>热度</th><th>占比</th><th>前3年题量</th><th>趋势</th></tr>
        ${rows}
      </table></div>
      <div class="muted small" style="margin-top:10px">
        评估口径：训练 ≤${(m.train_years || ['?', '?'])[1]} 年，测试 ${(m.test_years || []).join('、')} 年；
        题量模型权重 ${m.blend_weight ?? 0.35}，其余为近三年均值。误差约 ±${m.blend_mae_rounded ?? '—'} 题。
      </div>
    </div>`;
}

async function doTrain() {
  const btn = $('#doTrain');
  btn.disabled = true; btn.textContent = '训练中…';
  try {
    const m = await api('/api/train', { method: 'POST' });
    if (m.error) throw new Error(m.error);
    toast(`训练完成：AUC ${m.appear_auc ?? '—'}，MAE ${m.blend_mae_rounded}`);
    loadOverview();
  } catch (e) {
    toast('训练失败：' + e.message);
  } finally {
    btn.disabled = false; btn.textContent = '重新训练模型';
  }
}

/* ---------------- 组卷 ---------------- */
let lastMarkdown = '';
async function doPaper() {
  const body = {
    region: $('#paperRegion').value,
    year: +$('#paperYear').value,
    total: +$('#paperTotal').value,
    year_from: +$('#paperFrom').value,
  };
  $('#paperResult').innerHTML = '<div class="loading">生成中…</div>';
  try {
    const r = await api('/api/paper', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (r.error) throw new Error(r.error);
    lastMarkdown = r.markdown;
    $('#dlPaper').disabled = false;
    const allocText = Object.entries(r.alloc).map(([m, ts]) =>
      `${m}：${Object.entries(ts).map(([t, n]) => `${t} ${n}`).join('、')}`).join('<br>');
    $('#paperResult').innerHTML = `
      <div class="ok">已生成 ${r.count} 题</div>
      <div class="card"><h2>配额</h2><div class="small">${allocText}</div></div>
      <pre class="paper">${esc(r.markdown.slice(0, 4000))}${r.markdown.length > 4000 ? '\n……（完整内容请下载）' : ''}</pre>`;
  } catch (e) {
    $('#paperResult').innerHTML = `<div class="warn">生成失败：${esc(e.message)}</div>`;
  }
}

function downloadPaper() {
  if (!lastMarkdown) return;
  const blob = new Blob([lastMarkdown], { type: 'text/markdown;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${$('#paperYear').value}年${$('#paperRegion').value}预测卷.md`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ---------------- 浏览 ---------------- */
let brPage = 1;
async function loadBrowse(page = 1) {
  brPage = page;
  const q = new URLSearchParams({
    page, size: 10,
    region: $('#brRegion').value, module: $('#brModule').value,
    keyword: $('#brKeyword').value.trim(),
  });
  const r = await api('/api/questions?' + q.toString());
  $('#brTable').innerHTML = `<table class="data">
    <tr><th>年份</th><th>地区</th><th>模块</th><th>题型</th><th>题干</th><th>答案</th></tr>
    ${r.items.map(it => `<tr>
      <td>${it.year ?? ''}</td><td>${esc(it.region)}</td><td>${esc(it.module)}</td>
      <td>${esc(it.qtype)}</td>
      <td>${esc(it.stem.slice(0, 60))}${it.stem.length > 60 ? '…' : ''}${it.has_img ? ' <span class="badge flat">图</span>' : ''}</td>
      <td>${esc(it.answer)}</td></tr>`).join('')}
  </table>`;
  $('#brPageInfo').textContent = `第 ${r.page} / ${Math.max(1, Math.ceil(r.total / r.size))} 页，共 ${r.total} 题`;
  $('#brPrev').disabled = r.page <= 1;
  $('#brNext').disabled = r.page >= Math.ceil(r.total / r.size);
}

/* ---------------- 刷题 / 自测 + 错题本 ---------------- */
const WRONG_KEY = 'kaogong_wrong_v1';
let quiz = null;

function wrongBook() {
  try { return JSON.parse(localStorage.getItem(WRONG_KEY) || '{}') || {}; } catch (e) { return {}; }
}
function saveWrongBook(b) {
  localStorage.setItem(WRONG_KEY, JSON.stringify(b));
  syncWrongCount();
}
function syncWrongCount() {
  const el = $('#wrongCount');
  if (el) el.textContent = Object.keys(wrongBook()).length;
}
function rememberWrong(q, pick) {
  const b = wrongBook();
  b[q.id] = {
    qid: q.id, wrong: pick, ts: new Date().toISOString(), answer: q.answer,
    module: q.module, qtype: q.qtype, stem: String(q.stem || '').slice(0, 200),
  };
  saveWrongBook(b);
}
function forgetWrong(id) {
  const b = wrongBook();
  if (b[id]) { delete b[id]; saveWrongBook(b); }
}

async function startQuiz(o = {}) {
  const region = o.region || $('#quizRegion').value || '全部';
  const module = o.module || $('#quizModule').value || '全部';
  const scope = o.scope || $('#quizScope').value || 'all';
  const n = o.n || +$('#quizN').value || 20;
  const qs = new URLSearchParams({ region, module, scope, n });
  if (o.qtype) qs.set('qtype', o.qtype);
  if (o.ids) qs.set('ids', o.ids.join(','));

  $('#quizStage').innerHTML = '<div class="card loading">抽题中…</div>';
  $('#quizPoolInfo').textContent = '';
  try {
    const d = await api('/api/quiz?' + qs.toString());
    if (!d.items.length) {
      $('#quizStage').innerHTML = `<div class="card"><div class="warn">
        这个条件下抽不到题。换个模块，或把范围改成「全部年份」再试。</div></div>`;
      return;
    }
    quiz = {
      items: d.items, idx: 0, picks: [], results: [], t0: Date.now(),
      meta: { region, module, scope, n, qtype: o.qtype || '' },
    };
    $('#quizPoolInfo').textContent = o.ids
      ? `错题本抽题 ${d.items.length} 道`
      : `候选 ${d.pool} 题，本套 ${d.items.length} 题${d.short ? '（池子不够，题量不足）' : ''}`;
    renderQuestion();
  } catch (e) {
    $('#quizStage').innerHTML = `<div class="card"><div class="warn">抽题失败：${esc(e.message)}</div></div>`;
  }
}

function renderQuestion() {
  const q = quiz.items[quiz.idx];
  const pick = quiz.picks[quiz.idx];
  const total = quiz.items.length;
  const answeredN = quiz.picks.filter(Boolean).length;
  const rightN = quiz.results.filter(r => r.ok).length;
  const pct = Math.round(quiz.idx / total * 100);

  const opts = [['A', q.opt_a], ['B', q.opt_b], ['C', q.opt_c], ['D', q.opt_d]];
  const optHtml = opts.map(([k, txt]) => {
    let cls = 'opt';
    if (pick) {
      cls += ' locked';
      if (k === q.answer) cls += ' right';
      else if (k === pick) cls += ' wrong';
    }
    return `<button class="${cls}" data-k="${k}"><b>${k}</b><span>${esc(txt)}</span></button>`;
  }).join('');

  const fb = pick ? `
    <div class="quiz-fb ${pick === q.answer ? 'good' : 'bad'}">
      <div class="fbline">${pick === q.answer ? '✅ 答对' : '❌ 答错'}　你选 <b>${pick}</b>　
        正确答案 <b>${q.answer}</b>${pick === q.answer ? '' : '　（已记进错题本）'}</div>
      <div class="quiz-exp"><b>解析</b>${esc(q.explanation || '（这题没有解析）').replace(/\n/g, '<br>')}</div>
      <div class="row" style="margin:12px 0 0">
        <button class="btn primary" id="quizNext">${quiz.idx + 1 >= total ? '查看成绩' : '下一题'}</button>
        ${quiz.idx + 1 < total ? '<button class="btn" id="quizStop">结束并看成绩</button>' : ''}
      </div>
    </div>` : '<div class="muted small" style="margin-top:10px">点选项即判对错，答案和解析随即展开。</div>';

  $('#quizStage').innerHTML = `
    <div class="card quiz-card">
      <div class="quiz-progress"><i style="width:${pct}%"></i></div>
      <div class="quiz-meta">
        <span>第 <b>${quiz.idx + 1}</b> / ${total} 题</span>
        <span class="chip">${esc(q.module)}</span>
        <span class="chip">${esc(q.qtype)}</span>
        <span class="chip">${q.year ?? ''} · ${esc(q.region)}</span>
        <span class="muted small" style="margin-left:auto">已答 ${answeredN} · 对 ${rightN}</span>
      </div>
      <div class="quiz-stem">${esc(q.stem).replace(/\n/g, '<br>')}</div>
      <div class="quiz-opts">${optHtml}</div>
      ${fb}
    </div>`;

  $$('#quizStage .opt').forEach(b => { b.onclick = () => answerQuestion(b.dataset.k); });
  const nx = $('#quizNext'); if (nx) nx.onclick = nextQuestion;
  const sp = $('#quizStop'); if (sp) sp.onclick = renderResult;
}

function answerQuestion(k) {
  if (quiz.picks[quiz.idx]) return;
  const q = quiz.items[quiz.idx];
  quiz.picks[quiz.idx] = k;
  const ok = k === q.answer;
  quiz.results.push({ module: q.module, qtype: q.qtype, ok, qid: q.id,
                      answer: q.answer, pick: k, stem: q.stem });
  if (ok) forgetWrong(q.id); else rememberWrong(q, k);
  renderQuestion();
}

function nextQuestion() {
  if (quiz.idx + 1 >= quiz.items.length) { renderResult(); return; }
  quiz.idx += 1;
  renderQuestion();
}

function fmtSecs(sec) {
  const m = Math.floor(sec / 60), s = sec % 60;
  return m ? `${m} 分 ${s} 秒` : `${s} 秒`;
}

function renderResult() {
  const total = quiz.items.length;
  const answered = quiz.results.length;
  const right = quiz.results.filter(r => r.ok).length;
  const acc = answered ? (right / answered * 100).toFixed(1) : '0.0';
  const secs = Math.round((Date.now() - quiz.t0) / 1000);

  const dims = {};
  const bump = (key, label, kind, ok) => {
    const d = dims[key] || (dims[key] = { label, kind, n: 0, ok: 0 });
    d.n += 1; if (ok) d.ok += 1;
  };
  quiz.results.forEach(r => {
    bump('m:' + r.module, r.module, '模块', r.ok);
    bump('t:' + r.qtype, r.qtype, '题型', r.ok);
  });
  const rowsOf = kind => Object.values(dims).filter(d => d.kind === kind).sort((a, b) => b.n - a.n);

  const splitTable = (kind, name) => {
    const list = rowsOf(kind);
    if (!list.length) return '<div class="muted small">没有作答记录</div>';
    return `<table class="data"><tr><th>${name}</th><th>题数</th><th>对</th><th>错</th><th>正确率</th></tr>${
      list.map(d => {
        const wrong = d.n - d.ok;
        const bad = wrong / d.n >= 0.5;
        return `<tr><td>${esc(d.label)}</td><td class="num">${d.n}</td>
          <td class="num">${d.ok}</td><td class="num">${wrong}</td>
          <td class="num" style="color:${bad ? '#e5484d' : '#1f9d6b'}">${(d.ok / d.n * 100).toFixed(0)}%</td></tr>`;
      }).join('')}</table>`;
  };

  const weak = Object.values(dims).filter(d => d.n - d.ok > 0)
    .sort((a, b) => (b.n - b.ok) - (a.n - a.ok) || b.n - a.n).slice(0, 3);
  const weakHtml = weak.length ? weak.map((d, i) => `
    <div class="weakrow"><span class="weakno">${i + 1}</span>
      <span><b>${esc(d.label)}</b> <span class="muted small">${d.kind}</span></span>
      <span class="muted small">错 ${d.n - d.ok} / ${d.n} 题
        · 正确率 ${(d.ok / d.n * 100).toFixed(0)}%</span></div>`).join('')
    : '<div class="muted small">全对，没有薄弱项。</div>';

  const wrongList = quiz.results.filter(r => !r.ok);
  const wrongHtml = wrongList.length
    ? `<table class="data"><tr><th>#</th><th>题型</th><th>题干</th><th>你的选择</th><th>正确答案</th></tr>${
      wrongList.map((r, i) => `<tr><td>${i + 1}</td><td class="nowrap">${esc(r.qtype)}</td>
        <td>${esc(String(r.stem).slice(0, 50))}${String(r.stem).length > 50 ? '…' : ''}</td>
        <td class="num" style="color:#e5484d">${r.pick}</td>
        <td class="num" style="color:#1f9d6b"><b>${r.answer}</b></td></tr>`).join('')}</table>`
    : '<div class="muted small">这套没有错题。</div>';

  $('#quizStage').innerHTML = `
    <div class="kpis">
      <div class="kpi"><div class="label">正确率</div><div class="value">${acc}%</div>
        <div class="hint">答 ${answered} / ${total} 题</div></div>
      <div class="kpi"><div class="label">答对</div><div class="value">${right}</div>
        <div class="hint">错 ${answered - right} 题</div></div>
      <div class="kpi"><div class="label">用时</div><div class="value">${fmtSecs(secs)}</div>
        <div class="hint">平均 ${answered ? Math.round(secs / answered) : 0} 秒 / 题</div></div>
      <div class="kpi"><div class="label">错题本</div><div class="value">${Object.keys(wrongBook()).length}</div>
        <div class="hint">累计记录</div></div>
    </div>
    <div class="grid2">
      <div class="card"><h2>按模块<span class="sub">正误拆分</span></h2>${splitTable('模块', '模块')}</div>
      <div class="card"><h2>按题型<span class="sub">正误拆分</span></h2>${splitTable('题型', '题型')}</div>
    </div>
    <div class="card"><h2>薄弱 Top3<span class="sub">错得最多的模块 / 题型</span></h2>${weakHtml}</div>
    <div class="card"><h2>这套的错题<span class="sub">共 ${wrongList.length} 道</span></h2>${wrongHtml}</div>
    <div class="row">
      <button class="btn primary" id="quizAgain">再来一套（同样条件）</button>
      <button class="btn" id="quizWrongAgain" ${wrongList.length ? '' : 'disabled'}>只刷这套的错题</button>
      <button class="btn" id="quizBack">返回设置</button>
    </div>`;

  $('#quizAgain').onclick = () => startQuiz(quiz.meta);
  $('#quizWrongAgain').onclick = () => {
    const ids = quiz.results.filter(r => !r.ok).map(r => r.qid);
    if (ids.length) startQuiz({ ids, n: ids.length, region: quiz.meta.region, module: quiz.meta.module, scope: 'all' });
  };
  $('#quizBack').onclick = () => { $('#quizStage').innerHTML = ''; $('#quizPoolInfo').textContent = ''; };
}

function startWrongQuiz() {
  const ids = Object.keys(wrongBook()).map(Number).filter(Boolean);
  if (!ids.length) { toast('错题本是空的，先刷几道再说'); return; }
  $('#quizStage').scrollIntoView({ behavior: 'smooth', block: 'start' });
  startQuiz({ ids, n: ids.length });
}

function exportWrongCsv() {
  const rows = Object.values(wrongBook()).sort((a, b) => String(a.ts).localeCompare(String(b.ts)));
  if (!rows.length) { toast('错题本是空的'); return; }
  const head = ['qid', '模块', '题型', '题干', '我的错选', '正确答案', '记录时间'];
  const esc2 = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const body = [head, ...rows.map(r => [r.qid, r.module, r.qtype, r.stem, r.wrong, r.answer, r.ts])]
    .map(line => line.map(esc2).join(',')).join('\r\n');
  const blob = new Blob(['\ufeff' + body], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `错题本_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
  toast(`已导出 ${rows.length} 道错题`);
}

/* ---------------- 复现题榜 ---------------- */
let recOffset = 0;
let recTotal = 0;
const recCache = {};
const recIndex = {};

async function loadRecurring(reset = true) {
  if (reset) { recOffset = 0; $('#recList').innerHTML = '<div class="loading">加载中…</div>'; }
  const q = new URLSearchParams({
    module: $('#recModule').value || '全部',
    region: $('#recRegion').value || '全部',
    min_regions: $('#recMin').value || '2',
    limit: 50, offset: recOffset,
  });
  let d;
  try {
    d = await api('/api/recurring?' + q.toString());
  } catch (e) {
    $('#recList').innerHTML = `<div class="warn">加载失败：${esc(e.message)}</div>`;
    return;
  }
  recTotal = d.total;
  d.items.forEach(it => { recIndex[it.dedup_key] = it; });
  const filtered = $('#recModule').value !== '全部' || $('#recRegion').value !== '全部'
    || $('#recMin').value !== '2';
  $('#recSub').textContent = `共 ${d.total} 组 · ${d.total_rows} 道原始题${filtered ? '（当前筛选）' : ''}`;

  const rows = d.items.map((it, i) => `
    <tr>
      <td class="num muted">${recOffset + i + 1}</td>
      <td class="wrap-stem">${esc(String(it.stem).slice(0, 58))}${String(it.stem).length > 58 ? '…' : ''}</td>
      <td class="nowrap">${esc(it.module)}</td>
      <td class="nowrap">${esc(it.qtype)}</td>
      <td>${highlightRegions(it.regions, it.n_regions)}</td>
      <td class="num nowrap">${yearRange(it)}</td>
      <td class="num"><b>${esc(it.answer)}</b></td>
      <td class="nowrap">
        <button class="btn mini" data-detail="${esc(it.dedup_key)}">详情</button>
        <button class="btn mini" data-practice="${esc(it.dedup_key)}">练一遍</button>
      </td>
    </tr>`).join('');

  if (!d.items.length) {
    $('#recList').innerHTML = `<div class="card"><div class="warn">
      ${recOffset === 0
        ? '这个条件下没有复现题。题库为空或只有一两套卷时，跨省重复自然不会出现；把「最少地区数」降到 2、模块/地区改回「全部」再看看。'
        : '没有更多了。'}</div></div>`;
    $('#recMore').disabled = true;
    $('#recMoreInfo').textContent = `已显示 ${recOffset} / ${recTotal} 组`;
    return;
  }

  const table = `<table class="data">
    <tr><th>#</th><th>题干摘要</th><th>模块</th><th>题型</th><th>出现地区</th><th>出现年份</th><th>答案</th><th>操作</th></tr>
    ${rows}</table>`;
  $('#recList').innerHTML = table;

  $$('#recList [data-detail]').forEach(b => b.onclick = () => showRecurringDetail(b.dataset.detail));
  $$('#recList [data-practice]').forEach(b => b.onclick = () => practiceRecurring(b.dataset.practice));

  recOffset += d.items.length;
  $('#recMore').disabled = recOffset >= recTotal;
  $('#recMoreInfo').textContent = `已显示 ${Math.min(recOffset, recTotal)} / ${recTotal} 组`;
}

function yearRange(it) {
  if (!it.year_min && !it.year_max) return '—';
  if (it.year_min === it.year_max) return `${it.year_min}`;
  return `${it.year_min}–${it.year_max}（跨 ${it.year_span} 年）`;
}

function highlightRegions(regions, n) {
  if (!regions) return '<span class="muted">—</span>';
  return String(regions).split('、').map(r =>
    `<span class="chip">${esc(r)}</span>`).join('') + ` <span class="muted small">${n} 地区</span>`;
}

async function showRecurringDetail(key) {
  let g = recCache[key];
  if (!g) {
    try {
      const d = await api('/api/recurring?dedup_key=' + encodeURIComponent(key));
      g = recCache[key] = d.items[0];
    } catch (e) { toast('详情加载失败：' + e.message); return; }
  }
  const opts = [['A', g.opt_a], ['B', g.opt_b], ['C', g.opt_c], ['D', g.opt_d]]
    .filter(([, t]) => t)
    .map(([k, t]) => `<div class="rec-opt${k === g.answer ? ' right' : ''}"><b>${k}.</b> ${esc(t)}</div>`).join('');
  const members = (g.members || []).map(m =>
    `<div class="rec-member"><span class="chip">${esc(m.region)}</span>
      <span>${m.year ?? ''} · ${esc(m.paper || '')}${m.qnum ? ' · 第 ' + m.qnum + ' 题' : ''}</span></div>`).join('');

  $('#recDetail').innerHTML = `
    <div class="card rec-detail">
      <h2>复现题详情<span class="sub">${esc(g.module)} · ${esc(g.qtype)} · 出现 ${g.n_regions} 个地区</span>
        <button class="btn mini" id="recClose" style="float:right">关闭</button></h2>
      <div class="quiz-stem">${esc(g.stem).replace(/\n/g, '<br>')}</div>
      <div class="rec-opts">${opts}</div>
      <div class="ok" style="margin-top:10px">正确答案 <b>${esc(g.answer)}</b></div>
      <div class="quiz-exp" style="margin-top:10px"><b>解析</b>${esc(g.explanation || '（这题没有解析）').replace(/\n/g, '<br>')}</div>
      <h2 style="margin-top:18px">出处（${(g.members || []).length} 道）</h2>
      ${members}
      <div class="row" style="margin-top:14px">
        <button class="btn primary" id="recPractice">拿这组题练一遍</button>
      </div>
    </div>`;
  $('#recClose').onclick = () => { $('#recDetail').innerHTML = ''; };
  $('#recPractice').onclick = () => practiceRecurring(key);
  $('#recDetail').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function practiceRecurring(key) {
  const g = recCache[key] || recIndex[key];
  gotoPage('quiz');
  $('#quizStage').innerHTML = '';
  if (g) {
    if ([...$('#quizModule').options].some(o => o.value === g.module)) $('#quizModule').value = g.module;
    $('#quizScope').value = 'recurring';
    $('#quizN').value = '10';
    toast(`已切到「复现题」范围，按 ${g.module} / ${g.qtype} 抽 10 道练`);
    startQuiz({ module: g.module, qtype: g.qtype, scope: 'recurring', n: 10 });
  } else {
    $('#quizScope').value = 'recurring';
    toast('已切到「复现题」范围，点开始抽题');
  }
  $('#quizStage').scrollIntoView({ behavior: 'smooth', block: 'start' });
}


function gotoPage(p) {
  $$('nav button').forEach(x => x.classList.toggle('on', x.dataset.page === p));
  $$('.page').forEach(pg => pg.classList.toggle('on', pg.id === 'page-' + p));
  if (p === 'ans') loadAnswers();
  if (p === 'board') loadBoard();
  if (p === 'browse') loadBrowse(1);
  if (p === 'recurring') loadRecurring(true);
  if (p === 'quiz') syncWrongCount();
}

function setupNav() {
  $$('nav button').forEach(b => { b.onclick = () => gotoPage(b.dataset.page); });
}

window.addEventListener('DOMContentLoaded', async () => {
  setupNav();
  $('#ansReload').onclick = () => loadAnswers();
  $('#ansRegion').onchange = () => loadAnswers();
  $('#ansScope').onchange = () => loadAnswers();
  $$('.tabs button').forEach(b => { b.onclick = () => loadAnswers(b.dataset.level); });
  $('#ansCsv').onclick = () => window.open(
    `/api/answers.csv?region=${encodeURIComponent($('#ansRegion').value)}&year_from=${$('#ansScope').value}&level=${ansLevel}`, '_blank');

  // 刷题
  $('#quizStart').onclick = () => startQuiz();
  $('#wrongOnly').onclick = startWrongQuiz;
  $('#wrongCsv').onclick = exportWrongCsv;
  $('#wrongClear').onclick = () => {
    const n = Object.keys(wrongBook()).length;
    if (!n) { toast('错题本已经是空的'); return; }
    if (!confirm(`确定清空错题本里的 ${n} 道题？清掉就找不回来了。`)) return;
    localStorage.removeItem(WRONG_KEY);
    syncWrongCount();
    toast('错题本已清空');
  };
  syncWrongCount();

  // 复现题榜
  $('#recReload').onclick = () => loadRecurring(true);
  $('#recModule').onchange = () => loadRecurring(true);
  $('#recRegion').onchange = () => loadRecurring(true);
  $('#recMin').onchange = () => loadRecurring(true);
  $('#recMore').onclick = () => loadRecurring(false);

  $('#doPredict').onclick = doPredict;
  $('#doTrain').onclick = doTrain;
  $('#doReport').onclick = () => {
    window.open(`/api/report?region=${encodeURIComponent($('#predRegion').value)}&year=${$('#predYear').value}`, '_blank');
  };
  $('#doPaper').onclick = doPaper;
  $('#dlPaper').onclick = downloadPaper;
  $('#boardReload').onclick = loadBoard;
  $('#boardRegion').onchange = loadBoard;
  $('#boardModule').onchange = loadBoard;
  $('#brSearch').onclick = () => loadBrowse(1);
  $('#brPrev').onclick = () => loadBrowse(brPage - 1);
  $('#brNext').onclick = () => loadBrowse(brPage + 1);
  try { await loadOverview(); } catch (e) { toast('加载失败：' + e.message); }
});
