// All matches are local to this page. Filtered exports never send a request.
(() => {
  'use strict'
  const $ = id => document.getElementById(id)
  const txt = (id, value) => { $(id).textContent = value }
  const make = (tag, value = '', style = '') => {
    const node = document.createElement(tag)
    node.textContent = value
    if (style) node.className = style
    return node
  }
  const data = window.ARCHIVE
  if (!data?.rows?.length) {
    txt('overview','未能加载比赛索引，请刷新或检查 archive-data.js。')
    return
  }
  const labels = {sync:'库存曲线', restored:'已接续', stopped:'已合并', commands:'仅有指令', not_found:'未找到录像', unverified:'未通过核验', pending:'待查', unlinked:'无对局号'}
  const pools = {all:'全部比赛', ranked:'高分团排', pro:'职业赛', show:'表演赛'}
  const priority = Object.keys(labels)
  const number = x => Number.isFinite(x) ? x.toLocaleString('en-US') : '—'
  const digits = n => String(n).padStart(2, '0')
  const seconds = t => Number.isFinite(t) ? Math.floor(t / 60) + ':' + digits(Math.floor(t % 60)) : '—'
  const clock = t => seconds(t / 1000)
  const stamp = t => clock(t) + '.' + String(t % 1000).padStart(3,'0')
  const teamName = t => t === 0 ? '一队' : '二队'
  const side = (g, t) => teamName(t) + (g.winner === t ? '胜' : '')
  const showName = p => p.name === 'Yo' ? 'Mr.Yo' : p.name === 'XuanLv' ? '旋律' : p.name
  const hasChart=g=>['sync','restored'].includes(g?.status)
  const hasCommands = g => ['commands','sync'].includes(g.status)
  const linked = g => g.status !== 'unlinked'
  const named = name => name && !/^(队员|选手|玩家|匿名)/.test(name)
  const rows = [...data.rows].sort((a,b) =>
    priority.indexOf(a.status) - priority.indexOf(b.status) || b.date.localeCompare(a.date) || String(b.mid).localeCompare(String(a.mid)))
  const normalize = value => String(value).toLowerCase().replace(/[._#\s-]/g,'')
  const index = new Map(rows.map(g => {
    const names = g.teams.flat().map(showName).filter(named)
    const aliases = names.map(n => ({'Mr.Yo':'火车', '旋律':'XuanLv', 'Liereyy':'少年'})[n])
    return [g,normalize([g.mid, g.event, g.map, g.date, g.build, ...names, ...aliases].join('/'))]
  }))
  const matches = rows.filter(linked)
  const unlinked = rows.length - matches.length
  const saves = matches.filter(g=>g.saves?.length)
  if (saves.length) {
    const frames=saves.flatMap(g=>g.saves), seats=frames.flatMap(s=>s.players)
    const n=seats.filter(p=>Number.isFinite(p.army_value)).length
    $('snapshot-index').hidden=false
    txt('snapshot-coverage',saves.length+' 场比赛，共 '+frames.length+' 个时点，'+seats.length+' 条选手战损与采集记录，其中 '+n+' 条可核实存活军队价值。快照截至保存时刻，缺失值留空。')
    for(const g of saves) {
      const who=g.teams.flat().find(p=>['Mr.Yo','Yo','旋律','XuanLv'].includes(p.name))
      const a=make('a',(who?showName(who)+' · ':'')+g.map+' · '+g.saves.map(s=>clock(s.time)).join('、')+' ↗')
      a.href='?match='+encodeURIComponent(g.mid)+'#archive-saves'
      a.title='#'+g.mid+' '+g.event
      $('save-links').append(a)
    }
    $('only-saved').onclick=()=>{
      reset('saved')
      $('browse').scrollIntoView({block:'start'})
    }
  }
  const pilotId = '493892817'
  const target = String(new URLSearchParams(location.search).get('match') || pilotId)
  const lookup = $('lookup'), state = $('state'), map = $('map')
  const pageSize = 7
  let pool = 'all', results = [], page = 0, current, roster = []
  const pilot = rows.find(g => String(g.mid) === target) || rows.find(g => String(g.mid) === pilotId) || rows[0]
  if (new URLSearchParams(location.search).get('state')==='saved') state.value='saved'
  if (!linked(pilot)) state.value = 'unlinked'
  const inPool = (g, kind) => kind === 'all' || g.pool === kind
  txt('overview', '截至 ' + data.asof + '，共定位 ' + number(matches.length) + ' 条记录，合并中断段后为 ' + number(matches.filter(g=>g.status!=='stopped').length) + ' 场团战。高分团排要求八人赛前分均达 1,800。')
  if(!matches.some(g=>g.status==='pending')) {
    const n=key=>matches.filter(g=>g.status===key).length
    $('overview').append(make('br'),make('span','已查完全部场次。完整录像 '+n('sync')+' 场，恢复录像 '+n('restored')+' 场，仅有指令 '+n('commands')+' 场，未通过核验 '+n('unverified')+' 场，未找到录像 '+n('not_found')+' 场。'))
    state.querySelector('option[value=pending]')?.remove()
  }
  $('library').hidden = false
  for (const [kind,label] of Object.entries(pools)) {
    const group = matches.filter(g => inPool(g,kind))
    const button = make('button','','pool')
    button.dataset.pool = kind
    const top = make('div','','row'), counts = make('div','','row counts')
    top.append(make('strong',label),make('span',number(group.length)+' 条'))
    for (const [name, count] of [['有指令',group.filter(hasCommands).length],['有曲线',group.filter(g => hasChart(g)).length]]) {
      const element = make('span')
      element.append(make('b',number(count)),name)
      counts.append(element)
    }
    button.append(top,counts)
    button.onclick = () => {
      pool = kind
      if (state.value === 'unlinked') state.value = ''
      fillMaps()
      filter()
    }
    $('pools').append(button)
  }
  txt('unlinked','另有 ' + number(unlinked) + ' 场无对局号 ↘')
  $('unlinked').hidden = !unlinked
  $('unlinked').onclick = () => {
    reset('unlinked')
    $('browse').scrollIntoView({block:'start'})
  }
  function fillMaps() {
    const previous = map.value
    const list = [...new Set(rows.filter(g => inPool(g,pool)).map(g => g.map).filter(Boolean))].sort((a,b) => a.localeCompare(b,'zh'))
    map.length = 1
    for (const name of list) map.add(new Option(name,name))
    if (list.includes(previous)) map.value = previous
  }
  function filter(selected = current, initial = false) {
    const words = lookup.value.trim().split(/\s+/).map(normalize).filter(Boolean)
    for (const button of $('pools').children) button.setAttribute('aria-pressed', button.dataset.pool === pool)
    results = rows.filter(g =>
      inPool(g,pool) && (!map.value || g.map === map.value) &&
      (state.value === 'saved' ? Boolean(g.saves?.length) : state.value === 'parsed' ? hasCommands(g) : state.value ? state.value === g.status : linked(g)) &&
      words.every(word => index.get(g).includes(word)))
    const position = results.indexOf(selected)
    page = Math.floor(Math.max(0, position) / pageSize)
    const pages = Math.ceil(results.length / pageSize)
    $('page').replaceChildren()
    for (let i = 0; i < pages; i++) $('page').add(new Option('第 '+(i+1)+' / '+pages+' 页',i))
    for (const [id,label,total] of [
      ['list-csv','清单',results.length],
      ['batch-commands','指令',results.filter(hasCommands).length],
      ['batch-stock','库存',results.filter(g => hasChart(g)).length],
      ['batch-saves','存档',results.filter(g=>g.saves?.length).length],
    ]) {
      $(id).disabled = total === 0
      txt(id,label + ' ' + number(total) + ' ↓')
      $(id).title = '导出筛选范围内 ' + number(total) + ' 场比赛的' + label + ' CSV'
    }
    $('pages').hidden = pages < 2
    txt('found', number(results.length) + ' 场 · ' + pools[pool])
    choose(position >= 0 ? selected : results[0], initial)
    pageView()
  }
  function status(node,g) {
    node.textContent = g.status==='restored' && !g.prior ? '仅恢复段' : g.saves?.length && g.status==='sync' ? '有存档' : labels[g.status]
    node.dataset.state = g.status
  }
  function pageView() {
    $('page').value = String(page)
    $('prev').disabled = page <= 0
    $('next').disabled = (page + 1) * pageSize >= results.length
    $('results').replaceChildren()
    if (!results.length) $('results').append(make('p','未找到相符比赛。请更换关键词或清空筛选。','empty'))
    for (const g of results.slice(page * pageSize, (page + 1) * pageSize)) {
      const item = make('button','','entry')
      const top = make('div','','row'), badge = make('span','','badge')
      status(badge,g)
      top.append(make('strong',g.map || '未注明地图'),badge)
      const names = g.teams.map(team => team.map(showName).filter(named).join(' / ')).filter(Boolean).join(' vs ')
      item.append(top,make('span', names || g.event || pools[g.pool], 'names'),
        make('small',[g.date.slice(0,10),linked(g) ? '#'+g.mid : '',pools[g.pool]].filter(Boolean).join(' · ')))
      item.setAttribute('aria-current', g === current)
      item.onclick = () => {
        for (const button of $('results').children) button.setAttribute('aria-current',button === item)
        choose(g)
        $('detail').scrollIntoView({block:'start'})
        if (matchMedia('(max-width:810px)').matches) $('detail').focus({preventScroll:true})
      }
      $('results').append(item)
    }
  }
  function paginate(index) {
    page = index
    pageView()
    $('browse').scrollIntoView({block:'start'})
    $('results').firstElementChild?.focus({preventScroll:true})
  }
  function reset(value) {
    pool = 'all'
    lookup.value = map.value = ''
    state.value = value
    fillMaps()
    filter(value ? null : pilot)
  }
  $('page').onchange = e => paginate(Number(e.target.value))
  $('prev').onclick = () => paginate(page - 1)
  $('next').onclick = () => paginate(page + 1)
  $('reset').onclick = () => reset('')
  lookup.oninput = map.onchange = state.onchange = () => filter(null)
  function choose(g, initial = false) {
    current = g
    $('detail').hidden = !g
    if (!g) return
    if (!initial && location.protocol !== 'file:') history.replaceState(null,'','?match=' + encodeURIComponent(g.mid) + '#detail')
    const size = g.teams.map(t => t.length).join('v')
    txt('title',(g.map || '未注明地图') + ' · ' + size)
    status($('status'),g)
    const meta = [g.date + (linked(g) ? ' 北京时间' : ' 赛报日期'), g.event, g.minimum != null ? '最低分 ' + number(g.minimum) : null, g.end ? '时长 ' + clock(g.end) : null]
    $('identity').replaceChildren(...meta.filter(Boolean).map(v => make('span',v)))
    if (linked(g)) {
      const link = make('a','#' + g.mid + ' ↗')
      link.href = '?match=' + encodeURIComponent(g.mid) + '#detail'
      link.title = '本场的固定链接'
      $('identity').append(link)
    }
    txt('attribution',[g.source, g.build ? '游戏构建 ' + g.build : null, linked(g) && g.checked != null ? '已查录像视角 ' + g.checked + ' / ' + g.total : null].filter(Boolean).join(' · '))
    const missing = {
      commands:'本场可核对部分指令，尚无可验证的同步库存记录。',
      pending:'本场仍待查找或处理录像。以下仅列赛前阵容和已知赛果。',
      stopped:'本段中断，原始赛果已排除。打开续局可查看合并后的库存与恢复存档。',
      unverified:'本场录像未通过核验。以下仅列阵容和已知赛果。',
      unlinked:'赛程资料中缺少可定位的对局号。本场单独列出，不计入录像覆盖率。',
      not_found:'已检查的视角未找到可用录像。以下仅列阵容和已知赛果。'
    }
    roster = g.teams.flatMap((team,t) => team.map(p => ({...p,t,name:showName(p),label:teamName(t)+' · '+showName(p)})))
    $('no-chart').hidden = hasChart(g)
    $('chart').hidden = !hasChart(g)
    txt('no-chart',missing[g.status] || '')
    txt('roster-title',hasCommands(g) ? '选手与指令' : '对局阵容')
    txt('footnote',hasCommands(g) ? '升代采用完成时刻。进贡与受贡按本金计算。横杠表示无可核验记录。' : '已知的胜方标有“胜”。队员编号只在本场有效。')
    if (g.status==='stopped') {
      const link=make('a',' 查看续局 #'+g.continued+' ↗')
      link.href='?match='+g.continued+'#archive-saves'
      $('no-chart').append(link)
      txt('footnote','同一场比赛仅保留恢复后确认的胜负。')
    }
    if (g.status==='restored' && !g.prior) txt('footnote','只有恢复后的录像，存档时钟为 '+stamp(g.resume)+'。曲线从此后的第一个同步点开始，不补写前半局。该局不纳入指令与库存回测。')
    if (g.status==='restored' && g.prior) {
      const chain=['#'+g.prior,...(g.intermediate||[]).map(p=>'#'+p.mid+'（'+stamp(p.time)+'）'),'#'+g.mid+'（'+stamp(g.resume)+'）']
      txt('footnote','库存接续顺序为 '+chain.join(' → ')+'。括号内为各段恢复时钟，重叠读数已剔除。该局未用于指令与库存相关性回测。')
    }
    $('commands-csv').hidden = !hasCommands(g)
    const table = $('players')
    table.replaceChildren()
    const heading = table.createTHead().insertRow()
    const fields = ['选手','文明']
    if (hasCommands(g)) fields.push('封建','城堡','帝王','eAPM','进贡','受贡')
    for (const field of fields) heading.append(make('th',field))
    const bodies = g.teams.map(() => table.createTBody())
    for (const p of roster) {
      const row = bodies[p.t].insertRow()
      const name = row.insertCell()
      name.append(make('span',side(g,p.t),'team'+(g.winner === p.t ? ' won' : '')),make('i','','mark'),p.name)
      row.insertCell().textContent = p.civ || '—'
      if (hasCommands(g)) {
        for (const value of [seconds(p.feudal),seconds(p.castle),seconds(p.imperial),number(p.eapm),number(p.sent),number(p.received)]) row.insertCell().textContent = value
      }
    }
    if (hasChart(g)) setChart(g)
    window.drawArchiveSaves?.(g)
  }

  // Time is measured from engine start. Keep the recorded milliseconds, never interpolate.
  const left = $('left'), right = $('right'), step = $('step'), plot = $('plot')
  const colors = ['#00695d','#a9491c']
  let coords
  function setChart(g) {
    for (const select of [left,right]) {
      select.replaceChildren()
      roster.forEach((p,i) => select.add(new Option(p.label,i)))
    }
    const focus = ['Mr.Yo','旋律'].map(name => roster.findIndex(p => p.name === name)).filter(i => i >= 0)
    const a = focus[0] ?? 0
    left.value = a
    right.value = focus[1] ?? roster.findIndex(p => p.t !== roster[a].t)
    step.max = g.end || g.clock.at(-1)
    step.value = g.clock.reduce((last,t) => t <= 1200000 ? t : last,g.clock[0])
    txt('readings',(g.prior?'续接 #'+g.prior+' · ':'')+number(g.clock.length)+' 个同步点 · 最后读数 '+stamp(g.clock.at(-1))+' · 仅显示库存余额')
    draw()
  }
  function draw() {
    if (!hasChart(current)) return
    const times = current.clock, end = current.end || times.at(-1) || 1
    const selected = [Number(left.value),Number(right.value)]
    const values = selected.map(i => current.bank[i])
    $('players').querySelectorAll('.mark').forEach((mark,i) => {
      mark.className = 'mark ' + (selected[0] === i ? 'left' : selected[1] === i ? 'right' : '')
    })
    const w = Math.max(210,plot.clientWidth), h = w < 460 ? 176 : 211
    const x0 = w < 410 ? 42 : 51, x1 = w - 8, base = h - 23, top = 15
    const peak = Math.max(1,...values[0],...values[1])
    const unit = 10 ** Math.max(0, Math.floor(Math.log10(peak / 4)))
    const ymax = 4 * Math.ceil(peak / 4 / unit) * unit
    const x = t => x0 + (x1-x0) * t / end
    const y = value => base - (base-top) * value / ymax
    const labels = Math.max(2,Math.floor((x1-x0)/60))
    const spacing = Math.ceil(end / 60000 / labels)
    const interval = ([1,2,5,10,15,20,30,60,90,120].find(v => v >= spacing) || spacing) * 60000
    let svg = ''
    for (let j = 0; j <= 4; j++) {
      const v = ymax * j/4
      svg += '<path stroke="#dce4dc" d="M'+x0+' '+y(v)+'H'+x1+'"/><text text-anchor="end" x="'+(x0-6)+'" y="'+(y(v)+4)+'">'+number(v)+'</text>'
    }
    for (let t = 0; t <= end && x(t) <= x1-46; t += interval) {
      svg += '<text x="'+x(t)+'" y="'+(h-4)+'" text-anchor="'+(t===0 ? 'start' : 'middle')+'">'+clock(t)+'</text>'
    }
    svg += '<text x="'+x1+'" y="'+(h-4)+'" text-anchor="end">'+clock(end)+'</text>'
    values.forEach((series,i) => {
      const points = times.map((t,j) => x(t).toFixed(2)+','+y(series[j]).toFixed(2)).join(' ')
      svg += '<polyline points="'+points+'" stroke="'+colors[i]+'" stroke-width="1.8" stroke-linejoin="round" fill="none"/>'
    })
    svg += '<line id="hair" y1="'+top+'" y2="'+base+'" stroke="#536e66" stroke-dasharray="3 3"/>'
    for (const color of colors) svg += '<circle r="4.7" fill="'+color+'" stroke="white" stroke-width="1.4"/>'
    // SVG contains calculated coordinates and fixed styles only. Names are set via DOM text.
    plot.innerHTML = '<svg width="100%" viewBox="0 0 '+w+' '+h+'" role="img" aria-label="两名选手的四资源库存合计走势" fill="#5a6c66" font-size="11">'+svg+'</svg>'
    coords = {selected,times,end,values,x,y,x0,x1}
    updateStamp()
  }
  function updateStamp() {
    const {times,values,x,y,selected} = coords
    const j = nearest(Number(step.value)), cx = x(times[j])
    const t = stamp(times[j])
    txt('stamp',t)
    $('hair').setAttribute('x1',cx)
    $('hair').setAttribute('x2',cx)
    plot.querySelectorAll('circle').forEach((circle,i) => {
      circle.setAttribute('cx',cx)
      circle.setAttribute('cy',y(values[i][j]))
      txt(i ? 'b-value' : 'a-value',number(values[i][j]))
    })
    step.setAttribute('aria-valuetext',[t,...selected.map((p,i) => roster[p].label + ' ' + number(values[i][j]))].join('，'))
  }
  function nearest(t) {
    return coords.times.reduce((best,v,i,times) => Math.abs(v-t) < Math.abs(times[best]-t) ? i : best,0)
  }
  function track(e) {
    const {times,x0,x1,end} = coords
    const t = (e.clientX - plot.getBoundingClientRect().left - x0)/(x1-x0)*end
    const observed = times[nearest(t)]
    if (observed !== Number(step.value)) {
      step.value = observed
      updateStamp()
    }
  }
  step.oninput = updateStamp
  step.onchange = () => { step.value = coords.times[nearest(Number(step.value))] }
  step.onkeydown = e => {
    const {times} = coords
    const j = nearest(Number(step.value))
    const move = {ArrowLeft:-1, ArrowDown:-1, ArrowUp:1, ArrowRight:1, PageUp:10, PageDown:-10, Home:-times.length, End:times.length}
    if (!Object.hasOwn(move,e.key)) return
    e.preventDefault()
    step.value = times[Math.max(0, Math.min(times.length-1,j+move[e.key]))]
    updateStamp()
  }
  plot.onpointermove = plot.onclick = track
  for (const select of [left,right]) select.onchange = () => {
    if (left.value === right.value) {
      const other = select === left ? right : left
      other.value = coords.selected[select === left ? 0 : 1]
    }
    draw()
  }
  window.addEventListener('resize',draw)

  function cell(value) {
    if (value == null) return ''
    if (typeof value === 'number') return String(value)
    const safe = /^[\s]*[=+\-@]/.test(value) ? "'" + value : value
    return '"' + String(safe).replaceAll('"','""') + '"'
  }
  function download(name, lines) {
    // Chunk long-form exports to avoid building one large array of all player ticks.
    const chunks = ['\uFEFF']
    let block = ''
    for (const row of lines) {
      block += row.map(cell).join(',') + '\r\n'
      if (block.length >= 262144) {
        chunks.push(block)
        block = ''
      }
    }
    chunks.push(block)
    const href = URL.createObjectURL(new Blob(chunks,{type:'text/csv;charset=utf-8'}))
    const link = make('a')
    link.href = href
    link.download = name + '.csv'
    link.click()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
  }
  $('stock-csv').onclick = () => download('stock-'+current.mid,[
    ['match_id','game_time_ms', ...roster.map(p => p.label + ' 库存')],
    ...current.clock.map((t,i) => [current.mid,t,...current.bank.map(series => series[i])])
  ])
  function* commandRows(games) {
    yield ['match_id','队伍','队内序号','选手','文明','封建秒','城堡秒','帝王秒','eAPM','进贡','受贡','来源']
    for (const g of games) {
      if (!hasCommands(g)) continue
      for (const [t,team] of g.teams.entries()) {
        for (const [i,p] of team.entries()) {
          yield [g.mid,t+1,i+1,showName(p),p.civ,p.feudal,p.castle,p.imperial,p.eapm,p.sent,p.received,g.source]
        }
      }
    }
  }
  function* stockRows(games) {
    yield ['match_id','game_time_ms','队伍','队内序号','选手','四资源库存合计']
    for (const g of games) {
      if (!hasChart(g)) continue
      const seats = g.teams.flatMap((team,t) => team.map((p,i) => [t+1,i+1,showName(p)]))
      for (const [j,ms] of g.clock.entries()) {
        for (const [i,seat] of seats.entries()) yield [g.mid,ms,...seat,g.bank[i][j]]
      }
    }
  }
  $('batch-saves').onclick = () => download('snapshots-'+data.asof,window.archiveSaveRows(results))
  $('batch-stock').onclick = () => download('stock-filtered-'+data.asof,stockRows(results))
  $('batch-commands').onclick = () => download('commands-filtered-'+data.asof,commandRows(results))
  $('commands-csv').onclick = () => download('commands-'+current.mid,commandRows([current]))
  $('list-csv').onclick = () => download('archive-'+data.asof,[
    ['match_id','北京时间或赛报日期','比赛范围','赛事','地图','最低分','一队','二队','胜方队号','数据状态','来源','游戏构建','时长毫秒','同步点数','已查视角','总人数'],
    ...results.map(g => [linked(g) ? g.mid : null,g.date,pools[g.pool],g.event,g.map,g.minimum,
      ...g.teams.map(team => team.map(showName).join(' / ')),g.winner != null ? g.winner+1 : null,
      labels[g.status],g.source,g.build,g.end,g.clock?.length,g.checked,g.total])
  ])
  fillMaps()
  filter(pilot,true)
})()
