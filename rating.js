/* A weighted, penalized Bradley–Terry model. All inputs are public game outcomes. */
'use strict'
const Ratings = (()=>{
 const DAY=86400, SCALE=400/Math.LN10
 const cutoff = iso=>Date.parse(iso+'T00:00:00+08:00')/1000+DAY
 const instant=opts=>opts.clock?Date.parse(opts.date+'T'+opts.clock+':00+08:00')/1000+60:cutoff(opts.date)
 const printable = ts=>new Date((ts+8*3600)*1000).toISOString().slice(0,10)
 const shown = u=>({Yo:'Mr.Yo',XuanLv:'旋律',JorDan_AoE:'JorDan',Bad_Koala:'Bad Koala',The_Dragonstar:'The Dragonstar',Cloud_XXX:'Cloud','Cloud_(Taiwanese_player)':'Cloud'})[u]||u.replaceAll('_',' ')
 function select(db,opts){
   const end=instant(opts), start=end-opts.days*DAY
   return db.games.filter(g=>!db.superseded?.[g[0]] && g[1]<end && g[1]>=start && (!opts.size||g[5].length===opts.size) && (opts.scope==='d1'?g[2]==='d1':db.events[g[2]][2]==='main'||(opts.scope!=='main'&&(db.events[g[2]][2]!=='show'||opts.scope==='all'))))
 }
 // Standard normal CDF. Max absolute error < 8e-8 (A&S 26.2.17).
 function normal(z){
   if(!z)return .5
   const u=Math.abs(z), t=1/(1+.2316419*u)
   const tail=Math.exp(-u*u/2)/Math.sqrt(2*Math.PI)*t*(.319381530+t*(-.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))))
   return z<0?tail:1-tail
 }
 function fit(db,opts,interval=true){
   const end=instant(opts), games=select(db,opts)
   const cols=new Map(), people=new Map(), ties=new Map()
   function column(key){if (!cols.has(key)) cols.set(key,cols.size);return cols.get(key)}
   const series=new Map()
   const rows=games.map((g,j)=>{
     const ids=[], k=g[5].length
     const kind=db.events[g[2]][2]
     const w=Math.pow(2,-(end-g[1])/(opts.half*DAY)) * ({main:1,qual:.75,show:.45})[kind]
     series.set(g[3],(series.get(g[3])||0)+1)
     for(const s of [5,6]){
       for(const u of g[s]){
         const index=column('p:'+u)
         if(!people.has(u)) people.set(u,{u,index,n:0,won:0,main:0,w:0,series:new Set(),lineups:new Set(),mates:new Map(),games:[],signature:''})
         const p=people.get(u)
         p.n++;p.won+=Number(s===5);p.w+=w;p.main+=Number(kind==='main');p.games.push(g);p.signature+=j+'/'+s+';'
         p.series.add(g[3]);p.lineups.add(g[s].join('|'))
         for(const v of g[s])if(v!==u)p.mates.set(v,(p.mates.get(v)||0)+1)
         ids.push(index)
       }
       ids.push(column('t:'+JSON.stringify(g[s])))
     }
     return {ids,k:k+1,w}
   })
   const n=cols.size
   const prior=Float64Array.from(cols.keys(),key=>1/(key.startsWith('p:')?.65:.45)**2)
   const diag=prior.slice()
   for(const {ids,w} of rows) for(const i of ids) diag[i]+=w*.25
   const step=new Float64Array(n), upper=new Float64Array(n)
   for(let i=0;i<n;i++)upper[i]=prior[i]/diag[i]
   for(const {ids,w} of rows){
     let s=0
     for(const i of ids)s+=1/Math.sqrt(diag[i])
     for(const i of ids)upper[i]+=.25*w*s/Math.sqrt(diag[i])
   }
   const L=Math.max(1,...upper), mu=Math.min(1,...prior.map((x,i)=>x/diag[i]))
   const m=(Math.sqrt(L)-Math.sqrt(mu))/(Math.sqrt(L)+Math.sqrt(mu))
   const x=new Float64Array(n),y=x.slice(),grad=x.slice()
   for(let i=0;i<n;i++)step[i]=1/(L*diag[i])
   function margin(b,r){let z=0;for(let h=0;h<r.k;h++) z+=b[r.ids[h]]-b[r.ids[h+r.k]];return z}
   for(let pass=0;pass<220;pass++){
     for(let i=0;i<n;i++)grad[i]=prior[i]*y[i]
     for(const r of rows){
       const c=r.w/(1+Math.exp(margin(y,r)))
       for(let h=0;h<r.k;h++){grad[r.ids[h]]-=c;grad[r.ids[h+r.k]]+=c}
     }
     let norm=0
     for(let i=0;i<n;i++){
       const next=y[i]-step[i]*grad[i]
       norm=Math.max(norm,Math.abs(grad[i]))
       y[i]=next+m*(next-x[i]);x[i]=next
     }
     if(norm<(interval?1e-7:1e-5))break
   }
   const sorted=[...people.values()].sort((p,q)=>x[q.index]-x[p.index]||p.u.localeCompare(q.u,'en'))
   const ranked=[]
   let previous=-Infinity,pos=0
   for(const p of sorted){
     p.value=x[p.index]
     p.score=1500+SCALE*p.value
     p.partner=[...p.mates.entries()].sort((a,b)=>b[1]-a[1])[0]
     p.rank=null
     if(!ties.has(p.signature))ties.set(p.signature,[])
     p.locked=ties.get(p.signature);p.locked.push(p.u)
     p.eligible=p.n>=10 && p.series.size>=3 && p.w>=3 && p.main>=1
     if(!p.eligible)continue
     if(Math.abs(previous-p.value)>1e-6) pos=ranked.length+1
     p.rank=pos;previous=p.value;ranked.push(p)
   }
   // Gaussian approximation to the joint posterior, including roster nuisance terms.
   let contrast=()=>null
   if(interval&&ranked.length){
     const h=Array.from({length:n},()=>new Float64Array(n))
     for(let i=0;i<n;i++)h[i][i]=prior[i]
     for(const r of rows){
       const q=1/(1+Math.exp(-margin(x,r))),v=r.w*q*(1-q)
       r.ids.forEach((a,i)=>r.ids.forEach((b,j)=>{h[a][b]+=(i<r.k)===(j<r.k)?v:-v}))
     }
     for(let i=0;i<n;i++) for(let j=0;j<=i;j++){
       let d=h[i][j]
       for(let k=0;k<j;k++)d-=h[i][k]*h[j][k]
       h[i][j]=j===i?Math.sqrt(d):d/h[j][j]
     }
     // H = L L^T. The joint variance of a contrast is ||L^-1 c||².
     // Keep every player and lineup in the solve, including unranked players.
     contrast=(a,b)=>{
       const left=people.get(a),right=people.get(b)
       if(a===b||!left?.eligible||!right?.eligible)return null
       const z=new Float64Array(n)
       let variance=0
       for(let i=0;i<n;i++){
         let v=i===left.index?SCALE:i===right.index?-SCALE:0
         for(let j=0;j<i;j++)v-=h[i][j]*z[j]
         z[i]=v/h[i][i]
         variance+=z[i]*z[i]
       }
       const delta=left.score-right.score,sd=Math.sqrt(variance),radius=1.95996398454*sd
       const together=left.mates.get(b)||0
       const opposed=left.games.filter(g=>g[g[5].includes(a)?6:5].includes(b)).length
       return {delta,sd,lo:delta-radius,hi:delta+radius,pPositive:normal(delta/sd),
               locked:left.signature===right.signature,together,opposed}
     }
     let seed=671057
     function random(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return (seed+.5)/4294967296}
     const draw=x.slice(), pulls=ranked.map(()=>[])
     for(let j=0;j<500;j++){
       for(let i=n-1;i>=0;i--){
         let z=Math.sqrt(-2*Math.log(random()))*Math.cos(2*Math.PI*random())
         for(let a=i+1;a<n;a++)z-=h[a][i]*draw[a]
         draw[i]=z/h[i][i]
       }
       const order=ranked.map((p,i)=>[i,p.value+draw[p.index]]).sort((a,b)=>b[1]-a[1])
       order.forEach(([i],place)=>pulls[i].push(place+1))
     }
     ranked.forEach((p,i)=>{const v=pulls[i].sort((a,b)=>a-b);p.lo=v[50];p.hi=v[449]})
   }
   return {end,games,series,people,ranked,sorted,contrast}
 }
 return {fit,cutoff,instant,printable,shown,select}
})()
if(typeof module!=='undefined')module.exports=Ratings
