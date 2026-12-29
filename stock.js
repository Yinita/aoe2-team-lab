// Instantaneous stock observations from official DE recordings. No imputation.
(() => {
 'use strict'
 const {pilot,data,pair,sample,points,games}=window.STOCK
 const $=name=>document.getElementById('stock-'+name)
 const match=$('game'), a=$('left'), b=$('right'), step=$('step'), plot=$('plot')
 const n=x=>x.toLocaleString('en-US'), pct=x=>x==null?'—':(100*x).toFixed(1)+'%'
 const mm=t=>Math.floor(t/60000)+':'+String(Math.floor(t/1000)%60).padStart(2,'0')
 const ms=t=>mm(t)+'.'+String(t%1000).padStart(3,'0')
 const featured=p=>['Mr.Yo','旋律'].includes(p.name)
 const colors=['#00695d','#b54b22']
 let game,players,coords
 const selected=new URLSearchParams(location.search).get('match')
 const title=g=>g.map+' · '+g.teams.flat().filter(featured).map(p=>p.name).join(' / ')+' · #'+g.mid
 for(const id of [pilot,...Object.keys(data).filter(x=>x!==pilot).sort((l,r)=>+r-+l)])match.add(new Option(title(data[id]),id))
 match.value=Object.hasOwn(data,selected)?selected:pilot
 function draw(){
   const ix=Number(step.value),clock=game.clock,sel=[players[a.value],players[b.value]]
   const w=Math.max(210,plot.clientWidth),h=w>560?230:188
   const l=w<440?43:55,r=w-10,top=12,base=h-26
   const x=t=>l+(r-l)*t/game.end
   const peak=Math.max(...sel.flatMap(p=>p.bank),1)
   const tick=10**Math.max(0,Math.floor(Math.log10(peak/4)))
   const ceiling=Math.ceil(peak/4/tick)*tick*4
   const y=v=>base-(base-top)*v/ceiling
   let svg=''
   for(let j=0;j<=4;j++){
     const v=ceiling*j/4
     svg+='<path d="M'+l+' '+y(v)+'H'+r+'" stroke="#dfe6de"/><text text-anchor="end" x="'+(l-6)+'" y="'+(y(v)+4)+'">'+n(v)+'</text>'
   }
   const tickms=(w<500?15:10)*60000
   for(let t=0;t<game.end-60000;t+=tickms){
     svg+='<text x="'+x(t)+'" y="'+(h-6)+'" text-anchor="'+(t===0?'start':'middle')+'">'+mm(t)+'</text>'
   }
   svg+='<path stroke="#586b65" stroke-dasharray="4 4" d="M'+x(clock[ix])+' '+top+'V'+base+'"/>'
   const timestamp=document.createElement('time')
   timestamp.textContent=ms(clock[ix])
   $('values').replaceChildren(timestamp)
   sel.forEach((p,i)=>{
     const pairs=clock.map((t,k)=>x(t).toFixed(2)+','+y(p.bank[k]).toFixed(2))
     svg+='<polyline points="'+pairs.join(' ')+'" fill="none" stroke="'+colors[i]+'" stroke-width="1.8" stroke-linejoin="round"/><circle cx="'+x(clock[ix])+'" cy="'+y(p.bank[ix])+'" r="4.8" stroke="white" fill="'+colors[i]+'"/>'
     const label=document.createElement('span'),value=document.createElement('b')
     label.style.color=colors[i]
     label.append(p.label+' ');value.textContent=n(p.bank[ix]);label.append(value)
     $('values').append(label)
   })
   plot.innerHTML='<svg width="100%" viewBox="0 0 '+w+' '+h+'" aria-label="两名选手在各同步时刻的四资源库存合计" role="img" fill="#586b65" font-size="11">'+svg+'</svg>'
   step.setAttribute('aria-valuetext',$('values').innerText)
   coords={l,r}
 }
 function choose(){
   game=data[match.value]
   players=game.teams.flatMap((team,i)=>team.map(p=>({...p,label:(i?'二队':'一队')+' · '+p.name})))
   for(const s of [a,b]){
     s.replaceChildren()
     players.forEach((p,i)=>s.add(new Option(p.label,String(i))))
   }
   const focus=players.map((p,i)=>featured(p)?i:-1).filter(i=>i>=0).sort((x,y)=>Number(players[y].name==='Mr.Yo')-Number(players[x].name==='Mr.Yo'))
   a.value=String(focus[0])
   b.value=String(focus[1]??((focus[0]+4)%8))
   step.max=game.clock.length-1
   step.value=Math.max(0,game.clock.reduce((last,t,i)=>t<=1200000?i:last,0))
   $('clock').textContent='版本 '+game.build+' · '+game.clock.length+' 个同步点 · 最后读数 '+ms(game.clock.at(-1))+' · 结束 '+ms(game.end)
   $('link').href='duel.html#match-'+game.mid
   draw()
 }
 function track(e){
    const {l,r}=coords,t=(e.clientX-plot.getBoundingClientRect().left-l)/(r-l)*game.end
    const j=game.clock.reduce((ix,v,k)=>Math.abs(v-t)<Math.abs(game.clock[ix]-t)?k:ix,0)
    if(j!==+step.value){step.value=j;draw()}
 }
 plot.onpointermove=track
 plot.onclick=track
 step.oninput=draw
 match.onchange=()=>{
   choose()
   if(location.protocol!=='file:')history.replaceState(null,'','?match='+game.mid+'#stock')
 }
 for(const s of [a,b])s.onchange=()=>{
   if(a.value===b.value)(s===a?b:a).value=String((+s.value+4)%8)
   draw()
 }
 $('csv').onclick=()=>{
   const lines=[['match_id','game_time_ms',...players.map(p=>p.label+' 库存读数')],...game.clock.map((t,i)=>[game.mid,t,...players.map(p=>p.bank[i])])]
   const url=URL.createObjectURL(new Blob(['\uFEFF'+lines.map(x=>x.join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}))
   const link=document.createElement('a')
   link.href=url;link.download='stock-'+game.mid+'.csv';link.click()
   setTimeout(()=>URL.revokeObjectURL(url),1000)
 }
 const m=sample.bank20
 $('test').textContent='共 '+games+' 局、'+n(points*8)+' 个玩家读数。取 20:00 及此前 20 秒内的最后一次读数，可比较 '+m.games+' 局。在同队选手中，赛前个人分较高者的库存更高 '+m.wins+' / '+m.n+' 次（'+pct(m.rate)+'）。按比赛日重抽的 95% 区间为 '+pct(m.lo)+' 至 '+pct(m.hi)+'。这项指标不参与评分。'
 $('proof').textContent='用同一场 SAGE 逐秒引擎数据与普通录像核对（2026 年 5 月 #00008，版本 '+pair.build+'）。'+pair.n+' 个玩家读数中，时刻相差不超过 100 毫秒的共有 '+pair.close+' 个，其中 '+pair.stock_agree+' 个和四资源库存相差小于 1，和累计采集相差小于 1 的有 '+pair.total_agree+' 个。团排检验沿用上面的月初冻结方案，要求每人至少 5 场历史，排除平手和缺值，样本来自 '+m.days+' 个比赛日。'
 choose()
 window.addEventListener('resize',draw)
})()
