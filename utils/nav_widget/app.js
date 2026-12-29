'use strict';
const $=q=>document.querySelector(q), $$=q=>[...document.querySelectorAll(q)];
const escapeText=v=>String(v??'').replace(/[<>"'&]/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const safe=escapeText;
const icons={
 panel:'M4 3h16q2 0 2 2v14q0 2-2 2H4q-2 0-2-2V5q0-2 2-2ZM9 3v18',
 close:'M6 6l12 12M6 18 18 6',home:'m3 9 9-7 9 7v11a1 1 0 0 1-1 1h-5v-8H9v8H4a1 1 0 0 1-1-1Z',
 dash:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 people:'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM17 3.3a4 4 0 0 1 0 7.4M22 21v-2a4 4 0 0 0-3-3.85',
 user:'M20 21v-1a5 5 0 0 0-5-5H9a5 5 0 0 0-5 5v1M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
 cal:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4M17 3v4M3 10h18M8 14h.1M12 14h.1M16 14h.1M8 17h.1M12 17h.1',
 learn:'m2 9 10-5 10 5-10 5L2 9ZM6 11v5q6 5 12 0v-5M22 9v7',
 teacher:'M3 15V4q0-1 1-1h16q1 0 1 1v11q0 1-1 1h-8M12 7h5M12 10h3M10 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM2 21q0-4 5-4t5 4',
 layers:'m2 7 10-5 10 5-10 5Zm0 5 10 5 10-5M2 17l10 5 10-5',
 book:'M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2Zm0 0v15',
 result:'M3 3v18h18M8 16v-5M13 16V6M18 16V9',
 paper:'M13 2H6Q4 2 4 4v16q0 2 2 2h12q2 0 2-2V9ZM13 2v7h7M8 13h8M8 17h5',
 edit:'M13 5H5q-2 0-2 2v12q0 2 2 2h12q2 0 2-2v-8M9 15l1-4L19 2l3 3-9 9-4 1Zm8-11 3 3',
 booklet:'M20 18V3H6a3 3 0 0 0-3 3v12q0 3 3 3h14M3 18q0-3 3-3h14M8 7h7M8 10h4M19 15v6',
 clipboard:'M8 5H6q-2 0-2 2v13q0 2 2 2h12q2 0 2-2V7q0-2-2-2h-2M9 2h6q1 0 1 1v3H8V3q0-1 1-1ZM8 14l3 3 5-6',
 gear:'M10 2h4l.6 2.8 2.1 1.1 2.8-.9 2 3.5-2.1 1.9v3.2l2.1 1.9-2 3.5-2.8-.9-2.1 1.1L14 22h-4l-.6-2.8-2.1-1.1-2.8.9-2-3.5 2.1-1.9v-3.2L2.5 8.5l2-3.5 2.8.9 2.1-1.1L10 2ZM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0Z',
 exit:'M10 3H5Q3 3 3 5v14q0 2 2 2h5M16 7l5 5-5 5M21 12H9',
 shield:'M12 22S4 19 4 12V5l8-3 8 3v7c0 7-8 10-8 10ZM8.5 12l2.5 2.5 5-5',
 check:'m5 12 4 4 10-10',circle:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Z',ok:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Zm-14 0 3 3 5-6',
 down:'m6 9 6 6 6-6',right:'m9 6 6 6-6 6',filter:'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm6 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
 help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9.1 9a3 3 0 1 1 4.7 2.5Q12 12.5 12 14M12 17h.01',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v5M12 7.5h.01',
 target:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0ZM13.6 12a1.6 1.6 0 1 1-3.2 0 1.6 1.6 0 1 1 3.2 0Z',
 trend:'m2 17 7-7 4 4 8-9M15 5h6v6',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 6v6l4 2',
 mail:'M5 4h14q3 0 3 3v10q0 3-3 3H5q-3 0-3-3V7q0-3 3-3ZM2 7l10 7L22 7',
 search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM16 16l6 6',
 download:'M12 3v12m-5-5 5 5 5-5M3 15v4q0 2 2 2h14q2 0 2-2v-4',
 bookmark:'M6 3h12v18l-6-4-6 4Z',eye:'M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
 reset:'M3 4v6h6M3 10a9 9 0 1 1 1 7',lock:'M6 10h12q2 0 2 2v8q0 2-2 2H6q-2 0-2-2v-8q0-2 2-2ZM8 10V7a4 4 0 0 1 8 0v3M12 15v2',
 pin:'M20 10q0 5-8 12Q4 15 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z'
}
const I=(k,c='')=>k?`<svg aria-hidden="true" viewBox="0 0 24 24" class="i ${c}"><path d="${icons[k]}"/></svg>`:'';
const B=(act,s,icon='',cls='btn',attrs='')=>`<button type="button" class="${cls}" data-act="${act}" ${attrs}>${I(icon)}${s}</button>`,
ic=(k,c='')=>`<span class="ic ${c}">${I(k)}</span>`,tag=(s,c='')=>`<span class="tag ${c}">${s}</span>`,
panel=(s,c='')=>`<section class="panel ${c}">${s}</section>`, row=(s,c='')=>`<div class="row ${c}">${s}</div>`,
notice=(s,w=false)=>`<div class="notice ${w?'warn':''}">${I('info')}<div>${s}</div></div>`,
head=(s,m='',r='')=>`<div class="phead"><div><h2>${s}</h2>${m?`<div class="quiet">${m}</div>`:''}</div>${r}</div>`,
field=(label,ctrl)=>`<label class="field"><span>${label}</span>${ctrl}</label>`,
fr=(n,p=2)=>Number(n).toLocaleString('fr-FR',{maximumFractionDigits:p,roundingMode:'halfEven'}),pct=(n,p=2)=>n==null?'—':fr(n,p)+' %',sum=arr=>arr.reduce((a,b)=>a+b,0),
bar=n=>`<div class="dataBar"><span class="strip"><i style="width:${n||0}%"></i></span><b>${pct(n,2)}</b></div>`;
const baseStages=['Initial','Jour 1','Jour 2','Jour 3','Jour 4','Examen'],baseTitles=['Positionnement','Atelier du jour 1','Atelier du jour 2','Atelier du jour 3','Atelier du jour 4','Examen blanc · Série 1'];
let stages=baseStages,stageTitles=baseTitles,stepIds=[0,1,2,3,4,5],comparison=5
const compareTitle=()=>data.iso?'Examen '+(comparison===7?'B':'A'):'Examen blanc'
const compareControl=()=>data.iso?'<div class="iso-compare"><span class="sm">Comparer au positionnement</span>'+tabs([['5','Examen A'],['7','Examen B']],String(comparison),'compare')+'</div>':''
const diff=(n,unit=' pts')=>n==null?'—':(n>0?'+':n<0?'−':'')+fr(Math.abs(n))+unit
function metric(text,value,m,k,clr,act){
 return B(act,`<span class="label">${ic(k,clr)}${text}</span><span><span class="num">${value}</span><span class="sm">${m}</span></span>`,'','metric')
}
function chart(){
 if(data.iso && innerWidth<600){
   const lines=stepIds.map(i=>{const sc=score(i);return B('stage:'+i,'<span>'+stageTitles[i]+'</span>'+bar(sc.p),'','iso-step')}).join('')
   return panel(head('Résultats par étape')+'<div class="iso-step-list">'+lines+'</div><div class="chartFoot">'+I('info')+detailLabel()+'</div>','chartpanel')
 }
 const tiny=innerWidth<600,small=innerWidth<1261&&innerWidth>1050
 const w=tiny?350:small?514:640,h=tiny?224:small?238:234,top=28,base=h-34,margin=tiny?41:53
 let xs=stepIds.map((_,i)=>margin+(w-margin-(tiny?29:44))*i/(stepIds.length-1))
 const Y=y=>base-(base-top)*y/100
 const s=stepIds.map(i=>score(i))
 const lines=[0,25,50,75,100].map(n=>`<path d="M${margin-1} ${Y(n)} H${w-10}" fill="none" stroke="#dce8e2" stroke-dasharray="4 4"/><text x="${margin-9}" y="${Y(n)+4}" text-anchor="end">${n}${tiny?'':' %'}</text>`).join('')
 let path='',marks='',area=''
 s.forEach(({p,n,got,total},i)=>{
 const x=xs[i],y=Y(p)
 if(p!=null){
 if(!i||s[i-1].p==null){path+='M'+x+' '+y;area+='M'+x+' '+base+'L'+x+' '+y}
 else{const a=xs[i-1],prev=Y(s[i-1].p),dx=(x-a)*.35;let cmd='C'+(a+dx)+' '+prev+' '+(x-dx)+' '+y+' '+x+' '+y;path+=cmd;area+=cmd}
 if(i===s.length-1||s[i+1].p==null)area+='L'+x+' '+base+'Z'
 }
 const ix=stepIds[i], caption=stageTitles[ix]+' · '+(n?pct(p)+' · '+got+'/'+total+' · '+n+' remise'+(n>1?'s':''):'Pas de résultat pour les domaines choisis')
 marks+=`<g role="button" tabindex="0" data-act="stage:${ix}" aria-label="${caption}"><title>${caption}</title><rect x="${x-19}" y="0" width="38" height="${h}" fill="transparent"/>${n?`<circle class="halo" cx="${x}" cy="${y}" r="13" fill="#008662"/><circle cx="${x}" cy="${y}" r="4.8" fill="white" stroke="#00795a" stroke-width="3"/><text class="value" text-anchor="middle" x="${x}" y="${y-14}">${pct(p,tiny?0:2)}</text>`:`<text x="${x}" y="${base-10}" text-anchor="middle">—</text>`}<text x="${x}" y="${h-8}" text-anchor="middle">${(data.iso||tiny)&&ix>0&&ix<5?'J'+ix:data.iso&&ix===5?'A':data.iso&&ix===7?'B':stages[ix]}</text></g>`
 })
 return panel(head('Résultats par étape','','<span class="chartKey">'+(trainer()?'Groupe':'Mes scores')+'</span>')+`<div class="plot"><svg aria-label="Taux de réussite par étape" viewBox="0 0 ${w} ${h}"><defs><linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#20b886" stop-opacity=".24"/><stop offset="100%" stop-color="#20b886" stop-opacity=".015"/></linearGradient></defs>${lines}<path fill="url(#area)" d="${area}"/><path stroke="#00795a" d="${path}" stroke-width="3.3" fill="none"/>${marks}</svg></div><div class="chartFoot">${I('info')}${detailLabel()}</div>`,'chartpanel')
}
function table(headers,lines){return `<div class="tablebox" tabindex="0"><table><thead><tr>${headers.map(x=>'<th scope="col">'+x+'</th>').join('')}</tr></thead><tbody>${lines.map(([id,...r])=>`<tr ${id?'data-act="'+id+'"':''}>${r.map(x=>'<td>'+x+'</td>').join('')}</tr>`).join('')}</tbody></table></div>`}
function tabs(opts,active,cmd='tab'){return `<div class="pills">${opts.map(([id,t])=>B(cmd+':'+id,t,'','pilltab'+(id===active?' on':''),'aria-pressed="'+(id===active)+'"')).join('')}</div>`}
const art=`<svg class="art" viewBox="0 0 310 210" fill="none" aria-hidden="true"><g stroke="#c1eedd" opacity=".19"><circle cx="158" cy="111" r="115"/><circle cx="158" cy="111" r="97"/><circle cx="158" cy="111" r="78"/></g><path fill="#004232" d="m41 63 110 26 110-26v95l-110 30-110-30z"/><path fill="#f3f8f4" d="m49 56 102 26 104-26v94l-104 28-102-28z"/><path fill="#bbdfce" d="m151 82 104-26v94l-104 28z"/><path fill="#d7efe5" d="M56 42q67 5 95 39v87q-36-30-95-30Z"/><path fill="#f5fffb" d="M247 42q-67 5-96 39v87q36-30 96-30Z"/><g stroke="#6aa892" stroke-width="3.2" stroke-linecap="round"><path d="M75 69q32 5 55 18M75 88q32 5 55 18M75 108q20 3 35 10M171 88q21-14 56-18M171 108q21-14 56-18M171 128q18-12 40-15"/></g><path d="M201 18h25v58l-13-9-12 9Z" fill="#ffdb88"/><circle cx="238" cy="145" r="30" fill="#ffdb88"/><path d="m226 145 8 8 16-18" stroke="#034635" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
let data,host=null,tab,detail=null,previous=''
const trainer=()=>data.staff, rows=()=>data.people
const domainIds=()=>data.filter.length?data.filter:data.domains.map((_,i)=>i)
function score(n,people=rows(),dd=data.filter){
 let got=0,total=0,k=0
 for(const x of people){
  let pair=x.totals[n]
  if(dd.length){
   if(!x.stages[n])continue
   pair=dd.reduce(([s,t],j)=>[s+x.stages[n][j][0],t+x.stages[n][j][1]],[0,0])
  }
  if(pair&&pair[1]>0){got+=pair[0];total+=pair[1];k++}
 }
 return {got,total,n:k,p:total>0?100*got/total:null}
}
const result=s=>s.n?fr(s.got)+'/'+fr(s.total):'—'
const matched=(r,d)=>r.filter(p=>(comparison===7?p.paired_b:p.paired)&&score(0,[p],d).n&&score(comparison,[p],d).n)
function delta(r=rows(),d=data.filter){
 const a=matched(r,d)
 return a.length?Math.round((score(comparison,a,d).p-score(0,a,d).p)*100)/100:null
}
function detailLabel(){
 if(data.filter.length)return 'Seules les remises ventilées dans les domaines choisis sont comptées.'
 if(stages.some((_,i)=>score(i).n!==rows().length))return 'Une étape manquante reste vide. Sélectionne un point pour voir les remises.'
 return 'Sélectionne un point pour consulter le détail de l’étape.'
}
function stats(){
 const a=score(0),b=score(comparison),pts=delta(),r=rows(),n=matched(r,data.filter).length
 const m=(x)=>x.n?result(x)+' points':'Aucune remise'
 return compareControl()+'<div class="metrics">'+(trainer()?metric('Stagiaires',r.length,data.count+' session'+(data.count>1?'s regroupées':' sélectionnée'),'people','','tab:people'):metric('Ateliers réalisés',r[0].totals.slice(1,5).filter(Boolean).length+' <em>/ 4</em>','Sur les quatre jours','learn','','tab:stages'))+
 metric('Positionnement',pct(a.p),m(a),'target','blue','stage:0')+metric(compareTitle(),pct(b.p),m(b),'clipboard','violet','stage:'+comparison)+
 metric(data.iso?'Écart initial → '+(comparison===7?'B':'A'):'Écart de score',pts==null?'—':diff(pts,'')+' <em>pts</em>',!n?'Comparaison indisponible':trainer()?n+' parcours comparable'+(n>1?'s':''):'Initial et examen blanc','trend','amber','gap')+'</div>'
}
function tasks(){
 const items=trainer()?[['copies','edit','amber','Copies à corriger','Épreuves écrites'],['books','booklet','blue','Livrets pédagogiques','Préparer les restitutions'],['review','mail','violet','Bilan pédagogique','Groupe et orientation']]:[['activities','learn','amber','Mes activités','Quiz et ateliers'],['books','booklet','blue','Mes livrets','Consulter mes résultats'],['review','mail','violet','Mes conseils','Messages du formateur']]
 return panel(head('Accès rapides')+items.filter(a=>data.routes.includes(a[0])).map(([k,i,c,t,m])=>B('page:'+k,ic(i,c)+'<span class="grow"><b>'+t+'</b><small>'+m+'</small></span>'+I('right'),'','task')).join('')+
 (data.routes.includes('detail')?B('page:detail','Analyse détaillée','trend','btn primary'):B('page:results',trainer()?'Ouvrir les résultats':'Mes résultats','result','btn primary')),'tasks')
}
const name=p=>safe(p.name)+(data.count>1?'<br><small>'+safe(p.cohort)+'</small>':'')
const dom=i=>'D'+(i+1)+' · '+safe(data.domains[i])
function peopleTable(){
 return table(['Stagiaire','Initial','Ateliers',...(data.iso?['P20+','Examen A','Examen B']:['Examen blanc']),'Écart'+(data.iso?(comparison===7?' B':' A'):''),''],rows().map((p,i)=>{
 const id='person:'+i
 return [id,B(id,'<span class="avatar av'+(i%5)+'">'+safe(p.name.slice(-1))+'</span><span>'+name(p)+'</span>','','subtle'),pct(score(0,[p]).p),p.totals.slice(1,5).filter(Boolean).length+' / 4',...(data.iso?[bar(score(6,[p]).p),bar(score(5,[p]).p),bar(score(7,[p]).p)]:[bar(score(5,[p]).p)]),tag(diff(delta([p])),delta([p])<0?'gold':''),I('right')]
 }))
}
function domainsTable(){
 return table(['Domaine','Initial',...(data.iso?['Examen A','Examen B']:['Examen blanc']),'Écart'+(data.iso?(comparison===7?' B':' A'):''),''],domainIds().map(i=>{
 const id='domain:'+i, gap=delta(rows(),[i])
 return [id,B(id,dom(i),'','link'),pct(score(0,rows(),[i]).p),...(data.iso?[bar(score(5,rows(),[i]).p),bar(score(7,rows(),[i]).p)]:[bar(score(5,rows(),[i]).p)]),tag(diff(gap),gap<0?'gold':''),I('right')]
 }))
}
function stageTable(rr=rows(),dd=data.filter){
 return table(['Étape',...(trainer()?['Remises']:[]),'Points','Taux de réussite'],stepIds.map(i=>{
 const t=stageTitles[i],s=score(i,rr,dd)
 return [null,t,...(trainer()?[s.n]:[]),result(s),bar(s.p)]
 }))
}
function breakdown(){
 const choices=[...(trainer()?[['people','Stagiaires']]:[]),['domains','Domaines'],['stages','Étapes']]
 return panel(head(trainer()?(data.count>1?'Suivi des sessions':'Suivi de la session'):'Détail de ma progression','',tabs(choices,tab))+
 (tab==='people'?peopleTable():tab==='domains'?domainsTable():stageTable())+'<div style="padding:14px 20px" class="sm">Premier positionnement, puis dernière remise par étape · '+(data.iso?'P20+, examens A et B distincts. Les écrits sont dans les résultats.':stageTitles[5]+'. Les autres séries et les écrits sont dans les résultats.')+'</div>','tableCard')
}
function details(){
 if(!detail)return ''
 const [k,v]=detail.split(':'),i=Number(v)
 let t,body
 if(k==='gap'){
 const rr=matched(rows(),data.filter)
 t=data.iso?'Écart entre le positionnement et '+compareTitle():'Écart entre le positionnement et l’examen'
 body='<p>Seuls les parcours avec les deux remises dans cet ordre sont comparés. L’écart en points de pourcentage ne mesure pas à lui seul la maîtrise professionnelle.</p><br>'+stageTable(rr)
 }else if(k==='person'){t=name(rows()[i]);body=stageTable([rows()[i]])}
 else if(k==='domain'){t=dom(i);body=stageTable(rows(),[i])}
 else {
 t=stageTitles[i]
 body=table(['Domaine',...(trainer()?['Remises']:[]),'Points','Réussite'],domainIds().map(j=>{const s=score(i,rows(),[j]);return [null,dom(j),...(trainer()?[s.n]:[]),result(s),bar(s.p)]}))
 }
 return panel(head(t,'',B('close','Fermer','close','link'))+body,'details')
}
function render(){
 if(!data)return
 const path=data.path
 const banner=path?'<section class="hero"><div><div class="upper">Mon parcours · 4 jours</div><h2>'+safe(data.course)+'</h2><p>Retrouve tes activités, tes résultats et les conseils de ton formateur.</p>'+B('page:activities','Mes activités','learn','btn')+(data.routes.includes('dash')?B('page:dash','Ma progression','trend','btn'):'')+'</div>'+art+'</section>':''
 $('#root').innerHTML=banner+(data.routes.includes('dash')?stats()+(path?'':'<div class="twocol">'+chart()+tasks()+'</div>')+details()+breakdown():'')
}
function post(type,props){window.parent.postMessage({isStreamlitMessage:true,type,...props},host||'*')}
function activate(el){
 const a=el.dataset.act,[kind,key]=a.split(':')
 if(kind==='page'){
  if(data.routes.includes(key))post('streamlit:setComponentValue',{value:{page:key,seq:Date.now()},dataType:'json'})
  return
 }
 const wasCard=el.classList.contains('metric')
 if(kind==='compare'&&data.iso&&['5','7'].includes(key)){comparison=Number(key);detail=null}else if(kind==='tab'){tab=key;detail=null}else detail=kind==='close'?null:a
 render()
 const element=detail?$('.details .link'):kind==='compare'?$('.iso-compare .pilltab.on'):kind==='tab'?$('.pilltab.on'):$('.plot [data-act],.metric')
 element?.focus({preventScroll:true})
 if(detail||wasCard)element?.scrollIntoView({block:'nearest'})
}
document.addEventListener('click',e=>{const el=e.target.closest('[data-act]');if(el)activate(el)})
document.addEventListener('keydown',e=>{const el=e.target.closest('g[data-act]');if(el&&['Enter',' '].includes(e.key)){e.preventDefault();activate(el)}if(e.key==='Escape'&&detail)activate($('.details .link'))})
window.addEventListener('message',e=>{
 if(e.source!==window.parent||e.data?.type!=='streamlit:render'||(host&&host!==e.origin))return
 host=e.origin
 data=e.data.args.payload
 const key=JSON.stringify(data)
 if(key!==previous){detail=null;comparison=5;tab=trainer()?'people':data.path?'stages':'domains';previous=key}
 stages=data.iso?[...baseStages.slice(0,5),'Examen A','P20+','Examen B']:baseStages
 stageTitles=data.iso?[...baseTitles.slice(0,5),'Examen blanc A','P20+','Examen blanc B']:baseTitles
 stepIds=data.iso?[0,1,2,3,4,6,5,7]:[0,1,2,3,4,5]
 render()
})
new ResizeObserver(()=>post('streamlit:setFrameHeight',{height:Math.ceil(document.body.getBoundingClientRect().height)+3})).observe(document.body)
window.addEventListener('resize',()=>{if(data&&!data.path&&data.routes.includes('dash')&&(data.iso? (!!$('.iso-step-list'))!==(innerWidth<600):!!$('.plot')&&($('.plot svg').viewBox.baseVal.width===350)!==(innerWidth<600)))render()})
post('streamlit:componentReady',{apiVersion:1})
