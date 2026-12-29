/* Non-final engine counters and strictly out-of-sample checks. */
(() => {
'use strict'
const byId = id => document.getElementById(id)
const num = (x,n=2) => Number.isFinite(x) ? x.toLocaleString('en-US',{maximumFractionDigits:n}) : '—'
const pct = x => Number.isFinite(x) ? (100*x).toFixed(1)+'%' : '—'
const score = x => Number.isFinite(x) ? x.toFixed(5) : '—'
const clock = ms => Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')+'.'+String(ms%1000).padStart(3,'0')
const el = (tag,value,cls) => {
  const node=document.createElement(tag)
  if (value!=null) node.textContent=value
  if (cls) node.className=cls
  return node
}
function grid(labels, rows) {
  const box=el('div',null,'scroll'), table=el('table',null,'checks')
  box.tabIndex=0
  const head=table.createTHead().insertRow()
  labels.forEach(k=>head.append(el('th',k)))
  const body=table.createTBody()
  for(const values of rows) {
    const row=body.insertRow()
    for(const x of values)row.insertCell().textContent=x
  }
  box.append(table)
  return box
}
const fields={enemy_kills:'击杀敌军',deaths_to_enemies:'被敌击杀',losses:'单位损失',converted_away:'被招降',conversions:'招降',resources_collected:'累计采集',army_value:'存活军队价值',military_population:'军队人口',food_collected:'食物',wood_collected:'木材',gold_collected:'黄金',stone_collected:'石料',enemy_buildings_razed:'拆敌建筑',buildings_lost:'建筑损失',civilian_population:'经济人口',all_units_value:'全部单位价值',dying_military:'死亡动画中的军队',dying_civilians:'死亡动画中的民用单位',army_check_method:'军队验算方法'}
const units={42:'巨型投石机（展开）',331:'巨型投石机（打包）',1904:'火箭车',4:'弓箭手',2711:'精锐 Jomsviking',827:'高丽战车',125:'僧侣'}
window.archiveSaveRows = function* (games) {
  yield ['局号','来源录像号','游戏毫秒','距终局毫秒','队','队内序号','选手','文明','地图','数据来源',...Object.values(fields)]
  for(const g of games) {
    if (!g.saves?.length) continue
    const roster=g.teams.flat()
    for(const s of g.saves) {
      for(const [index,p] of s.players.entries()) {
        const size=g.teams[0].length
        yield [g.mid,s.recording||g.mid,s.time,s.remaining,1+Math.floor(index/size),index%size+1,roster[index].name,roster[index].civ,
          g.map,g.resume?'恢复存档':'局中存档',...Object.keys(fields).map(k=>p[k])]
      }
    }
  }
}
function download(g,frame,names) {
  const values=[['局号','游戏毫秒','距终局毫秒','队','选手',...Object.values(fields)],...frame.players.map((p,i)=>[g.mid,frame.time,frame.remaining,1+Math.floor(i/g.teams[0].length),names[i],...Object.keys(fields).map(k=>p[k])])]
  const safe=x=>'"'+String(x??'').replace(/^[=+@-]/,"'$&").replace(/"/g,'""')+'"'
  const url=URL.createObjectURL(new Blob(['\uFEFF'+values.map(r=>r.map(safe).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}))
  const a=el('a');a.href=url;a.download='snapshot-'+g.mid+'-'+frame.time+'.csv';a.click()
  setTimeout(()=>URL.revokeObjectURL(url),1500)
}
window.drawArchiveSaves=g=>{
  const panel=byId('archive-saves')
  panel.hidden=!g.saves?.length
  panel.replaceChildren()
  if(panel.hidden)return
  const names=g.teams.flat().map(p=>p.name)
  for (const s of g.saves) {
    const top=el('div',null,'row')
    const dl=el('button','存档 CSV ↓')
    dl.onclick=()=>download(g,s,names)
    top.append(el('h3',(g.resume?'恢复时存档 · ':'游戏存档 · ')+clock(s.time)),dl)
    const labels=names.map((name,i)=>(i<g.teams[0].length?'一队 ':'二队 ')+name)
    const view=(keys)=>grid(['选手',...keys.map(k=>fields[k])],s.players.map((p,i)=>[labels[i],...keys.map(k=>num(p[k]))]))
    panel.append(top,el('p','来源 #'+(s.recording||g.mid)+'，距正式终局 '+(s.remaining/1000).toFixed(3)+' 秒。下表记录保存瞬间的状态，不能代替终局结算。','note'))
    for(const [i,p] of s.players.entries()) {
      if(!['Mr.Yo','Yo','旋律','XuanLv'].includes(names[i]))continue
      const focus=el('div',null,'snap-focus')
      for(const [key,val] of [['选手',names[i]],['击杀 / 被击杀',num(p.enemy_kills)+' / '+num(p.deaths_to_enemies)],['累计采集',num(p.resources_collected)],['存活军队价值',num(p.army_value)]]) {
        const item=el('div')
        item.append(el('span',key),el('strong',val))
        focus.append(item)
      }
      panel.append(focus)
    }
    panel.append(view(['enemy_kills','deaths_to_enemies','resources_collected','army_value','military_population']))
    const duels=el('details')
    duels.append(el('summary','按对手拆分击杀与战损'))
    duels.append(el('p','每格为行选手击杀列对手的单位数 / 被列对手击杀的单位数。双方逐项核对，招降单列。','note'))
    const size=g.teams[0].length
    const label=(t,i)=>g.teams[t][i].name+' · '+g.teams[t][i].civ
    const duelRows=s.players.slice(size).map((p,i)=>[label(1,i),...p.duels.map(([k,d])=>k+' / '+d),p.enemy_kills+' / '+p.deaths_to_enemies])
    duels.append(grid(['二队 ＼ 一队',...g.teams[0].map((_,i)=>label(0,i)),'合计'],duelRows))
    const focus=names.findIndex(name=>['Mr.Yo','Yo','旋律','XuanLv'].includes(name))
    if(focus>=0){
      const opponent=focus<size?1:0
      const stats=s.players[focus].duels.map(([k,d],i)=>({k,d,name:label(opponent,i)})).filter(x=>x.k+x.d>0).sort((a,b)=>b.k+b.d-a.k-a.d)
      if(stats.length)panel.append(el('p',names[focus]+' 交手明细　'+stats.map(x=>x.name+'（'+x.k+' 杀 / '+x.d+' 损）').join('，'),'note'))
    }
    panel.append(duels)
    const details=el('details')
    details.append(el('summary','四资源、损失与军队价值明细'),view(['food_collected','wood_collected','gold_collected','stone_collected','civilian_population']),view(['losses','converted_away','conversions','enemy_buildings_razed','buildings_lost','all_units_value']))
    if(s.players.some(p=>p.army_check_method==='live_with_dying')) {
      details.append(el('p','部分分类人口仍含处于死亡动画的单位。只有总人口、两类人口与单独识别的死亡实体逐项吻合时，才剔除死亡实体后计算存活军队成本。表中人口沿用原读数。','note'),view(['dying_military','dying_civilians']))
    }
    for(const [i,p] of s.players.entries()) {
      if(!p.units?.length)continue
      details.append(el('p',labels[i]+'　'+p.units.map(u=>(units[u.id]||'单位 #'+u.id)+' '+u.count+' × '+num(u.cost)).join(' ＋ ')+' ＝ '+num(p.army_value),'note'))
    }
    details.append(el('p','单位损失含被招降，另列被敌军击杀数。累计采集按存档中的原始四资源累计值相加，显示时四舍五入。军队价值按该时刻存活的军事单位逐个核对所属玩家、兵种与造价，四资源按 1∶1 相加，不含经济单位和建筑。人口或价格核对失败时留空。全部单位价值是游戏的独立字段，包含经济单位。','note'))
    panel.append(details)
  }
}
const result=window.ARCHIVE_MODEL
const root=byId('archive-validation')
if(!result||!root)return
root.hidden=false
root.className='box'
root.append(el('h2','录像覆盖与选手比较'))
const cohorts=[]
for (const name of ['Mr.Yo','旋律','CNZS_KK','TheZero']) {
  const games=window.ARCHIVE.rows.filter(g=>g.pool==='ranked' && g.teams.flat().some(p=>p.name===name))
  const full=games.filter(g=>g.status==='sync')
  const rest=games.filter(g=>g.status!=='sync')
  const wins=rows=>rows.length ? rows.filter(g=>g.teams[g.winner]?.some(p=>p.name===name)).length+' / '+rows.length : '—'
  if(games.length)cohorts.push([name,games.length,full.length,pct(full.length/games.length),wins(full),wins(rest),games.filter(g=>g.saves?.length).length])
}
root.append(grid(['选手','高分团排','完整录像','覆盖率','完整组 胜 / 场','其余组 胜 / 场','战损存档'],cohorts))
root.append(el('p','仅含八人赛前分均达 1,800 的 4v4，同场选手各计一次。职业比赛单列。两组胜率可能因录像保留时间、地图或阵容不同而有差异，不能直接作为个人实力。','note'))
root.append(el('h3','赛前评分与个人表现'))
root.append(el('p','只比较同队且各自有至少 5 场历史的选手。统计赛前个人评分较高者，在同一场中对应指标领先的比例。每局可以有多对队友，区间按比赛日整组重抽。','note'))
const metrics={castle:'更早升城',eapm:'eAPM 更高',bank20:'库存更多'}
const records=[]
for(const [key,label] of [['ranked','全员 1800+'],['pro','职业赛']]){
  const pool=result[key]
  for(const [field,name] of Object.entries(metrics)) {
    const x=pool.metrics[field]
    records.push([label,name,x.games+' 局',x.wins+' / '+x.n,pct(x.rate),pct(x.lo)+' 至 '+pct(x.hi),pct(x.equal_game_rate)])
  }
}
root.append(grid(['比赛池','指标','可比比赛','队友对','按对等权','95% 区间','按局等权'],records))
root.append(el('p','高分团排每月初冻结模型。职业赛仅用正赛和资格赛，按系列赛首日冻结，按 180 天半衰期加权。库存取 19:40 至 20:00 最后一次读数。缺失或平手不计，角色分工与录像可用性都会影响结果。库存高低没有固定的优劣方向。','note'))
const x=result.ranked.forecast.both
root.append(el('h3','历史指令能否改善后续团排预测？'))
root.append(el('p','只选双方都至少有一人具备历史录像的后续比赛，共 '+x.n+' 场。Brier 误差越低越好，改善量为基线误差减去新误差。','note'))
root.append(grid(['预测输入','Brier 误差','改善量','按比赛日重抽 95% 区间'],[['赛前基线',score(x.baseline),'—','—'],...['castle','eapm'].map((k,i)=>[i?'追加历史 eAPM':'追加历史升城',score(x[k].brier),score(x[k].gain),score(x[k].lo)+' 至 '+score(x[k].hi)])]))
root.append(el('p','两种扩展分别只加入此前月份相对同队队友的历史指标。区间跨零时，无法确定预测有改善。没有把赛后数据、库存或零星存档里的战损直接计入个人评分。','note'))
})()
