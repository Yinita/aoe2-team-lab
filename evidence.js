(() => {
  'use strict'
  const $=id=>document.getElementById(id)
  const {evaluation:e,ranked,samples,targets,shared}=window.EVIDENCE
  const {cv,sensitivity,stability}=e, base=sensitivity[0]
  const num=n=>Number.isFinite(n)?Math.round(n).toLocaleString('en-US'):'—'
  const signed=(n,k=0)=>(n>=0?'+':'−')+Math.abs(n).toFixed(k)
  const clock=s=>s==null?'—':Math.floor(s/60)+':'+String(s%60).padStart(2,'0')
  const table=(heads,rows)=>'<div class="frame"><table><thead><tr>'+heads.map(h=>'<th scope="col">'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
  const bounds=s=>signed(s.lo)+' 至 '+signed(s.hi)
  $('period').textContent='截至 '+e.asof+' · 回看 730 天 · 半衰期 180 天 · 正赛与资格赛'
  $('gap').innerHTML=signed(base.delta,1)+'<small>模型分</small>'
  $('verdict').textContent=base.lo<=0&&base.hi>=0?'现有证据不足以分出高下':'模型倾向 '+(base.delta>0?'Yo':'旋律')
  $('ci').textContent='95% 近似后验区间　'+bounds(base)
  $('teammates').innerHTML='<strong>很难把选手与固定搭档的表现分开</strong>'+Object.entries(base.players).map(([key,p])=>
    '<div class="mate"><b>'+(key==='Yo'?'Mr.Yo':'旋律')+'</b><div class="bar"><i style="width:'+100*p.together/p.games+'%"></i></div><span>'+p.together+' / '+p.games+' 局与 '+p.top_mate+' 同队</span></div>'
  ).join('')+'<p class="muted">默认赛事中两人直接交手 '+base.opposed+' 局。模型估计 Yo 个人分较高的概率约 '+(base.p_positive*100).toFixed(1)+'%，不能当作交手胜率。</p>'
  const match=id=>'<a href="duel.html#match-'+id+'">#'+id+' ↗</a>'
  $('duel').innerHTML=ranked.opposed.map(g=>'<p>'+match(g.id)+'　'+g.map+' 4v4　·　八人最低 '+g.floor+' 分　·　游戏时长 '+clock(g.duration)+'　·　<b>'+g.players.find(p=>p.won).name+' 队胜</b></p>'+
    table(['选手','封建','城堡','帝王','前 20 分钟军事排队','村民排队','eAPM'],g.players.map((p,i)=>['<span class="'+(i?'x':'y')+'">'+p.name+'</span>',clock(p.feudal),clock(p.castle),clock(p.imperial),num(p.army20),num(p.vill20),num(p.eapm)]))).join('')+
    '<p class="muted">游牧这局，Yo 前期多次排队造船，旋律更早上城。排队可取消，分工也不同，无法据此推算存活兵力与实际击杀。另有两人一起赢下的竞技场 '+match('504218574')+'、'+match('504224673')+'。</p>'+
    '<p class="muted">八人均达 1800 的 '+ranked.total+' 场中，已核对 '+ranked.matches.length+' 场普通录像。<a href="duel.html">逐场查看 ↗</a>　<a href="https://www.aoe2insights.com/match/530947199/#savegames">#530947199</a> 是 Yo 对 Benanji 的单挑，未计入团战。</p>'
  const pct=v=>v==null?'—':(100*v).toFixed(1)+'%'
  const strict=ranked.check
  $('strict').innerHTML=table(['评分高者','队友对','按对等权','每局等权','按日抽样 95% 区间'],[['更早升城',strict.castle],['eAPM 更高',strict.eapm]].map(([label,m])=>[label,m.wins+' / '+m.n,pct(m.rate),pct(m.equal_game_rate),pct(m.lo)+' – '+pct(m.hi)]))+
    '<p>仅在八人 1800+ 的 '+ranked.size+' 场团排池内逐月回测，取开赛月之前的个人参数。可比较的录像共 '+strict.eligible_games+' 局，覆盖 '+strict.eapm.days+' 个比赛日。每人需有 5 场历史，缺失与平手不计。区间按比赛日重抽 3,000 次，针对按对等权的比例。</p><p>同局同队可产生多对比较。录像能否取得也有选择偏差。这组数据只能描述操作与升代的关联，不能判定谁更能帮助团队获胜。</p>'
  const maps={Fortress:'要塞','Land Nomad':'陆地游牧','African Clearing':'非洲林中空地',Arena:'竞技场',Arabia:'阿拉伯半岛'}
  $('shared').innerHTML=[...shared].reverse().map(s=>'<a href="https://www.aoe2insights.com/match/'+s.match+'/">'+maps[s.map]+' · '+(s.yo_win?'Yo':'旋律')+' 队胜 ↗</a>').join('')
  $('coverage').textContent='公开职业库中涉及两人的 '+targets+' 场可定位比赛，有完整引擎记录的为 0 场。下列 '+samples.length+' 场是 Yo 的单挑，用来核验数据提取方法，不参与两人评分。'
  $('sample').innerHTML=samples.map((s,i)=>'<option value="'+i+'">'+s.title+' · Yo 对 '+s.players[1].name+' · '+clock(s.duration)+'</option>').join('')
  const colors=['#00695d','#b54b22']
  let sample,field=1
  const slider=$('cursor')
  function draw() {
    const ix=+slider.value, rows=sample.players, frames=rows[0].frames
    const width=Math.max(230,Math.round($('plot').clientWidth)),height=width<580?188:234
    const left=width<420?44:58,top=14,right=width-10,bottom=height-27
    const peak=Math.max(1,...rows.flatMap(p=>p.frames.map(v=>v[field]||0)))
    const step=10**Math.max(0,Math.floor(Math.log10(peak/4)))
    const limit=Math.ceil(peak/4/step)*step*4
    const x=t=>left+(right-left)*t/sample.duration,y=n=>bottom-(bottom-top)*n/limit
    let chart=''
    for(let i=0;i<=4;i++){
      const at=y(i*limit/4)
      chart+='<path d="M'+left+' '+at+'H'+right+'" stroke="#dfe6de"/><text x="'+(left-7)+'" y="'+(at+4)+'" text-anchor="end">'+num(i*limit/4)+'</text>'
    }
    const parts=width<420?3:6
    for(let i=0;i<=parts;i++){
      const t=Math.round(i*sample.duration/parts)
      chart+='<text text-anchor="'+(i===parts?'end':i===0?'start':'middle')+'" x="'+x(t)+'" y="'+(height-7)+'">'+clock(t)+'</text>'
    }
    chart+='<path d="M'+x(frames[ix][0])+' '+top+'V'+bottom+'" stroke="#55675d" stroke-dasharray="3 3"/>'
    let readout='<time>'+clock(frames[ix][0])+'</time>'
    rows.forEach((p,i)=>{
      let path='',dots='',pen='M'
      for(const [j,r] of p.frames.entries()){
        const val=r[field]
        if(val===null){pen='M';continue}
        path+=pen+x(r[0]).toFixed(2)+' '+y(val).toFixed(2)
        pen='L'
        dots+='<circle cx="'+x(r[0])+'" cy="'+y(val)+'" r="'+(j===ix?4.5:1.8)+'"/>'
      }
      chart+='<g fill="'+colors[i]+'"><path d="'+path+'" fill="none" stroke="'+colors[i]+'" stroke-width="2.3" stroke-linejoin="round"/>'+dots+'</g>'
      readout+='<span style="color:'+colors[i]+'">'+p.name+' <b>'+num(p.frames[ix][field])+'</b></span>'
    })
    $('readout').innerHTML=readout
    slider.setAttribute('aria-valuetext',$('readout').innerText)
    $('plot').innerHTML='<svg role="img" aria-label="'+(field===1?'存活军队成本':'四资源累计采集')+'随游戏时间的变化" viewBox="0 0 '+width+' '+height+'" fill="#576961" font-size="11">'+chart+'</svg>'
    $('plot').onpointermove=jump
    $('plot').onclick=jump
    function jump(ev){
      const t=(ev.clientX-$('plot').getBoundingClientRect().left-left)/(right-left)*sample.duration
      const j=frames.reduce((a,v,k)=>Math.abs(v[0]-t)<Math.abs(frames[a][0]-t)?k:a,0)
      if(j!==+slider.value){slider.value=j;draw()}
    }
  }
  function change(){
    sample=samples[+$('sample').value]
    slider.max=sample.players[0].frames.length-1
    slider.value=Math.min(19,+slider.max)
    $('boxscore').innerHTML=table(['选手','击杀 / 损失','军事目标','经济目标','采集总量','终局军力'],
      sample.players.map((p,i)=>['<span class="'+(i?'x':'y')+'">'+p.name+(p.won?'　胜':'')+'</span>',...[['kills','losses'],['military_kills','military_losses'],['eco_kills','eco_losses']].map(([k,l])=>p.combat_complete?p[k]+' / '+p[l]:'—'),num(p.frames.at(-1)[2]),num(p.army_end)]))+
      table(['四资源','食物','木材','黄金','石料','军力有效帧'],sample.players.map(p=>[p.name,...p.totals.map(num),p.valid_frames+' / '+p.frames.length]))
    $('caption').textContent='移动指针或拖动滑块逐帧查看。曲线断点和横线表示未能核验。表中为全局结算，军力按存活军事单位的成本计算。'
    draw()
  }
  $('sample').onchange=change
  slider.oninput=draw
  for(const [i,key] of ['army','eco'].entries())$(key).onclick=()=>{
    field=i+1
    $('army').setAttribute('aria-pressed',String(field===1))
    $('eco').setAttribute('aria-pressed',String(field===2))
    draw()
  }
  change()
  window.addEventListener('resize',draw)
  $('folds').textContent=cv.n+' 场，合并为 '+cv.series+' 组系列赛。每组只用开赛日零点前已经整组结束的比赛训练。已知本图双方阵容，不使用本图赛果或任何赛后指标。'
  $('metrics').innerHTML=table(['模型','Brier','对数损失'],[['coin','固定 50%'],['lineup','仅完整阵容'],['player','仅个人'],['combined','个人＋阵容']].map(([key,label])=>[label,...['brier','logloss'].map(k=>cv.models[key][k].value.toFixed(6))]))
  $('settings').innerHTML=table(['条件','分差','95% 区间'],sensitivity.map(s=>[s.scope==='pro'?'半衰期 '+s.half+' 天':s.scope==='all'?'加表演赛':'仅正赛',signed(s.delta,1),bounds(s)]))
  const gain=k=>{const a=cv.gains[k].brier;return signed(a.value,5)+'（95% 区间 '+signed(a.lo,5)+' 至 '+signed(a.hi,5)+'）'}
  $('gain').textContent='相比固定 50%，个人＋阵容模型的 Brier 改善 '+gain('coin')+'。相比仅个人模型，改善 '+gain('player')+'。现有证据支持预测团队胜负，尚不能确认阵容项有额外收益，也不能据此认定个人贡献。'
  const stab=stability.leave_one_series_out
  $('method').innerHTML='<p>逐一删去一整组比赛重算，'+stab.valid+' 次的分差范围为 '+signed(stab.min,1)+' 至 '+signed(stab.max,1)+'。这只说明方向对单组删除较稳定。</p>'+table(['阵容项先验标准差','分差','95% 区间'],stability.lineup.map(s=>[s.sd,signed(s.delta,1),bounds(s)]))+e.method.notes.map(n=>'<p>'+n+'</p>').join('')
})()
