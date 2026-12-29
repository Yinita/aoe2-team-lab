// Verified post-game observations stay outside Ratings.fit, including on historical views.
window.Inside = (() => {
  'use strict'
  const {games,fields,audit,forecast,official=[]}=window.OBS
  const E=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
  const mm=s=>Number.isFinite(s)?Math.floor(s/60)+':'+String(s%60).padStart(2,'0'):'—'
  const val=(n,k)=>Number.isFinite(n)?n.toFixed(k):'—'
  const pct=n=>Number.isFinite(n)?(100*n).toFixed(1)+'%':'—'
  const display=n=>({Yo:'Mr.Yo',XuanLv:'旋律',CNZS_KK:'CNZS_KK'}[n]||n.replaceAll('_',' '))
  const has=id=>Object.hasOwn(games,id)
  const btn=id=>has(id)?'<button class="ob-link" data-ob="'+id+'">局内数据 ↗</button>':''
  let list=[],modal,first=true
  const labels={Archer:'步弓手','Scout Cavalry':'斥候骑兵',Knight:'骑士',Skirmisher:'掷矛手',Spearman:'长矛兵',Militia:'民兵',Monk:'僧侣','Camel Rider':'骆驼骑兵','Light Cavalry':'轻骑兵','Cavalry Archer':'骑射手','Eagle Scout':'鹰斥候',Galley:'箭船','Fire Galley':'喷火筏',Crossbowman:'弩手'}
  const unpack=([name,civ,...values])=>({name,civ,...Object.fromEntries(fields.map((k,i)=>[k,values[i]]))})
  function testForecast(){
    if(!forecast)return ''
    const f=forecast.overall
    return '<details class="ob-test"><summary>用历史录像能否更准确地预测下一局？</summary>'+
      '<p>本地 4v4 · 按月预测，三个池分开训练。对同一批后来开赛的比赛，比较只用历史赛果拟合的模型与分别加一项历史指标的模型。表中为胜率预测的均方误差（Brier 分数），越低越好。</p>'+
      '<div class="ob-tr ob-fc ob-first"><span>有历史录像</span><span>原模型</span><span>加升城</span><span>加 eAPM</span></div>'+
      [['至少一方',f.any],['双方都有',f.both],['6666 双方',forecast.pools['6666'].both]].map(([k,r])=>'<div class="ob-tr ob-fc"><strong>'+k+'<small>'+r.n.toLocaleString('en-US')+' 局</small></strong><span>'+val(r.baseline,6)+'</span><span>'+val(r.castle.brier,6)+'</span><span>'+val(r.eapm.brier,6)+'</span></div>').join('')+
      '<p>在当前样本中，两项指标都没有稳定降低误差，暂不用于排名。这里的局数是之后参加的比赛数，历史录像可以被复用。</p>'+
      '<p>先计算每人在历史录像中比队友早升城、eAPM 更高的相对表现。逐对胜记 1，平记 0，负记 −1，缺项跳过。每局取均值后，以 5 场中性先验收缩，再分别加入两队历史表现之和的差值。训练与检验的每一场都只用其开赛月份以前已结束的记录。没有历史时给中性值。</p></details>'
  }
  function check(){
    const rows=[['综合',audit.overall],['团队排位',audit.pools.ranked],['其他房间',audit.pools.lobby],['6666',audit.pools['6666']]]
    function metric(m){
      return m.n?'<b>'+pct(m.rate)+'</b>　'+m.wins+' / '+m.n+'<small>'+pct(m.lo)+' – '+pct(m.hi)+' · '+m.games+' 局</small>':'—'
    }
    return '<details class="ob-test"><summary>赛前分数与队友间的局内差异有多大关联？</summary>'+
      '<p>独立的 4v4 检验 · 使用本地全期样本，包含普通分段，不随上方筛选变化。比较同一队两个玩家，赛前个人参数较高者，在本局是否也更早升城、有效操作更高？</p>'+
      '<div class="ob-tr ob-first"><span>样本池</span><span>更早到城堡</span><span>更高 eAPM</span></div>'+
      rows.map(([k,r])=>'<div class="ob-tr"><strong>'+k+'</strong><span>'+metric(r.castle)+'</span><span>'+metric(r.eapm)+'</span></div>').join('')+
      '<p>分子为满足条件的队友对数，分母为可比较的队友对数，随机排序的参照是 50%。灰字为按比赛日重抽 3,000 次的 95% 区间和局数。同局多人、同人多局，比较对数不能当作独立场次。</p>'+
      '<p>三个池各自按北京时间每月月初重训，只用此前结束的比赛，固定同一组正则强度。共 '+audit.overall.matched_games+' 局通过全员与分队校验，'+audit.overall.eligible_games+' 局有符合条件的队友对。每人至少有 5 局历史，缺值与平局不计。文明、打法、位置、录像覆盖偏差都会影响结果。两项关联较弱，不能验证个人对胜负的贡献，也不能外推职业排名。</p></details>'
  }
  function mount(rows,kind){
    const target=document.getElementById('ob-panel')
    list=rows.filter(r=>has(r.id)).sort((a,b)=>Number(b.id)-Number(a.id))
    const preferred=kind==='kk'?'482142010':kind==='pro'?'487059226':'493892817'
    const choices=list.map(r=>'<option value="'+r.id+'" '+(String(r.id)===preferred?'selected':'')+'>'+E(r.date.slice(0,10))+' · '+E(r.map)+' · '+E(r.label)+' · #'+r.id+'</option>').join('')
    target.innerHTML='<div class="ob-head"><div><strong>局内复盘</strong> <span>'+list.length+' / '+rows.length+' 局有数据</span></div>'+
      (list.length?'<div class="ob-select"><select aria-label="选择有局内数据的比赛">'+choices+'</select><button class="ob-action">查看这局 ↗</button></div>':'')+'</div>'+
      '<p>'+(list.length?'可核对双方升代、前 20 分钟排队等记录。':'当前筛选尚无可匹配的局内记录。')+
      (kind==='pro'?'榜单只用赛果。':'未把缺失数据算作零。')+
      (kind==='duel'&&!list.length?' <a href="index.html#match-487059226">查看火车的职业赛示例 ↗</a>':'')+'</p>'+check()+testForecast()
    if(list.length)target.querySelector('button.ob-action').onclick=()=>open(target.querySelector('select').value)
    if(first){
      first=false
      const m=location.hash.match(/^#match-(\d+)$/)
      if(m)open(m[1])
    }
  }
  function entries(name,rows){
    const hit=rows.filter(g=>has(g[0]))
    if(!hit.length)return '<p>该选手在本期暂无已核对的局内记录。</p>'
    const ps=hit.flatMap(g=>games[g[0]].slice(2).flat().filter(p=>p[0]===name).map(unpack))
    const median=k=>{
      const v=ps.map(p=>p[k]).filter(Number.isFinite).sort((a,b)=>a-b), i=Math.floor(v.length/2)
      const m=v.length?(v[i]+v[Math.floor((v.length-1)/2)])/2:null
      return (k==='castle'?mm(m==null?null:Math.round(m)):val(m,1))+'（'+v.length+' 局）'
    }
    return '<div class="ob-profile"><b>局内数据 '+hit.length+' / '+rows.length+' 局</b> · 有记录的中位数<br>升城 '+median('castle')+'　eAPM '+median('eapm')+'<br>各图打法不同，缺项不计。下方可筛选有数据的场次。</div>'
  }
  const tabs=[
    ['升代时间',['封建','城堡','帝王'],p=>[mm(p.feudal),mm(p.castle),mm(p.imperial)],
     '记录完成升代的游戏时间。横线表示未达到或没有可靠记录。时间条依次标出封建、城堡和帝王的到达时刻。各图开局资源、分工和文明不同，升代速度不能单独判断发挥。'],
    ['生产指令',['首笔军令','军事排队','村民排队','主要兵种'],p=>[mm(p.first_army),val(p.army20,0),val(p.vill20,0),labels[p.main_army]||p.main_army||'—'],
     '首笔军令指全场首次可识别的军队生产指令。其余三项限前 20 游戏分钟，局短、提前退出或缺记录时留空。按排队数量累计，含战船、僧侣和攻城单位。重发、取消和未识别的兵种会造成偏差，不能据此推断实际兵力或击杀。'],
    ['操作与市场',['eAPM','经济','军事','卖出得金','买入花金'],p=>[val(p.eapm,1),val(p.eco_apm,1),val(p.military_apm,1),val(p.gold_received,0),val(p.gold_spent,0)],
     '前三列为全局每分钟有效操作数及经济、军事分类。后两列为市场交易中的黄金收入与支出，不含资源采集总量。操作频率受兵种和任务分配影响。']
  ]
  function open(id){
    const game=list.find(r=>String(r.id)===String(id))
    if(!game)return
    if(!modal){
      modal=document.createElement('dialog');modal.className='ob-modal';modal.setAttribute('aria-labelledby','ob-title')
      document.body.append(modal)
      modal.addEventListener('close',()=>{if(location.protocol!=='file:'&&location.hash.startsWith('#match-'))history.replaceState(null,'',location.pathname+location.search)})
      modal.addEventListener('click',e=>e.stopPropagation())
    }
    const [duration,winner,...sides]=games[id]
    modal.innerHTML='<div class="ob-top"><div><h2 id="ob-title">'+E(game.map)+' · '+sides[0].length+'v'+sides[0].length+'</h2><span>'+E(game.date)+'　'+E(game.label)+'　游戏时长 '+mm(duration)+'</span></div><button class="ob-close" aria-label="关闭复盘">×</button></div>'+
      '<div class="ob-tabs">'+tabs.map(([title],i)=>'<button data-part="'+i+'">'+title+'</button>').join('')+'</div><div id="ob-report"></div>'+
      '<div class="ob-foot"><span>'+(official.includes(String(id))?'微软公开录像 · 游戏指令':'AoE2 Insights')+' · 仅列已核验指令</span><a href="https://www.aoe2insights.com/match/'+id+'/" target="_blank" rel="noopener noreferrer">核对 #'+id+' ↗</a></div>'
    if (official.includes(String(id))) {
      const link=document.createElement('a')
      link.href='archive.html?match='+encodeURIComponent(id)+(['512216798','487751525','496274204'].includes(String(id))?'#archive-saves':'#detail')
      link.textContent=['512216798','487751525','496274204'].includes(String(id))?'存档战损 ↗':'库存曲线 ↗'
      modal.querySelector('.ob-foot').prepend(link)
    }
    modal.querySelector('.ob-close').onclick=()=>modal.close()
    const track=p=>'<div class="ob-track" aria-hidden="true">'+['feudal','castle','imperial'].map((key,j)=>p[key]==null?'':'<i class="ob-t'+j+'" style="left:'+100*p[key]/duration+'%"></i>').join('')+'</div>'
    function draw(i){
      modal.querySelectorAll('[data-part]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.part===i)))
      const [,heads,cells,note]=tabs[i]
      const sidesHTML=sides.map((side,t)=>{
        const cols='style="--cols:'+heads.length+'"'
        return '<div class="ob-side"><h3>第'+(t?'二':'一')+'队　<span>'+(winner===t?'胜':'负')+'</span></h3>'+
        '<div class="ob-grid ob-labels" '+cols+'><span>选手 / 文明</span>'+heads.map(h=>'<span>'+h+'</span>').join('')+'</div>'+
        side.map(unpack).map(p=>'<div class="ob-grid" '+cols+'><div><b>'+E(display(p.name))+'</b><small>'+E(p.civ)+'</small></div>'+
          cells(p).map((v,j)=>'<div><small>'+heads[j]+'</small>'+E(v)+'</div>').join('')+(!i?track(p):'')+'</div>').join('')+'</div>'
      }).join('')
      modal.querySelector('#ob-report').innerHTML=(!i?'<div class="ob-key"><span>● 封建</span><span>● 城堡</span><span>● 帝王</span><span>0:00 — '+mm(duration)+'</span></div>':'')+sidesHTML+'<p>'+note+'</p>'
    }
    modal.querySelectorAll('[data-part]').forEach(b=>b.onclick=()=>draw(+b.dataset.part))
    draw(0)
    if(!modal.open)modal.showModal()
    modal.scrollTop=0
    if(location.protocol!=='file:')history.replaceState(null,'',location.pathname+location.search+'#match-'+id)
  }
  document.addEventListener('click',e=>{
    const a=e.target.closest('[data-ob]')
    if(a){e.stopPropagation();open(a.dataset.ob)}
  },true)
  window.addEventListener('hashchange',()=>{const m=location.hash.match(/^#match-(\d+)$/);if(m)open(m[1])})
  return {mount,has,btn,entries,open}
})()
