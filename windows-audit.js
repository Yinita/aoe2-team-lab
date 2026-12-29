(() => {
  'use strict'
  const baseline = window.WINDOWS_AUDIT
  const el = name => document.getElementById('win-' + name)
  const labels = {
    net_kills: '净击杀更多',
    kills: '击杀更多',
    fewer_losses: '损失更少',
    resources_collected: '累计采集更多',
    army20_value: '20:00 军队价值更高',
    army30_value: '30:00 军队价值更高'
  }
  const pct = v => v == null ? '—' : (100 * v).toFixed(1) + '%'
  const count = x => Number.isSafeInteger(x) && x >= 0
  const fraction = x => Number.isFinite(x) && x >= 0 && x <= 1
  const same = (a, b, keys) => keys.every(k => a[k] === b[k])

  // Accept only the same cohort, model protocol and internally consistent totals.
  // The page cannot authenticate the observations behind a local summary.
  function valid(d) {
    const c = baseline.capacity
    if (!same(d, baseline, ['history_games', 'target_games']) ||
        !same(d.capacity, c, Object.keys(c)) ||
        !same(d.method, baseline.method, ['block','history_min','end_buffer_seconds','day_bootstrap_draws','rng','seed','confidence']) ||
        !same(d.method.army_times_ms, baseline.method.army_times_ms, ['army20_value','army30_value']) ||
        JSON.stringify(d.method.prior) !== JSON.stringify(baseline.method.prior)) return false
    const {reported_games:r, unreported_games:u, eligible_games:g, eligible_pairs:n, model_ties:t} = d
    if (![r,u,g,n,t,d.insufficient_history_pairs].every(count) ||
        r + u !== d.target_games || g > Math.min(c.eligible_games, r, n) ||
        g + u < c.eligible_games || n > Math.min(12 * g, c.eligible_pairs) ||
        n + d.insufficient_history_pairs !== 12 * r || t > Math.min(c.model_ties, n)) return false
    return Object.keys(labels).every(key => {
      const m = d.metrics[key]
      const fields = ['n','wins','days','games','players','pairs','missing','ties','too_short_pairs',
        'too_short_games','observed_players','missing_players','complete_games']
      if (!same(m, baseline.metrics[key], ['reachable_games','max_pairs']) ||
          !fields.every(k => count(m[k])) || m.wins > m.n || m.n > m.max_pairs ||
          m.games > Math.min(m.n, g) || m.days > Math.min(m.games, c.days) ||
          m.pairs > Math.min(m.n, c.pairs) || m.small_sample !== (m.days < 10) ||
          m.n + m.missing + m.ties + m.too_short_pairs !== n - t ||
          m.too_short_games > d.target_games - m.reachable_games ||
          m.observed_players + m.missing_players !== 8 * (r - m.too_short_games) ||
          8 * m.complete_games > m.observed_players || m.players > m.observed_players) return false
      if (!m.n) return !m.days && !m.players && !m.pairs && m.rate === null && m.lo === null &&
        m.hi === null && m.equal_game_rate === null && m.equal_pair_rate === null
      if (!m.days || !m.pairs || m.players < 2 || m.rate !== m.wins / m.n ||
          !fraction(m.equal_game_rate) || !fraction(m.equal_pair_rate)) return false
      return m.days < 2 ? m.lo === null && m.hi === null :
        fraction(m.lo) && fraction(m.hi) && m.lo <= m.hi
    })
  }

  function row(table, label, values) {
    const tr = table.insertRow()
    const head = document.createElement('th')
    head.scope = 'row'
    head.textContent = label
    tr.append(head)
    for (const value of values) tr.insertCell().textContent = value
    return tr
  }

  function render(d, local) {
    const c = d.capacity
    el('source').textContent = local ? 'Windows · 本地预览' : 'Windows · 公开汇总'
    el('source').classList.toggle('warn', local)
    el('count-label').textContent = local ? '本地汇总场次' : '已回传场次'
    el('count').textContent = d.reported_games
    el('cap').textContent = c.eligible_games
    el('max').textContent = d.metrics.net_kills.max_pairs
    el('reset').hidden = !local
    el('error').hidden = true
    el('state').textContent = !d.reported_games
      ? (local ? '本地汇总未计入实测结果' : '尚无实测结果回传') + '，暂时无法计算命中率和区间。'
      : (local ? '本地导入' : '已回传') + ' ' + d.reported_games + ' 场，其中 ' +
        d.eligible_games + ' 场有足够历史可供比较。' +
        (Object.keys(labels).some(k => d.metrics[k].n)
          ? '各项计入数随缺测和同值情况变化。' : '尚无可判定的实测对次。')
    el('detail').textContent = '这批录像最多涉及 ' + c.pairs + ' 组搭档、' + c.days + ' 个比赛日。' +
      d.metrics.army20_value.reachable_games + ' 场达到 20 分钟，' +
      d.metrics.army30_value.reachable_games + ' 场达到 30 分钟。' +
      (d.reported_games ? '汇总中有 ' + d.insufficient_history_pairs + ' 对次历史不足，另有 ' +
        d.model_ties + ' 对次赛前评分相同。' : '')
    el('more').hidden = !d.reported_games
    el('results').replaceChildren()
    el('exclusions').replaceChildren()
    for (const [key, label] of Object.entries(labels)) {
      const m = d.metrics[key]
      const interval = m.lo == null ? (m.days ? '不足两天' : '—') : pct(m.lo) + ' – ' + pct(m.hi)
      const small = m.n > 0 && m.small_sample
      const tr = row(el('results'), label, [m.n + ' / ' + m.max_pairs, pct(m.rate), interval,
        m.days + (small ? ' · 小样本' : '')])
      if (small) tr.lastElementChild.className = 'win-small'
      if (d.reported_games) row(el('exclusions'), label,
        [m.games, m.wins, m.missing, m.ties, m.too_short_pairs, pct(m.equal_game_rate), pct(m.equal_pair_rate)])
    }
  }

  const input = el('file')
  let generation = 0
  el('open').onclick = () => input.click()
  el('reset').onclick = () => {
    generation++
    render(baseline, false)
    el('open').focus()
  }
  input.onchange = async () => {
    const file = input.files[0]
    if (!file) return
    const request = ++generation
    input.value = ''
    try {
      if (!file.size || file.size > 65536) throw new Error()
      const data = JSON.parse(await file.text())
      if (request !== generation) return
      if (!valid(data)) throw new Error()
      render(data, true)
    } catch {
      if (request !== generation) return
      el('error').textContent = '无法载入，请选择这批 67 场的 summary.json。原汇总保留。'
      el('error').hidden = false
    }
  }
  render(baseline, false)
})()
