'use strict'
const D=window.PRO, R=Ratings, $=s=>document.querySelector(s)
const esc=x=>String(x).replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[c]))
const name=u=>esc(R.shown(u)), join=t=>t.map(name).join(' · ')
const focus=['Hera','Liereyy','Yo','TheViper','XuanLv']
const colors=['#087468','#b54b22','#365fa7','#916528','#8853a4']
const aliases=['','少年','火车','蛇哥','XuanLv']
const DAY=86400, min=R.cutoff(D.start), max=R.cutoff(D.asof)
const defaults={clock:'23:59',scope:'pro',days:730,half:180,size:0,date:D.asof}
const params=new URLSearchParams(location.search)
const day=ts=>R.printable(ts-1)
const known=new Set(D.games.flatMap(g=>[...g[5],...g[6]]))
let left=known.has(params.get('left'))?params.get('left'):'Yo'
let right=known.has(params.get('right'))?params.get('right'):'XuanLv'
if(left===right)right=left==='XuanLv'?'Yo':'XuanLv'
let opts,model,expanded=false,by='rank',timer,points=[]
const visible=new Set(focus)
const ids=Object.keys(defaults)
function set(obj){
  for (const k of ids){
    const el=$('#'+k)
    el.value=obj[k]??defaults[k]
    if(!el.value||!el.checkValidity())el.value=defaults[k]
  }
}
function get(){
 const {date,scope,size,days,half,clock}=Object.fromEntries(ids.map(k=>[k,$('#'+k).value]))
 return {date,scope,clock,size:+size,days:+days,half:+half||Infinity}
}
function rate(p){return (100*p.won/p.n).toFixed(1)+'%'}
function rank(p){return p?.rank?'#'+p.rank:'—'}
function show(u){
 const p=model.people.get(u)
 $('#who').textContent=R.shown(u)+'　'+rank(p)
 if(!p){$('#bio').innerHTML='<p>这段时间没有收录该选手的比赛。可以扩大窗口或切换赛事范围。</p>'}
 else{
 const mate=p.partner, list=p.games.slice().reverse()
 const events=[...new Set(list.map(g=>g[2]))]
 const count=p.n, together=p.locked.filter(v=>v!==u)
 $('#bio').innerHTML='<p>'+p.won+' 胜 '+(count-p.won)+' 负 · '+p.series.size+' 组比赛 · '+p.lineups.size+' 套阵容 · 加权 '+p.w.toFixed(1)+' 局</p>'+
 '<p>最常搭档为 '+name(mate[0])+'，同队 '+mate[1]+' / '+count+' 局。'+(together.length?'与 '+join(together)+' 每局都同队，个人贡献无法分开。':'')+(p.rank?'预计名次的 80% 区间为第 '+p.lo+'–'+p.hi+' 名。':'样本未达到入榜条件。')+'</p>'+
 Inside.entries(u,list)+
 '<select aria-label="按赛事查看明细" id="which"><option value="">全部赛事 · '+count+' 局</option><option value="observed">有局内数据 · '+list.filter(g=>Inside.has(g[0])).length+' 局</option>'+events.map(k=>'<option value="'+k+'">'+esc(D.events[k][0])+' · '+list.filter(g=>g[2]===k).length+' 局</option>').join('')+'</select><div id="log"></div><button id="load">继续查看 ↓</button>'
 let n=10
 function entries(){
   const filtered=list.filter(g=>!$('#which').value||g[2]===$('#which').value||($('#which').value==='observed'&&Inside.has(g[0])))
   $('#log').innerHTML=filtered.slice(0,n).map(g=>{
    const win=g[5].includes(u), recap=g[0]==null
    const view=recap?'<a target="_blank" rel="noopener" href="'+esc(D.refs[g[7]])+'">战报 ↗</a>':'<a target="_blank" rel="noopener" href="https://www.aoe2insights.com/match/'+g[0]+'/">#'+g[0]+' ↗</a>'
    return '<div class="entry"><div class="row"><span>'+(recap?g[8]+' 赛事日':R.printable(g[1])+' '+new Date((g[1]+8*3600)*1000).toISOString().slice(11,16))+' · '+esc(D.events[g[2]][0])+'</span><span>'+Inside.btn(g[0])+view+'</span></div><b class="'+(win?'win':'loss')+'">'+(win?'胜':'负')+'　'+esc(g[4])+'</b>　<span>'+g[5].length+'v'+g[5].length+'</span><div>'+join(g[win?5:6])+' <span>vs</span> '+join(g[win?6:5])+'</div></div>'
   }).join('')
   $('#load').hidden=filtered.length<=n
 }
 $('#which').onchange=()=>{n=10;entries()}
 $('#load').onclick=()=>{n+=15;entries()}
 entries()
 }
 $('#detail').showModal();$('#detail').scrollTop=0
}
function table(){
 const q=$('#query').value.trim().toLowerCase()
 let ps=(q?model.sorted:model.ranked).filter(p=>(p.u+' '+R.shown(p.u)+' '+(aliases[focus.indexOf(p.u)]||'')).toLowerCase().includes(q))
 $('#rows').innerHTML=ps.slice(0,expanded?ps.length:15).map(p=>{
   const i=focus.indexOf(p.u)
   return '<tr class="'+(i===-1?'':'star')+'"><td>'+rank(p)+'</td><td><button data-u="'+esc(p.u)+'" style="color:'+(colors[i]||'inherit')+'">'+name(p.u)+' ↗</button></td><td>'+(p.rank?p.score.toFixed(1):'—')+'</td><td>'+(p.rank?p.lo+' – '+p.hi:'未达标')+'</td><td>'+p.won+' / '+p.n+'</td><td>'+rate(p)+'</td><td>'+p.w.toFixed(1)+'</td><td>'+R.printable(p.games.at(-1)[1])+'</td></tr>'
 }).join('')||'<tr><td colspan="8" class="empty">'+(q?'没有符合条件的选手':'当前窗口没有达到门槛的选手')+'</td></tr>'
 $('#more').hidden=ps.length<=15
 $('#more').textContent=expanded?'收起榜单 ↑':'展开全部 '+ps.length+' 人 ↓'
}
function saveView(){
 if(location.protocol==='file:')return
 const fields={...opts,half:Number.isFinite(opts.half)?opts.half:0}
 if(left!=='Yo'||right!=='XuanLv')Object.assign(fields,{left,right})
 history.replaceState(null,'','?'+new URLSearchParams(fields)+location.hash)
}
function compare(){
 const people=model.people, a=people.get(left), b=people.get(right)
 const names=[...new Set([...people.keys(),left,right])].sort((u,v)=>u.localeCompare(v,'en'))
 for(const [id,selected,other] of [['pairA',left,right],['pairB',right,left]]){
   const box=$('#'+id)
   box.innerHTML=names.map(u=>{
     const player=people.get(u), state=player?(player.eligible?player.n+' 局':'未达标'):'无记录'
     return '<option value="'+esc(u)+'" '+(u===other?'disabled':'')+'>'+name(u)+' · '+state+'</option>'
   }).join('')
   box.value=selected
 }
 const stats=$('#pairStats'),summary=$('#pairSummary'),c=model.contrast(left,right)
 if(!c){
   stats.textContent='本期样本不足'
   summary.textContent=[left,right].flatMap(u=>{
     const p=people.get(u)
     return p?.eligible?[]:[R.shown(u)+(p?' 有 '+p.n+' 局、'+p.series.size+' 组，尚未入榜':' 暂无记录')]
   }).join('，')+'。两人均入榜后才显示分差，可扩大时间窗口或调整赛事范围。'
   return
 }
 const signed=x=>Math.abs(x)<.05?'0.0':(x>0?'+':'−')+Math.abs(x).toFixed(1)
 const probability=c.pPositive>.9995?'&gt;99.9%':c.pPositive<.0005?'&lt;0.1%':(100*c.pPositive).toFixed(1)+'%'
 stats.innerHTML='<div>分差 · A − B<b>'+signed(c.delta)+'</b></div>'+
   '<div>95% 可信区间<b>'+signed(c.lo)+' 至 '+signed(c.hi)+'</b></div>'+
   '<div>A 分数更高的概率<b>'+probability+'</b></div>'
 const away=p=>p.n-p.partner[1]
 const evidence=c.locked?'两人每局都同队，无法分开估计个人贡献。':
   c.lo<=0&&c.hi>=0?'区间包含零，尚难区分个人高下。':'当前模型倾向 '+R.shown(c.delta>0?left:right)+' 领先。'
 summary.textContent=evidence+'本期对阵 '+c.opposed+' 局、同队 '+c.together+' 局。A、B 离开各自最常搭档的场次分别为 '+away(a)+' / '+a.n+' 和 '+away(b)+' / '+b.n+'。概率不代表交手胜率。'
}
$('#pairA').onchange=e=>{left=e.target.value;compare();saveView()}
$('#pairB').onchange=e=>{right=e.target.value;compare();saveView()}
$('#pairSwap').onclick=()=>{[left,right]=[right,left];compare();saveView()}
function render(){
 if(!$('#date').checkValidity()||!$('#date').value||!$('#clock').value)return
 opts=get()
 const end=R.cutoff(opts.date)
 $('#seek').value=(end-min)/DAY
 $('#prev').disabled=end<=min;$('#next').disabled=end>=max
 $('#window').textContent=R.printable(Math.max(R.instant(opts)-opts.days*DAY,min-DAY))+' 至 '+opts.date
 model=R.fit(D,opts)
 const {games,ranked,series}=model
 Inside.mount(games.map(g=>({id:g[0],map:g[4],date:R.printable(g[1]),label:D.events[g[2]][0]+' · '+[g[5],g[6]].map(t=>t.map(R.shown).join(' / ')).join(' vs ')})),'pro')
 $('#summary').textContent=games.length+' 局 · '+series.size+' 组比赛 · '+ranked.length+' 人入榜'
 $('#total').textContent=' / '+ranked.length+' 人'
 $('#stars').innerHTML=focus.map((u,i)=>{
   const p=model.people.get(u)
   return '<button data-u="'+u+'" style="--c:'+colors[i]+'"><b>'+name(u)+' <span class="alias">'+aliases[i]+'</span></b><div class="num">'+rank(p)+'<span>'+(p?.rank?p.score.toFixed(1)+' 分':'')+'</span></div><small>'+(p?(p.rank?'':'未达标 · ')+p.won+' 胜 '+(p.n-p.won)+' 负':'此期无记录')+'</small></button>'
 }).join('')
 $('#reason').textContent='入榜需 10 局、3 组比赛、加权至少 3 局且有正赛记录。名次区间较宽时，个人强弱仍有很大不确定性。'+(end-opts.days*DAY<min-DAY?'本期窗口早于收录起点，历史不完整。':'')
 const entries=Object.entries(D.events).map(([k,[label,link,kind]])=>{
   const rows=games.filter(g=>g[2]===k)
   return !rows.length?'':'<div class="row"><a href="'+esc(link)+'" target="_blank" rel="noopener">'+esc(label)+' ↗</a><span>'+({main:'正赛',qual:'资格赛',show:'表演赛'})[kind]+' · '+rows.length+' 局</span></div>'
 })
 $('#events').innerHTML=entries.join('')||'<p>该期间没有已收录的比赛。</p>'
 const some=games.filter(g=>g[0]==null).length
 $('#scopeInfo summary').textContent='本期赛事与收录情况 · '+(games.length-some)+' 局有对局号，'+some+' 局来自逐图战报'
 $('#coverage').textContent='两年快照共收录 '+(D.games.length-Object.keys(D.superseded||{}).length)+' 局（含表演赛）。中断后恢复的黑森林比赛只保留续局 386647206 的胜负。The League 一级联赛循环赛、季后赛与总决赛共 167 图，可确认实际阵容 '+D.games.filter(g=>g[2]==='d1').length+' 图。没有确认阵容的比赛不分配给个人，第五名加赛另行排除。'
 $('#query').value='';expanded=false;table()
 compare();saveView()
 timeline()
}
function timeline(){
 const end=R.cutoff(opts.date)
 const count=Math.min(26,Math.floor((end-min)/DAY)+1)
 points=Array.from({length:count},(_,i)=>{
   const when=count===1?end:min+DAY*Math.round((end-min)*i/(DAY*(count-1)))
   const current=when===end?model:R.fit(D,{...opts,date:day(when)},false)
   return {date:day(when),p:focus.map(u=>current.people.get(u))}
 })
 graph()
}
function graph(){
 $('#legend').innerHTML=focus.map((u,i)=>'<button aria-pressed="'+visible.has(u)+'" style="--c:'+colors[i]+'" data-line="'+u+'"><i></i>'+name(u)+'</button>').join('')
 if(!points.length)return
 const w=$('#curve').clientWidth,h=$('#curve').clientHeight
 const xs=i=>39+(w-58)*i/Math.max(1,points.length-1)
 const val=(d,j)=>d.p[j]?.rank&&visible.has(focus[j])?d.p[j][by]:null
 const values=points.flatMap(d=>focus.map((_,j)=>val(d,j))).filter(v=>v!=null)
 if(!values.length){$('#curve').innerHTML='<div class="empty">没有可展示的历史点。切换范围、显示曲线或向后移动日期。</div>';return}
 const flip=by==='rank',low=flip?1:Math.floor(Math.min(...values)/25)*25-5,high=flip?1+4*Math.max(1,Math.ceil((Math.max(...values)-1)/4)):Math.ceil(Math.max(...values)/25)*25+5
 const ys=v=>14+(h-45)*(flip?(v-low):(high-v))/(high-low)
 let svg='<svg role="img" aria-label="重点选手的历史'+(flip?'名次':'实力分')+'，时间从左至右" viewBox="0 0 '+w+' '+h+'">'
 for(let i=0;i<5;i++){
   const v=low+i*(high-low)/4,y=ys(v)
   svg+='<path d="M38 '+y+'H'+(w-12)+'" stroke="#e2e8e3"/><text x="30" y="'+(y+4)+'" font-size="11" text-anchor="end" fill="#62736f">'+Math.round(v)+'</text>'
 }
 const nt=Math.min(points.length,Math.max(2,Math.min(8,Math.floor(w/90))))
 for(let j=0;j<nt;j++){
   const i=Math.round((points.length-1)*j/Math.max(1,nt-1))
   svg+='<text x="'+xs(i)+'" y="'+(h-6)+'" font-size="11" fill="#62736f" text-anchor="'+(j===nt-1?'end':'middle')+'">'+points[i].date.slice(0,7)+'</text>'
 }
 focus.forEach((u,j)=>{
   let path='',markers='',bridge=false
   points.forEach((d,i)=>{
     const v=val(d,j)
     if(v==null){bridge=false;return}
     const x=xs(i),y=ys(v)
     path+=(bridge?'L':'M')+x+' '+y
     markers+='<circle cx="'+x+'" cy="'+y+'" r="'+(i===points.length-1?4.3:2.5)+'" stroke="#fff" stroke-width=".9" fill="'+colors[j]+'"/>'
     bridge=true
   })
   svg+='<path d="'+path+'" fill="none" stroke="'+colors[j]+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.2"/>'+markers
 })
 $('#curve').innerHTML=svg+'<path id="hoverline" stroke="#7d9589" stroke-dasharray="3 3"/></svg><div class="tip" hidden></div>'
 const node=$('#curve svg'),tip=$('.tip')
 function near(e){return Math.max(0,Math.min(points.length-1,Math.round((e.clientX-node.getBoundingClientRect().left-39)/(w-58)*(points.length-1))))}
 node.onpointermove=e=>{
   const i=near(e),d=points[i],x=xs(i)
   tip.innerHTML='<b>'+d.date+'</b>'+focus.map((u,j)=>visible.has(u)?'<div style="color:'+colors[j]+'">'+name(u)+' <b>'+(val(d,j)==null?'—':flip?'#'+val(d,j):val(d,j).toFixed(1))+'</b></div>':'').join('')
   tip.hidden=false;tip.style.left=Math.max(0,x+tip.offsetWidth+14<w?x+10:x-tip.offsetWidth-10)+'px'
   $('#hoverline').setAttribute('d','M'+x+' 8V'+(h-26))
 }
 node.onpointerleave=()=>{tip.hidden=true;$('#hoverline').setAttribute('d','')}
 node.onclick=e=>{$('#date').value=points[near(e)].date;render()}
}
$('#date').min=D.start;$('#date').max=D.asof
$('#seek').max=(max-min)/DAY
for(const id of ['half','days'])for(const option of $('#'+id).options)if(+option.value){option.value=option.text;option.text+=' 天'}
set(Object.fromEntries(params))
for(const k of ids)$('#'+k).onchange=render
$('#reset').onclick=()=>{left='Yo';right='XuanLv';set(defaults);render()}
$('#now').onclick=()=>{$('#date').value=D.asof;$('#clock').value='23:59';render()}
function advance(d){$('#date').value=day(Math.max(min,Math.min(max,R.cutoff(opts.date)+d*DAY)));render()}
$('#prev').onclick=()=>advance(-1);$('#next').onclick=()=>advance(1)
$('#seek').oninput=()=>{
 const at=day(min+DAY*Number($('#seek').value))
 $('#date').value=at;$('#window').textContent='回看 '+at
 clearTimeout(timer);timer=setTimeout(render,160)
}
$('#seek').onchange=()=>{clearTimeout(timer);render()}
$('#query').oninput=()=>{expanded=false;table()}
$('#more').onclick=()=>{expanded=!expanded;table()}
document.addEventListener('click',e=>{
 const user=e.target.closest('[data-u]'),btn=e.target.closest('[data-line]')
 if(user)show(user.dataset.u)
 if(btn){const u=btn.dataset.line;if(visible.has(u))visible.delete(u);else visible.add(u);graph()}
})
$('#showAll').onclick=()=>{focus.forEach(u=>visible.add(u));graph()}
for(const view of ['rank','score'])$('#'+view+'By').onclick=()=>{
 by=view;$('#scoreBy').setAttribute('aria-pressed',by==='score');$('#rankBy').setAttribute('aria-pressed',by==='rank');graph()
}
$('#close').onclick=()=>$('#detail').close()
$('#csv').onclick=()=>{
 const head=['截至日期','窗口天数','半衰期','范围','赛制','名次','选手','实力分','80%下界','80%上界','胜场','总局','加权局数']
 const rows=model.ranked.map(p=>[opts.date+' '+opts.clock,opts.days,Number.isFinite(opts.half)?opts.half:'不衰减',$('#scope').selectedOptions[0].text,$('#size').selectedOptions[0].text,p.rank,R.shown(p.u),p.score.toFixed(2),p.lo,p.hi,p.won,p.n,p.w.toFixed(2)])
 const csv=[head,...rows].map(r=>r.map(x=>'"'+String(x).replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"').join(',')).join('\r\n')
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));a.download='aoe2-'+opts.date+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
$('a[href="#method"]').onclick=()=>{$('#method').open=true}
let resizing
window.onresize=()=>{clearTimeout(resizing);resizing=setTimeout(graph,60)}
render()
