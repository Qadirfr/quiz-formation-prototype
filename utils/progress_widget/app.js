"use strict";
const $=s=>document.querySelector(s);
const paths={
 graph:'M3 3v18h18M7 15l4-5 4 3 6-8',
 papers:'M9 5H5v16h14V5h-4M9 3h6v4H9zM8 11h8m-8 4h5',
 teacher:'M3 18h18V4H3v8m5 9 2-3m6 3-2-3M8 12l3-3 3 2 3-4',
 hat:'M2 9l10-5 10 5-10 5zM6 11v6q6 5 12 0v-6m4-2v7',
 group:'M16 21v-2a5 5 0 00-5-5H7a5 5 0 00-5 5v2M9 11a4 4 0 100-8 4 4 0 000 8M16 3.5a4 4 0 010 7.5m2 3a5 5 0 014 5v2',
 cal:'M4 5h16a1 1 0 011 1v14a1 1 0 01-1 1H4a1 1 0 01-1-1V6a1 1 0 011-1ZM7 3v4m10-4v4M3 10h18',
 save:'M12 3v11m-4-4 4 4 4-4M4 15v5h16v-5',
 down:'m6 9 6 6 6-6', close:'M6 6l12 12M6 18 18 6',
 baseline:'M21 12a9 9 0 11-9-9m5 9a5 5 0 11-5-5m0 5 8-8m-4 1V2l-3 3v6h6l3-3h-4',
 layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
 quiz:'M8 5H5a2 2 0 00-2 2v13a2 2 0 002 2h13a2 2 0 002-2V7a2 2 0 00-2-2h-3M8 3h7v4H8zM7 14l3 3 6-6',
 pen:'M13 5H5a2 2 0 00-2 2v12a2 2 0 002 2h12a2 2 0 002-2v-8M17 3a2.8 2.8 0 014 4L11 17l-5 1 1-5zM15 5l4 4',
 info:'M21.5 12a9.5 9.5 0 11-19 0 9.5 9.5 0 0119 0M12 11v5m0-9v.4',
 expand:'M7 8l5-5 5 5M7 16l5 5 5-5',collapse:'M7 3l5 5 5-5M7 21l5-5 5 5',
 plus:'M5 12h14M12 5v14',minus:'M5 12h14',
 print:'M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6zM17 11h1',
 table:'M3 4h18v16H3zM3 10h18M3 15h18M10 10v10',
 bulb:'M8 17h8m-7 4h6M8 17c0-3-3-3-3-8a7 7 0 0114 0c0 5-3 5-3 8',
 check:'M5 12l5 5L20 6',clock:'M21.5 12a9.5 9.5 0 11-19 0 9.5 9.5 0 0119 0M12 6v6l4 2',
 ring:'M12 2a10 10 0 110 20 10 10 0 010-20Zm0 10V2m0 10h10',
 radar:'M12 2l10 7-4 12H6L2 9zM12 7l5 4-2 6H9l-2-6zM12 2v5M2 9l5 2m10 0 5-2M6 21l3-4m6 0 3 4',
};
const icon=(name,size=18)=>'<svg width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[name]+'"/></svg>';
const logo='<span class="mark"><span>QA</span><i>'+icon("check",13)+'</i></span><span class="logotext">QA <b>Services</b></span>';

// The parent has already restricted the dataset to the authorized scope.
// Never treat names, titles, dates or topics from that dataset as markup.
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch]);
const fmt=v=>{const n=Math.round(v);return (n||0).toLocaleString('fr-FR')};
const points=v=>v.toLocaleString('fr-FR',{maximumFractionDigits:2});
const pct=v=>v==null?'—':fmt(v)+' %';
const delta=c=>c==null?'—':(Math.round(c.value)>0?'+':'')+fmt(c.value)+' pt'+(Math.abs(Math.round(c.value))>1?'s':'');
const ratio=v=>v.total?points(v.got)+' / '+points(v.total):'—';
const pointText=v=>v.total?ratio(v)+' points · '+pct(v.pct):'Non évalué';
const stageIcons=['baseline','layers','quiz','pen'];
const badge=c=>c?'<span class="delta '+(c.value<-.5?'neg':c.value<.5?'flat':'')+'">'+delta(c)+'</span>':'<span class="na">—</span>';
let people=[], topics=[], s, period, locked, hostOrigin, previous;
const group=()=>s.p<0;
const trainee=()=>s.role==='learner';
const finalName=()=>['','ateliers','QCM','écrit'][s.comparison];
const baseWho=()=>group()?people:[people[s.p]];
const who=()=>s.visible;
const published=a=>a.state==='published'&&a.max>0&&Number.isFinite(a.score);
const inSlot=(p,slot)=>p.attempts.filter(a=>a.slot===slot);
const hasChoice=(p,slot)=>inSlot(p,slot).filter(published).length>1;
const activeTopics=()=>topics.filter(t=>s.keys.has(t.key));
const title=()=>s.view==='exams'?(trainee()?'Mes épreuves':'Suivi des épreuves'):trainee()?'Ma progression':group()?'Progression du groupe':'Progression individuelle';
const dateText=a=>{
 const date=new Date(a.date);
 return a.date&&Number.isFinite(date.valueOf())?date.toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short',timeZone:'Europe/Paris'}):'';
};
const attemptName=a=>[a.title||units[a.slot],dateText(a)].filter(Boolean).join(' · ');
const examSlots=[5,6];
const workshopCount=(copies,n)=>s.workshops.length?
 copies+' / '+(n*s.workshops.length)+' atelier'+(n*s.workshops.length>1?'s':''):'Aucun atelier';
const profileStage=()=>s.graded.includes(s.comparison)?s.comparison:s.graded[0]??2;
function reselect(){
 const participants=baseWho();
 // Les activités hors sélection ne doivent pas pénaliser le taux de réalisation.
 s.slots=new Set(participants.flatMap(p=>p.attempts.map(a=>a.slot)));
 s.workshops=stagesMap[1].filter(slot=>s.slots.has(slot));
 s.series={};
 for(const slot of examSlots){
   const list=new Map();
   for(const p of participants)for(const a of inSlot(p,slot)){
     if(!list.has(a.unit))list.set(a.unit,a.title||units[slot]);
   }
   s.series[slot]=Array.from(list);
 }
 s.visible=participants.map(p=>{
   const selected=[...p.selected];
   for(const slot of s.slots){
     const pick=s.picks[slot];
     if(pick===undefined||pick<0)continue;
     const options=inSlot(p,slot).filter(published);
     selected[slot]=group()?options.filter(a=>a.unit===s.series[slot][pick]?.[0]).at(-1)||null:
       options.find(a=>a.id===pick)||null;
   }
   return {...p,selected};
 });
 if(group()&&s.paired&&s.view==='overview')s.visible=s.visible.filter(p=>[...s.slots].every(i=>p.selected[i]));
 s.keys=new Set(s.visible.flatMap(p=>p.selected.flatMap(a=>a?a.details.map(d=>d.key):[])));
 const summary=grades(s.visible);
 s.graded=stagesMap.map((_,i)=>i).filter(i=>summary[i].total);
 if(!s.graded.includes(s.comparison))s.comparison=[2,3,1].find(i=>summary[i].total)??2;
}
function scopedAttempts(p,slot){
 const list=inSlot(p,slot);
 return !group()||!(s.picks[slot]>=0)?list:list.filter(a=>a.unit===s.series[slot][s.picks[slot]]?.[0]);
}
function stateLabel(a,slot){
 if(a?.state==='published')return slot===6?'Publié':'Terminé';
 if(a?.state==='submitted')return trainee()?'En correction':'À corriger';
 if(a?.state==='draft'){
   if(slot!==6)return 'Brouillon enregistré';
   return a.elapsed?'Échéance passée · remise à vérifier':!a.date?'Non démarré':'En cours';
 }
 return slot===6&&locked?'Accès restreint':'Aucun résultat';
}
const stateOf=(p,slot=6)=>stateLabel(p.selected[slot]||scopedAttempts(p,slot).at(-1),slot);
function statusTag(a,slot=6){
 const key=({published:0,submitted:1,draft:2})[a?.state]??3;
 return '<span class="state st'+key+'">'+stateLabel(a,slot)+'</span>';
}
function switcher(kind,options,value,cls=''){
 return '<div class="switch '+cls+'">'+options.map(([id,label,ico])=>'<button data-action="'+kind+'" data-key="'+id+'" aria-pressed="'+(value==id)+'">'+(ico?icon(ico,17):'')+esc(label)+'</button>').join('')+'</div>';
}
function select(name,aria,opts,current,cls='',ic=''){
 return '<label class="picker '+cls+'">'+(ic?icon(ic):'')+'<select aria-label="'+esc(aria)+'" data-pick="'+name+'">'+opts.map(([i,l])=>'<option value="'+esc(i)+'" '+(i==current?'selected':'')+'>'+esc(l)+'</option>').join('')+'</select>'+icon('down',16)+'</label>';
}
function attemptFilters(){
 const fields=[];
 for(const slot of stagesMap.flat()){
   const p=who()[0];
   if(group()&&(!examSlots.includes(slot)||s.series[slot].length<2))continue;
   if(!group()&&!hasChoice(p,slot))continue;
   const opts=group()?[[-1,'Dernière note par stagiaire'],...s.series[slot].map((e,i)=>[i,e[1]])]:
     inSlot(p,slot).filter(published).map((a,i)=>[a.id,(i+1)+' · '+attemptName(a)]);
   const title=slot===5?'QCM blanc':slot===6?'Écrit blanc':units[slot];
   fields.push('<div><b>'+esc(title)+'</b>'+select('pick'+slot,title+' retenu',opts,group()?s.picks[slot]??-1:p.selected[slot]?.id,'attempt')+'</div>');
 }
 if(!fields.length)return '';
 return '<div class="selections">'+fields.join('')+'</div>';
}
function render(){
 if(!s)return;
 hideTip();reselect();
 const tabs=[['overview','Progression','graph'],['exams',trainee()?'Mes épreuves':'Suivi des épreuves','papers']];
 $('#top').innerHTML='<div class="brand">'+logo+'</div><nav aria-label="Tableau de bord">'+tabs.map(([id,label,ic])=>'<button data-action="view" data-key="'+id+'" '+(s.view===id?'aria-current="page"':'')+'>'+icon(ic)+label+'</button>').join('')+'</nav><span class="viewer">'+icon(trainee()?'hat':'teacher')+(trainee()?'Stagiaire':'Formateur')+'</span>';
 const names=group()?who().length+' stagiaire'+(who().length>1?'s':'')+(who().length<people.length?' sur '+people.length:''):people[s.p].name;
 const meta='<span class="meta">'+icon('cal',16)+esc(period)+'</span><span class="meta">'+icon(trainee()?'hat':'group',17)+esc(names)+'</span>';
 const actions=(trainee()?'':select('person','Choisir le groupe ou un stagiaire',[[-1,'Tout le groupe'],...people.map(p=>[p.id,p.name])],s.p,'people','group'))+'<button class="primary" data-action="export">'+icon('save',18)+'Exporter</button>';
 const notice=locked?'<p class="restricted">Écrits : déverrouille chaque épreuve dans la barre latérale pour inclure ses résultats.</p>':'';
 $('#main').innerHTML='<div class="titlebar"><div><h1>'+title()+'</h1><div class="subtitle">'+meta+'</div></div><div class="actions">'+actions+'</div></div>'+notice+attemptFilters()+(s.view==='overview'?overview():exams());
 $('#footer').innerHTML='<span>QA Services &nbsp;·&nbsp; CDPO</span><button data-action="method">'+icon('info',16)+'Comprendre les calculs</button>';
 document.title=title()+' · CDPO | QA Services';
}
function cards(){
 const rows=grades(who());
 return '<div class="cards">'+rows.map((r,i)=>{
   const n=who().length;
   const sub=group()?[r.copies+' / '+n+' évaluations',workshopCount(r.copies,n),r.copies+' / '+n+' copies',locked&&!r.n?'Accès restreint':r.n+' / '+n+' notes publiées'][i]:
     i===1?workshopCount(r.copies,1):r.total?ratio(r)+' points':stateOf(who()[0],stagesMap[i][0]);
   const diff=i===2?change(who(),null,2):null;
   return '<button class="kpi k'+i+'" data-action="step" data-key="'+i+'" aria-label="Détail : '+stages[i]+' · '+pct(r.pct)+'"><span class="khead"><span class="ico">'+icon(stageIcons[i],19)+'</span>'+stages[i]+'</span><span class="kbottom"><span class="knum">'+(r.total?fmt(r.pct)+'<small> %</small>':'—')+'</span>'+(diff?'<span class="metricDelta" title="Écart par rapport au pré-assessment, en points de pourcentage">'+icon('graph',15)+delta(diff)+'</span>':'')+'</span><span class="kfoot">'+sub+'</span></button>'
 }).join('')+'</div>';
}
function overview(){
 if(!who().length)return '<div class="panel empty"><b>Aucun parcours complet</b><span>Il faut une note à chaque étape et à chaque atelier inclus.</span><button class="plain" data-action="unpair">Revenir à tout le groupe</button></div>';
 if(!s.graded.length)return cards()+'<div class="panel empty"><b>Aucune note à afficher pour cette sélection</b><span>Les évaluations en cours ou en attente de correction ne sont pas notées zéro.</span><button class="plain" data-action="view" data-key="exams">Voir les épreuves</button></div>';
 const progression=s.graded.length===1?singleStage(s.graded[0]):'<div class="pHead"><h2>Évolution des scores</h2>'+switcher('mode',[['domain','Par domaine'],['global','Global']],s.mode)+'</div>'+lineChart();
 const scoreView=progression?'<article class="panel linecard">'+progression+'</article>':'';
 return cards()+'<section class="charts">'+scoreView+'<article class="panel profile">'+profile(!progression)+'</article></section>'+
   topicPanel()+seriesPanel()+comparison()+tablePanel()+insights();
}
function sameControl(){
 return group()&&s.slots.size>1?'<label class="same"><input type="checkbox" id="same" '+(s.paired?'checked':'')+'>Même effectif</label>':'';
}
function singleStage(stage){
 const score=grades(who())[stage];
 // Un seul domaine ne dessine pas de radar ; le profil inclut déjà ses barres.
 if(stage!==1&&domains.some(d=>!grades(who(),d.id)[stage].total))return '';
 const bars=stage===1?s.workshops.map(i=>detailBlock(units[i],result(who(),null,[i]))):
    domains.map(d=>detailBlock('D'+(d.id+1)+' · '+d.short,grades(who(),d.id)[stage],d.color));
 return '<div class="pHead"><h2>'+stages[stage]+'</h2><b>'+ratio(score)+' pts</b></div><div class="partial">'+
    bars.join('')+
    '</div><div class="lineNote"><span>Une seule étape notée. Aucun écart calculé.</span>'+sameControl()+'</div>';
}
function tipAttr(label){
 return 'tabindex="0" role="img" aria-label="'+esc(label.replaceAll('|',', '))+'" data-tip="'+esc(label)+'"';
}

function lineChart(){
 const multi=s.mode==='domain',ppl=who(),small=innerWidth<580;
 const series=multi?domains.map(d=>({...d,rows:grades(ppl,d.id)})):[{id:-1,name:'Score global',color:'#008373',rows:grades(ppl)}];
 const W=small?360:708,H=small?222:218,xx=small?[46,135,229,327]:[64,258,452,646],height=H-54;
 const yy=v=>15+(1-v/100)*height;
 const path=(a,b)=>{let diff=(b[0]-a[0])*.4;return 'M'+a.join(' ')+' C'+(a[0]+diff)+' '+a[1]+' '+(b[0]-diff)+' '+b[1]+' '+b.join(' ')};
 let graph='<svg class="line" viewBox="0 0 '+W+' '+H+'" aria-label="Résultats au fil du parcours en pourcentage"><defs><linearGradient id="wash" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#31b798" stop-opacity=".16"/><stop offset="1" stop-color="#31b798" stop-opacity=".012"/></linearGradient></defs>';
 for(let a=0;a<=100;a+=25)graph+='<path d="M'+(small?35:48)+' '+yy(a)+' H'+(W-9)+'" stroke="#dce6e9" stroke-dasharray="'+(a?'4 5':'none')+'"/><text x="'+(small?27:38)+'" y="'+(yy(a)+4)+'" text-anchor="end">'+a+' %</text>';
 xx.forEach((x,i)=>{graph+='<text x="'+x+'" y="'+(H-9)+'" text-anchor="middle" class="stageLabel">'+(small?['Initial','Ateliers','QCM','Écrit'][i]:['Pré-assessment','Ateliers','QCM blanc','Écrit blanc'][i])+'</text>'});
 for(const d of series){
  const coords=d.rows.map((r,i)=>r.total?[xx[i],yy(r.pct)]:null);
  graph+='<g opacity="'+(multi && s.focus!==-1 && s.focus!==d.id ? 0.14 : 1)+'">';
  for(let i=1;i<4;i++){
    const a=coords[i-1],b=coords[i];if(!a||!b)continue;
    const curve=path(a,b);
    if(!multi)graph+='<path d="'+curve+'V'+yy(0)+'H'+a[0]+'Z" fill="url(#wash)"/>';
    graph+='<path d="'+curve+'" fill="none" stroke-linecap="round" stroke="'+d.color+'" stroke-width="'+(small?2.45:3.1)+'" '+(i===3?'stroke-dasharray="6 6"':'')+'/>';
  }
  coords.forEach((xy,i)=>{
    if(!xy)return;
    const [x,y]=xy;
    graph+='<circle cx="'+x+'" cy="'+y+'" r="'+(small?4:5)+'" fill="white" stroke="'+d.color+'" stroke-width="'+(small?2.35:3)+'"/>';
    if(!multi||s.focus===d.id)graph+='<text class="value" text-anchor="middle" x="'+x+'" y="'+(y<25?y+22:y-12)+'" style="fill:'+d.color+'">'+pct(d.rows[i].pct)+'</text>';
  });
  graph+='</g>'
 }
 for(let i=0;i<4;i++){
   let label=stages[i]+'|'+series.map(d=>{let v=d.rows[i];return (multi?'D'+(d.id+1)+' · '+d.short+' : ':'')+pct(v.pct)+(v.total?' ('+ratio(v)+')':'')}).join('|');
   const ww=small?80:150;
   graph+='<rect class="hoverbar" x="'+Math.max(31,xx[i]-ww/2)+'" y="3" height="'+(H-8)+'" width="'+ww+'" rx="8" '+tipAttr(label)+'/>';
 }
 graph+='</svg>';
 let legend=multi?domains.map(d=>'<button style="--d:'+d.color+'" data-action="focus" data-key="'+d.id+'" aria-pressed="'+(s.focus===d.id)+'" class="'+(s.focus>=0&&s.focus!==d.id?'muted':'')+'"><i></i>D'+(d.id+1)+' · '+d.mini+'</button>').join(''):'<span class="emphasis">Score global, toutes questions évaluées</span>';
 const last=grades(ppl)[3];
 const note=group()?(s.paired?'Parcours complets uniquement.':locked&&!last.n?'Écrits : accès restreint.':'Écrit : '+last.n+' / '+ppl.length+' notes publiées.'):last.total?'L’écrit est noté séparément, sur '+points(last.total)+' points.':'Écrit : '+stateOf(ppl[0]).toLowerCase()+'. Aucun zéro ajouté.';
 return '<div class="legend">'+legend+'</div>'+graph+'<div class="lineNote"><span>'+note+'</span>'+sameControl()+'</div>'
}
function profile(solo=false){
 const idx=s.show==='pie'&&s.graded.includes(s.distribution)?s.distribution:profileStage();
 const controls=switcher('show',[['radar','Radar','radar'],['pie','Camembert','ring']],s.show,'plot');
 const available=s.graded.filter(i=>i>0||s.show==='pie'||s.graded.length===1);
 const current=available.length>1?select(s.show==='pie'?'distribution':'comparison','Évaluation du graphique',available.map(i=>[i,brief[i]]),idx,'small'):esc(brief[idx]);
 const rows=domains.map(d=>grades(who(),d.id)),refs=rows.map(r=>r[0]),picked=rows.map(r=>r[idx]);
 const values=grades(who())[idx];
 let content='';
 if(s.show==='radar'){
   let xy=(i,r)=>{const a=i*2*Math.PI/3;return [195+r*Math.sin(a),119-r*Math.cos(a)]};
   let poly=rs=>rs.map((r,i)=>xy(i,r*.88).join(',')).join(' ');
   let rad='<svg class="rad" viewBox="0 0 390 216" role="img" aria-label="Radar : '+domains.map((d,i)=>d.mini+' '+pct(refs[i].pct)+' puis '+pct(picked[i].pct)).join(', ')+'">';
   [100,75,50,25].forEach((v,i)=>rad+='<circle cx="195" cy="119" r="'+(v*.88)+'" fill="'+(i%2?'white':'#f6f9fa')+'" stroke="#dae5e8"/>');
   domains.forEach((d,i)=>{rad+='<path d="M195 119L'+xy(i,88).join(' ')+'" stroke="#c6d5db"/>'});
   [25,50,75,100].forEach(v=>rad+='<text class="axis" x="'+(195+v*.78)+'" y="'+(121-v*.405)+'">'+v+'</text>');
   const trace=(rs,c,isInitial)=>{
     const vals=rs.map(r=>r.pct);
     if(vals.every(x=>x!=null))rad+='<polygon points="'+poly(vals)+'" stroke="'+c+'" stroke-width="2.6" '+(isInitial?'stroke-dasharray="5 4"':'')+' fill="'+c+'" fill-opacity="'+(isInitial?'.055':'.15')+'"/>';
     vals.forEach((v,i)=>{if(v==null)return;const [x,y]=xy(i,v*.88);rad+='<circle cx="'+x+'" cy="'+y+'" r="4.3" stroke="#fff" stroke-width="1.5" fill="'+c+'"/>'})
   };
   const baseline=idx!==0 && refs.some(r=>r.total);
   trace(picked,'#008373',false);if(baseline)trace(refs,'#b36a12',true);
   domains.forEach((d,i)=>{
     let x=[195,286,104][i],y=[16,158,158][i];
     rad+='<g '+tipAttr(d.name+'|Initial : '+pct(refs[i].pct)+'|'+brief[idx]+' : '+pct(picked[i].pct))+'><text class="radlabel" x="'+x+'" y="'+y+'" text-anchor="'+['middle','start','end'][i]+'">D'+(i+1)+' · '+pct(picked[i].pct)+'</text></g>';
   });
   content=rad+'</svg><div class="radFoot">'+(baseline?'<span><i class="dashed"></i>Initial</span>':'')+'<span><i class="solid"></i>'+current+'</span></div>';
 }else{
   let pos=0,stops=[],list='';
   const fractions=picked.map(r=>values.got?1000*r.got/values.got:0);
   const parts=fractions.map(Math.floor);
   if(values.got)fractions.map((f,i)=>[i,f-parts[i]]).sort((a,b)=>b[1]-a[1]).slice(0,1000-parts.reduce((a,b)=>a+b,0)).forEach(([i])=>parts[i]++);
   domains.forEach((d,i)=>{
    const part=values.got?picked[i].got/values.got*100:0;
    stops.push(d.color+' '+pos+'% '+(pos+part)+'%');pos+=part;
    list+='<li style="--d:'+d.color+'"><span><i></i>D'+(i+1)+' · '+d.mini+'</span><b>'+(values.got?(parts[i]/10).toLocaleString('fr-FR')+' %':'—')+'</b><small>'+(picked[i].total?points(picked[i].got)+' points':'Non évalué')+'</small></li>'
   });
   content='<div class="pieview"><div class="pie" style="background:'+(values.got?'conic-gradient('+stops.join(',')+')':'#e5edef')+'"><div><strong>'+(values.total?points(values.got):'—')+'</strong>points</div></div><ul>'+list+'</ul></div><div class="radFoot">Points obtenus '+current+'</div>';
 }
 if(s.show==='radar'&&values.total&&picked.some(r=>!r.total)){
   content='<div class="partial">'+picked.map((r,i)=>detailBlock('D'+(i+1)+' · '+domains[i].mini,r,domains[i].color)).join('')+'<p class="caption">Radar disponible quand les trois domaines sont évalués.</p></div><div class="radFoot">'+current+'</div>';
 }
 if(s.show==='pie'&&values.total&&(
    Math.abs(values.got-picked.reduce((sum,r)=>sum+r.got,0))>0.001||
    Math.abs(values.total-picked.reduce((sum,r)=>sum+r.total,0))>0.001
 ))content='<div class="empty"><b>Répartition incomplète</b><span>Des points ne sont pas ventilés par domaine.</span></div><div class="radFoot">'+current+'</div>';
 if(!values.total)content='<div class="empty">'+icon('clock',30)+'<b>Aucune note publiée</b><span>'+(idx===3&&locked?'Accès restreint':brief[idx])+'</span></div><div class="radFoot">'+current+'</div>';
 return '<div class="pHead"><h2>'+(s.show==='pie'?'Répartition des points':'Profil par domaine')+'</h2>'+controls+'</div>'+content+
   (solo?'<div class="lineNote"><span>Une seule étape notée. Aucun écart calculé.</span>'+sameControl()+'</div>':'');
}
function topicPanel(){
 const set=who(), shown=s.show==='pie'?s.distribution:null;
 const step=[s.topicStage,shown,profileStage()].find(i=>s.graded.includes(i));
 const slots=stagesMap[step], counts=topicCounts(set,slots);
 const sections=domains.map(d=>{
   const items=activeTopics().filter(t=>t.d===d.id&&counts.has(t.key))
     .map(t=>({...t,row:result(set,t.key,slots),count:counts.get(t.key)}))
     .sort((a,b)=>a.row.pct-b.row.pct||a.name.localeCompare(b.name,'fr'));
   return {d,items};
 }).filter(section=>section.items.length);
 if(!sections.some(({d})=>d.id===s.topicDomain))s.topicDomain=-1;
 const stepFilter=s.graded.length>1?
   select('topicStage','Étape des sous-domaines',s.graded.map(i=>[i,stages[i]]),step,'small'):'<b>'+esc(stages[step])+'</b>';
 const domainFilter=sections.length>1?
   select('topicDomain','Filtrer les sous-domaines par domaine',[[-1,'Tous les domaines'],...sections.map(({d})=>[d.id,'D'+(d.id+1)+' · '+d.mini])],s.topicDomain,'small'):'';
 const selected=sections.filter(({d})=>s.topicDomain===-1||s.topicDomain===d.id);
 function row(t){
   const r=t.row;
   const count=t.count==null?'':' · '+t.count+' question'+(t.count>1?'s':'')+(group()?(t.count>1?' notées':' notée'):'');
   const n=group()?' · '+r.n+' stagiaire'+(r.n>1?'s':''):'';
   return '<button class="topicBar" data-action="topic" data-key="'+t.key+'" aria-haspopup="dialog">'+
    '<span>'+esc(t.name)+'</span><b>'+pct(r.pct)+'</b>'+
    '<span class="topicTrack" aria-hidden="true"><i style="width:'+Math.min(100,r.pct)+'%"></i></span>'+
    '<small>'+ratio(r)+' pts'+count+n+'</small></button>';
 }
 const panels=selected.map(({d,items})=>
    '<section class="topicGroup" style="--d:'+d.color+';--light:'+d.light+'"><h3><span class="tag">D'+(d.id+1)+'</span> '+
    esc(d.short)+'</h3>'+items.map(row).join('')+'</section>').join('');
 const empty='<p class="caption">Aucun détail par sous-domaine pour cette étape. La note globale reste inchangée.</p>';
 return '<section class="panel topicPanel"><div class="pHead"><h2>Résultats par sous-domaine</h2><div class="actions">'+stepFilter+domainFilter+'</div></div>'+
   '<p class="printStep">'+esc(stages[step])+'</p>'+
   (panels?'<div class="topicGrid" style="--columns:'+selected.length+'">'+panels+'</div>':empty)+'</section>';
}
function seriesPanel(){
 const rows=examSlots.flatMap(slot=>{
   const list=seriesResults(who(),slot);
   if(list.length<2)return [];
   return list.map(({title,score,retained})=>{
      const state=group()?retained+' / '+score.n:(retained?'Oui':'—');
      return '<tr><th scope="row">'+esc(title)+'</th><td>'+ratio(score)+'</td><td><b>'+pct(score.pct)+'</b></td><td>'+state+'</td></tr>';
   });
 });
 if(!rows.length)return '';
 return '<section class="panel examPanel seriesPanel"><div class="pHead"><h2>Examens par série</h2></div><div class="scroll"><table>'+
   '<thead><tr><th>Épreuve</th><th>Points</th><th>Score</th><th>'+(group()?'Notes retenues':'Au bilan')+'</th></tr></thead><tbody>'+rows.join('')+
   '</tbody></table></div><p class="caption">Dernière note par série. Le bilan ne retient qu’un QCM et un écrit par personne, sans additionner les séries.</p></section>';
}
function scoreCell(r,i,sub){
 if(!r.total)return '<td class="na"><span aria-label="Non évalué" title="Non évalué">—</span></td>';
 const text=s.unit==='pct'?pct(r.pct):ratio(r);
 return '<td><div class="score" '+tipAttr(stages[i]+'|'+pointText(r)+(group()?'|'+r.n+' stagiaire'+(r.n>1?'s':''):''))+'>'
 +'<span class="meter"><i style="width:'+r.pct+'%"></i></span><span>'+text+'</span></div></td>';
}
function tablePanel(){
 const expanded=s.expanded.size===3;
 let rows='';
 function row(d,t){
  const key=t?t.key:d.id,results=grades(who(),key),changeVal=change(who(),key,s.comparison);
  const label=t?'<button class="subName" data-action="topic" data-key="'+key+'">'+esc(t.name)+'</button>':
    '<button class="domainName" data-action="expand" data-key="'+d.id+'" aria-expanded="'+s.expanded.has(d.id)+'">'+icon(s.expanded.has(d.id)?'minus':'plus',17)+'<span class="tag">D'+(d.id+1)+'</span><span>'+d.name+'</span></button>';
  return '<tr class="'+(t?'sub':'domain')+'" style="--d:'+d.color+';--light:'+d.light+'"><th scope="row">'+label+'</th>'+results.map((r,i)=>scoreCell(r,i,!!t)).join('')+'<td '+(changeVal?tipAttr('Écart depuis le pré-assessment|'+pct(changeVal.pre.pct)+' à '+pct(changeVal.end.pct)+' · '+delta(changeVal)+'|'+changeVal.n+' parcours comparable'+(changeVal.n>1?'s':'')):'')+'>'+badge(changeVal)+'</td></tr>'
 }
 domains.forEach(d=>{
   rows+=row(d,null);
   if(s.expanded.has(d.id)){
      const children=activeTopics().filter(t=>t.d===d.id);
      rows+=children.length?children.map(t=>row(d,t)).join(''):'<tr class="sub"><td colspan="6" class="caption">Aucun détail disponible pour ce domaine.</td></tr>';
    }
 });
 const cmp=s.graded.includes(0)&&s.graded.length>1?select('comparison','Calculer l’écart depuis l’évaluation initiale vers',
   [[1,'Initial / Ateliers'],[2,'Initial / QCM'],[3,'Initial / Écrit']].filter(([i])=>s.graded.includes(i)),s.comparison,'small'):'indisponible';
 return '<section class="panel matrix"><div class="pHead"><h2>Domaines et sous-domaines</h2><div class="actions">'+switcher('unit',[['pct','%'],['points','Points']],s.unit)+'<button class="plain" data-action="expandAll">'+icon(expanded?'collapse':'expand',16)+(expanded?'Tout replier':'Tout déplier')+'</button></div></div>'+
 '<div class="scroll"><table class="grades"><thead><tr><th scope="col">Compétences</th>'+stages.map((name,i)=>'<th scope="col">'+(i===2?'QCM blanc':i===3?'Écrit blanc':name)+'</th>').join('')+'<th scope="col"><div class="diffLabel">Écart '+cmp+'</div></th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
 '<div class="matrixFoot"><span>— &nbsp; Non évalué ou résultat non publié.'+(group()&&!s.paired?' &nbsp; Écart calculé sur les seuls stagiaires évalués aux deux étapes.':'')+'</span><button class="textAction" data-action="method">'+icon('info',16)+'Méthode de calcul</button></div></section>'
}

// Only published attempts of a single modality can be compared. A change to
// either endpoint must not change the official attempt driving the overview.
function compareData(){
 if(group())return null;
 const person=who()[0], slots=examSlots.filter(slot=>hasChoice(person,slot));
 if(!slots.length)return null;
 const slot=slots.includes(s.compareSlot)?s.compareSlot:slots[0];
 const list=inSlot(person,slot).filter(published);
 const b=list.find(a=>a.id===s.to)||list.at(-1);
 const a=list.find(a=>a.id===s.from&&a!==b)||(list[0]===b?list[1]:list[0]);
 const rows=[null,...domains.map(d=>d.id)].map(scope=>{
   const outcomes=[a,b].map(attempt=>result([{selected:{[slot]:attempt}}],scope,[slot]));
   const diff=outcomes.every(r=>r.total)?{value:outcomes[1].pct-outcomes[0].pct}:null;
   const name=scope==null?'Score global':'D'+(scope+1)+' · '+domains[scope].name;
   return {name,outcomes,diff};
 });
 return {slot,slots,list,a,b,rows};
}
function comparison(){
 const data=compareData();
 if(!data)return '';
 const {slot,slots,list,a,b,rows}=data;
 const heading='<div class="pHead"><h2>Comparer deux tentatives</h2>'+
   (slots.length>1?switcher('compare',slots.map(i=>[i,units[i]]),slot):'<b>'+esc(units[slot])+'</b>')+'</div>';
 const selector=(key,caption,current)=>'<div><b>'+caption+'</b>'+select(key,caption,list.map((item,i)=>[item.id,(i+1)+' · '+attemptName(item)]),current.id,'attempt')+'</div>';
 const selectors='<div class="selections">'+selector('from','Tentative de référence',a)+selector('to','Tentative comparée',b)+'</div>';
 const cells=rows.map(({name,outcomes,diff})=>'<tr><th scope="row">'+esc(name)+'</th>'+
   outcomes.map(r=>'<td>'+pct(r.pct)+(r.total?' <small>'+ratio(r)+'</small>':'')+'</td>').join('')+'<td>'+badge(diff)+'</td></tr>').join('');
 return '<section class="panel matrix compare">'+heading+selectors+'<div class="scroll"><table><thead><tr><th>Compétences</th><th>Référence</th><th>Comparée</th><th>Écart</th></tr></thead><tbody>'+cells+'</tbody></table></div><p class="caption">Écart en points de pourcentage. Les sujets peuvent différer en difficulté. Le choix de comparaison ne modifie pas le bilan.</p></section>';
}
function insights(){
 const ranking=activeTopics().map(t=>({...t,row:result(who(),t.key,[5])}))
   .filter(t=>t.row.total&&t.row.total>=3*t.row.n)
   .sort((a,b)=>a.row.pct-b.row.pct||b.row.total-a.row.total);
 if(ranking.length<2||Math.round(ranking[0].row.pct)===Math.round(ranking.at(-1).row.pct))return '';
 const strongest=ranking.find(t=>t.row.pct===ranking.at(-1).row.pct);
 const item=(t,label,ico,kind)=>'<button data-action="topic" data-key="'+t.key+'" class="insight '+kind+'"><span class="ico">'+icon(ico,21)+'</span><span><span class="desc">'+label+' · QCM blanc · '+ratio(t.row)+' pts</span><strong>'+esc(t.name)+'</strong></span><b>'+pct(t.row.pct)+'</b></button>';
 return '<section class="insights">'+item(strongest,'Point fort','check','good')+item(ranking[0],'À approfondir','bulb','weak')+'</section>';
}
function exams(){
 const set=who(),rows=set.map(p=>{
   const scores=grades([p]);
   const id=group()?'<button class="person" data-action="person" data-key="'+p.id+'">'+esc(p.name)+'</button>':trainee()?'Mon parcours':esc(p.name);
   return '<tr><th scope="row">'+id+'</th>'+scores.map((r,i)=>{
     const slot=stagesMap[i][0];
     let caption=i===1?workshopCount(r.copies,1):r.total?ratio(r)+' pts':stateOf(p,slot);
     const extras=i===3?statusTag(p.selected[6]||scopedAttempts(p,6).at(-1)):'<span>'+caption+'</span>';
     return '<td><button class="scoreBtn" data-action="step" data-key="'+i+':'+p.id+'">'+(r.total?'<b>'+pct(r.pct)+'</b>':'')+extras+'</button></td>';
   }).join('')+'</tr>'
 }).join('');
 const caption=group()?'Choisis un stagiaire pour ouvrir son bilan ou un score pour consulter le détail.':'Choisis une étape pour consulter les résultats disponibles.';
 const body='<div class="scroll"><table class="tracker"><thead><tr><th>Parcours</th>'+stages.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody></table></div>';
 return '<section class="panel examPanel"><div class="pHead"><h2>'+(group()?'Résultats par stagiaire':'Résultats par étape')+'</h2></div>'+body+'<p class="caption">'+caption+'</p></section>'+
   historyPanel(set,6)+historyPanel(set,5)+workshopPanel(set);
}
function workshopPanel(set){
 if(!s.workshops.length)return '';
 const headers=s.workshops.map(i=>'<th>'+esc(units[i])+'</th>').join('');
 const body=set.map(p=>{
   const name=group()?esc(p.name):'Mon parcours';
   return '<tr><th scope="row">'+name+'</th>'+s.workshops.map(slot=>{
     const mark=result([p],null,[slot]);
     const saved=inSlot(p,slot).some(a=>a.state==='draft');
     const draft=saved?'<small>Brouillon enregistré</small>':'';
     return '<td>'+(mark.total?'<b>'+pct(mark.pct)+'</b>':saved?'':'—')+draft+'</td>';
   }).join('')+'</tr>';
 }).join('');
 return '<section class="panel examPanel"><div class="pHead"><h2>Ateliers sélectionnés</h2></div><div class="scroll"><table class="history workshops"><thead><tr><th>Parcours</th>'+headers+'</tr></thead><tbody>'+body+'</tbody></table></div><p class="caption">Un brouillon enregistré ne modifie pas une note déjà obtenue. Le tiret indique qu’aucun résultat ni brouillon n’est disponible.</p></section>';

}
function historyPanel(set,slot){
 const entries=set.flatMap(p=>scopedAttempts(p,slot).map(a=>({a,p})));
 const content=entries.length?'<div class="scroll"><table class="history"><thead><tr>'+(group()?'<th>Stagiaire</th>':'')+
   '<th>Épreuve</th><th>Date</th><th>État</th><th>Note</th></tr></thead><tbody>'+entries.map(({p,a})=>{
     const mark=published(a)?ratio({got:a.score,total:a.max}):'—';
     const status=p.selected[slot]===a?'<small>Dans le bilan</small>':'';
     return '<tr>'+(group()?'<th scope="row">'+esc(p.name)+'</th>':'')+'<td>'+esc(a.title)+'</td><td>'+esc(dateText(a)||'—')+'</td><td>'+statusTag(a,slot)+'</td><td>'+mark+status+'</td></tr>';
   }).join('')+'</tbody></table></div>':'<p class="caption">'+(slot===6&&locked?'Aucune copie accessible pour cette sélection.':'Aucune tentative disponible pour cette sélection.')+'</p>';
 const hint=slot===6?'Seules les notes validées et publiées participent au bilan.':'Une seule tentative terminée par stagiaire est retenue pour le bilan.';
 return '<section class="panel examPanel"><div class="pHead"><h2>'+(slot===6?'Examens blancs écrits':'Examens blancs QCM')+'</h2></div>'+content+(entries.length?'<p class="caption">'+hint+'</p>':'')+'</section>';
}
function modal(title,body,kicker='Formation CDPO'){
 const m=$('#modal');
 m.innerHTML='<div class="modalTop"><div><div class="kicker">'+esc(kicker)+'</div><h2 id="modalTitle">'+esc(title)+'</h2></div><button class="x" data-action="close" aria-label="Fermer">'+icon('close',22)+'</button></div><div class="modalBody">'+body+'</div>';
 hideTip();
 const anchor=document.activeElement?.getBoundingClientRect().top||0;
 if(!m.open)m.showModal();
 m.style.top=Math.max(8,Math.min(innerHeight-m.offsetHeight-8,anchor-135))+'px';
 m.scrollTop=0;
 m.querySelector('.x').scrollIntoView({block:'nearest'});
}
function detailBlock(label,r,color='#008373'){
 return '<div class="detailRow"><span>'+esc(label)+'</span><b>'+pct(r.pct)+'</b><small>'+(r.total?ratio(r)+' pts':'Non évalué')+'</small><div class="thin"><i style="width:'+(r.pct||0)+'%;background:'+color+'"></i></div></div>'
}
function detailStep(key){
 const [step,id]=key.split(':').map(Number),set=id==null?who():who().filter(p=>p.id===id);
 if(!set.length)return;
 const g=grades(set)[step];
 let b=g.total?'<div class="largeStat">'+pct(g.pct)+'<small>'+ratio(g)+' points'+(set.length>1?' · '+g.n+' stagiaire'+(g.n>1?'s':''):'')+'</small></div>':'<p>Aucun résultat disponible pour cette étape.</p>';
 if(set.length===1&&step!==1){
   const slot=stagesMap[step][0],p=set[0],a=p.selected[slot]||scopedAttempts(p,slot).at(-1);
   b+='<p>'+statusTag(a,slot)+'</p>'+(a?'<p>'+esc(attemptName(a))+'</p>':'');
 }
 if(step===3)b+='<p>Seules les notes validées et publiées sont prises en compte.</p>';
 if(g.total){
   const scores=domains.map(d=>grades(set,d.id)[step]);
   b+='<h3>Résultats par domaine</h3>'+domains.map(d=>detailBlock('D'+(d.id+1)+' · '+d.name,scores[d.id],d.color)).join('');
   if(Math.abs(scores.reduce((sum,r)=>sum+r.total,0)-g.total)>0.001)b+='<p>Le total officiel comprend des points non ventilés par domaine.</p>';
 }
 if(step===1&&s.workshops.length)b+='<h3>Ateliers sélectionnés</h3>'+s.workshops.map(u=>detailBlock(units[u],result(set,null,[u]))).join('');
 if(step===3&&set.length>1)b+='<h3>État des copies</h3>'+set.map(p=>'<div class="statusline"><span>'+esc(p.name)+'</span>'+statusTag(p.selected[6]||scopedAttempts(p,6).at(-1))+'</div>').join('');
 if(step===0)b+='<p>Le pré-assessment sert de référence pour mesurer la progression. Il ne constitue pas une note finale.</p>';
 if(step>0){
   const c=change(set,null,step);
   if(c)b+='<div class="takeaway">'+badge(c)+'<span>Depuis le pré-assessment'+(trainee()?'':', pour '+(c.n===1?'un stagiaire':c.n+' stagiaires évalués aux deux étapes'))+'.</span></div>';
 }
 modal(stages[step],b,set.length===1?set[0].name:'Groupe');
}
const exercises = new Map([
 [
  "principes rgpd",
  "Sur un formulaire d’adhésion, relie chaque champ à un usage et justifie les données que tu proposes de retirer."
 ],
 [
  "droits des personnes",
  "Simule une demande d’accès : prépare la réponse et détaille les vérifications à faire avant l’envoi."
 ],
 [
  "bases juridiques",
  "Compare deux usages d’une même adresse électronique : confirmer une commande et envoyer une offre. Justifie la base retenue pour chacun."
 ],
 [
  "données personnelles",
  "À partir d’un fichier de matricules, cherche quelles informations supplémentaires permettraient de retrouver une personne."
 ],
 [
  "champ d’application",
  "Compare les activités de deux services établis hors de l’Union européenne et repère les faits utiles pour déterminer si le RGPD s’applique."
 ],
 [
  "catégories particulières",
  "Relis un questionnaire de santé et identifie les données qui appellent des précautions particulières. Explique pourquoi."
 ],
 [
  "transferts internationaux",
  "Dessine les flux de données chez un hébergeur international et liste les garanties à examiner pour chaque destination."
 ],
 [
  "transparence",
  "Réécris une notice de collecte pour que le lecteur comprenne les usages prévus et les moyens d’exercer ses droits."
 ],
 [
  "données pénales",
  "Classe les informations demandées à un candidat à l’embauche et justifie les vérifications liées aux antécédents judiciaires."
 ],
 [
  "cookies et traceurs",
  "Examine une bannière de cookies. Compare les parcours d’acceptation, de refus et de retrait."
 ],
 [
  "appels téléphoniques",
  "Pour un centre d’appels, distingue les objectifs d’enregistrement, les personnes habilitées et les durées à proposer."
 ],
 [
  "principe de responsabilité",
  "Choisis une décision de conformité et retrouve les pièces permettant d’expliquer le choix et de prouver sa mise en œuvre."
 ],
 [
  "analyse d’impact (aipd)",
  "À partir d’un projet de notation automatisée, distingue les risques pour les personnes, les garanties proposées et les risques qui subsistent."
 ],
 [
  "fonction du dpo",
  "Face à un projet controversé, rédige séparément le conseil du DPO et la décision attendue du métier."
 ],
 [
  "violations de données",
  "Pour un courriel envoyé au mauvais destinataire, distingue les faits à vérifier, les mesures immédiates et les décisions à tracer."
 ],
 [
  "acteurs du rgpd",
  "Dans une relation client–prestataire, recherche qui choisit les finalités et les moyens du traitement. Argumente ta qualification."
 ],
 [
  "sous-traitance",
  "Relis un contrat d’hébergement et repère comment sont traités les sous-traitants ultérieurs, les incidents et la fin du contrat."
 ],
 [
  "gestion des risques",
  "Construis un scénario de risque en reliant la cause, l’événement redouté et ses conséquences pour une personne."
 ],
 [
  "prestataires",
  "Compare les garanties annoncées par deux prestataires. Pour chaque engagement, demande un justificatif récent."
 ],
 [
  "registre et gouvernance",
  "Mets à jour une fiche de registre après un changement de logiciel puis précise qui vérifiera la mise à jour."
 ],
 [
  "continuité et résilience",
  "En cas d’indisponibilité d’un service, propose une solution de repli, un délai cible et un test de reprise."
 ],
 [
  "sécurité technique",
  "Pour une application RH, compare les protections contre un accès indu et celles qui permettent de détecter cet accès."
 ],
 [
  "audit de conformité",
  "Choisis une règle de conservation et prépare un test sur échantillon pour vérifier son application."
 ],
 [
  "indicateurs et surveillance",
  "Définis un indicateur sur les demandes de droits : formule, source de données, fréquence et seuil d’alerte."
 ],
 [
  "protection dès la conception",
  "Compare deux réglages par défaut d’une application. Explique ce qui change pour les utilisateurs et pour l’équipe projet."
 ],
 [
  "pseudonymisation et sécurité",
  "Dessine le circuit d’un identifiant pseudonymisé et précise qui pourrait le relier à l’identité d’origine."
 ],
 [
  "gestion des risques de sécurité",
  "À partir d’un accès non autorisé, formule le risque pour les personnes. Propose un contrôle et la preuve de son efficacité."
 ],
 [
  "amélioration continue",
  "Transforme un écart d’audit en action avec responsable, échéance et critère de clôture vérifiable."
 ],
 [
  "sensibilisation",
  "Conçois une mise en situation de cinq minutes puis un contrôle pour mesurer l’évolution des pratiques."
 ]
]);
function detailTopic(key){
 const t=topics.find(x=>x.key===key),domain=domains[t.d],r=grades(who(),key),c=change(who(),key,s.comparison);
 let html=r.map((v,i)=>detailBlock(stages[i],v,domain.color)).join('');
 if(c)html+='<div class="takeaway">'+badge(c)+' <span>Écart entre le pré-assessment et '+['','les ateliers','le QCM blanc','l’écrit blanc'][s.comparison]+(trainee()?'':' pour '+c.n+' stagiaire'+(c.n>1?'s':''))+'.</span></div>';
 const learned=s.workshops.filter(i=>result(who(),key,[i]).total);
 if(learned.length)html+='<h3>Ateliers associés</h3>'+learned.map(u=>detailBlock(units[u],result(who(),key,[u]),domain.color)).join('');
 if(r[2].total&&r[2].total<3*r[2].n)html+='<p>Ce thème est peu représenté dans le QCM. Le score seul ne permet pas de conclure à la maîtrise de cette compétence.</p>';
 const exercise=exercises.get(t.name.toLocaleLowerCase('fr'));
 if(exercise)html+='<h3>Piste de travail</h3><p>'+esc(exercise)+'</p>';
 else if(r[2].total&&r[2].got<r[2].total)html+='<h3>Piste de travail</h3><p>Reprendre les réponses incorrectes sur ce thème dans la restitution du QCM et expliquer chaque choix à partir du corrigé.</p>';
 modal(t.name,html,'D'+(t.d+1)+' · '+domain.name);
}
function method(){
 modal('Comment lire les résultats ?',[
 ['Scores','Pour chaque étape, le score est le rapport entre les points obtenus et les points possibles. Une tentative manquante ou un écrit non publié ne vaut pas zéro. Une note officielle peut inclure des points sans domaine ou sous-domaine identifié. Les intitulés dont l’équivalence n’est pas établie restent distincts.'],
 ['Tentatives','Pour un écrit publié, la date affichée est celle de la publication ; pour une copie remise, celle de la remise ; pour un brouillon, celle du début. Par défaut : premier pré-assessment terminé, dernier atelier terminé de chaque journée, dernier QCM terminé et dernière note écrite publiée. Les filtres permettent de choisir une autre tentative sans modifier les résultats enregistrés.'],
 ['Progression','L’écart en points de pourcentage compare le pré-assessment et l’étape choisie pour les mêmes stagiaires évalués aux deux étapes, avant arrondi. Les exercices et leur difficulté diffèrent.'],
 ['Ateliers','Seuls les ateliers terminés sont inclus. P20 et P20+ sont deux ateliers distincts.'],
 ['Comparabilité',(group()?'« Même effectif » retient les personnes qui ont une note à chaque étape et à chaque atelier inclus dans la sélection. ':'')+'Le tracé en pointillés distingue l’écrit du QCM. Une absence de résultat interrompt la courbe.'],
 ['Pistes de travail','Les points forts et les thèmes à approfondir correspondent aux meilleurs et moins bons taux parmi les sous-domaines évalués sur au moins trois points par personne en moyenne au QCM. Ils servent de repères de révision.'],
 ['Graphiques','Le radar compare des taux de réussite. Le camembert répartit les points obtenus entre les trois domaines. Les tirets signalent une absence de résultat.']
 ].map(([h,p])=>'<h3>'+h+'</h3><p>'+p+'</p>').join(''),'Méthode de calcul');
}

function exportModal(){
 const heading=esc(title())+' · '+esc(group()?who().length+' stagiaire(s)':people[s.p].name)+'<br>'+esc(period);
 const print='<button class="exportOption" data-action="print">'+icon('print',23)+'<span><b>Imprimer ou enregistrer en PDF</b><small>Vue actuelle, graphiques et lignes dépliées</small></span></button>';
 const download='<button class="exportOption" data-action="csv">'+icon('table',23)+'<span><b>Télécharger le tableau CSV</b><small>'+(s.view==='overview'?'Tous les domaines et sous-domaines':'Suivi des épreuves affichées')+'</small></span></button>';
 modal('Exporter le bilan','<p>'+heading+'</p>'+print+download);
}
// Protect against spreadsheet formulas, even after leading whitespace and control characters.
function csvCell(value){
 let v=typeof value==='number'?String(value).replace('.',','):String(value??'');
 if(typeof value==='string'&&(/^\s*[=+@\-＝＋＠－]/u.test(v.replace(/[\p{Cf}\p{Cc}]/gu,''))||/^[\r\n\t]/.test(v)))v="'"+v;
 return '"'+v.replace(/[\r\n\u0000]/g,' ').replaceAll('"','""')+'"';
}
function exportRows(){
 const set=who();
 const rows=[['QA Services · CDPO',period,group()?set.length+' stagiaire(s)':set[0].name]];
 const values=r=>[r.total?r.got:'',r.total||'',r.total?pct(r.pct):'',r.n];
 if(locked)rows.push(['Accès aux écrits limité aux épreuves déverrouillées']);
 if(s.view==='overview'){
   if(!group())set[0].selected.forEach((a,i)=>{if(a)rows.push([units[i],a.title,dateText(a)])});
   else examSlots.forEach(slot=>rows.push([units[slot],s.series[slot][s.picks[slot]]?.[1]||'Dernière note par stagiaire']));
   rows.push(['Domaine','Sous-domaine',...stages.flatMap(t=>['Points '+t,'Barème '+t,'Score '+t,'Effectif '+t]),'Écart initial / '+finalName()+' (points)','Parcours comparables']);
   function output(name,sub,scope){
      let c=change(set,scope,s.comparison);
      rows.push([name,sub,...grades(set,scope).flatMap(values),c?Math.round(c.value):'',c?.n||'']);
   }
   output('Global','',null);
   domains.forEach(d=>{output(d.name,'',d.id);activeTopics().filter(t=>t.d===d.id).forEach(t=>output(d.name,t.name,t.key))});
   const comp=compareData();
   if(comp){
     rows.push([],['Comparaison',attemptName(comp.a),attemptName(comp.b),'Écart (points)']);
     comp.rows.forEach(r=>rows.push([r.name,...r.outcomes.map(v=>pct(v.pct)),r.diff?Math.round(r.diff.value):'']));
   }
 }else{
   const slots=stagesMap.flat().filter(i=>s.slots.has(i));
   rows.push(['Parcours',...slots.map(i=>units[i]),'Écrit · état']);
   set.forEach(p=>rows.push([p.name,...slots.map(i=>ratio(result([p],null,[i]))),stateOf(p)]));
   rows.push([],['Parcours','Épreuve','Date','État','Score','Barème','Dans le bilan']);
   set.forEach(p=>units.forEach((unit,slot)=>scopedAttempts(p,slot).forEach(a=>
     rows.push([p.name,a.title,dateText(a),stateLabel(a,slot),a.score,a.max,p.selected[slot]===a?'Oui':'Non'])
   )));
 }
 return rows;
}
function csv(){
 const data='\ufeff'+exportRows().map(row=>row.map(csvCell).join(';')).join('\r\n');
 const dl=document.createElement('a');
 dl.download='QA_CDPO_'+s.view+'_'+(group()?'groupe':'individuel')+'.csv';
 dl.href=URL.createObjectURL(new Blob([data],{type:'text/csv;charset=utf-8'}));
 document.body.append(dl);dl.click();dl.remove();
 setTimeout(()=>URL.revokeObjectURL(dl.href),1400);$('#modal').close();
}
function reset(){
 s.paired=false;s.focus=-1;s.expanded.clear();s.picks={};
 s.topicDomain=-1;s.topicStage=null;
 s.compareSlot=s.from=s.to=null;
}
function restoreFocus(el){
 const at=el.dataset;let target=at.pick?'[data-pick="'+at.pick+'"]':at.action?'[data-action="'+at.action+'"]'+(at.key!=null?'[data-key="'+at.key+'"]':''):'#same';$(target)?.focus({preventScroll:true});
}
document.addEventListener('click',e=>{
 const el=e.target.closest('button[data-action]');
 if(e.target===$('#modal')){let b=e.target.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)e.target.close()}
 if(!el||!s)return;
 const {action:a,key:k}=el.dataset;
 switch(a){
   case 'close':return $('#modal').close();
   case 'export':return exportModal();
   case 'print':$('#modal').close();window.print();return;
   case 'csv':return csv();
   case 'method':return method();
   case 'step':return detailStep(k);
   case 'topic':return detailTopic(k);
   case 'person':if(trainee())return;s.p=+k;s.view='overview';reset();break;
   case 'view':s.view=k;break;
   case 'compare':s.compareSlot=+k;s.from=s.to=null;break;
   case 'unpair':s.paired=false;break;
   case 'mode':s.mode=k;s.focus=-1;break;
   case 'show':s.show=k;s.topicStage=null;break;
   case 'focus':s.focus=s.focus===+k?-1:+k;break;
   case 'expandAll':s.expanded=s.expanded.size===3?new Set():new Set([0,1,2]);break;
   case 'expand':if(s.expanded.has(+k))s.expanded.delete(+k);else s.expanded.add(+k);break;
 }
 render();restoreFocus(el);
 if(['person','view'].includes(a))$('#top').scrollIntoView({block:'nearest'});
});
document.addEventListener('change',e=>{
 if(!s)return;
 const el=e.target,k=el.dataset.pick;
 if(el.id==='same')s.paired=el.checked;
 else if(k==='person'&&!trainee()){s.p=+el.value;reset()}
 else if(k==='comparison'){s.comparison=+el.value;s.topicStage=null}
 else if(k==='distribution'){s.distribution=+el.value;s.topicStage=null}
 else if(k==='topicDomain')s.topicDomain=+el.value;
 else if(k==='topicStage')s.topicStage=+el.value;
 else if(/^pick[0-8]$/.test(k)){
   s.picks[+k.slice(4)]=+el.value;
 }else if(k==='from'||k==='to'){
   const data=compareData();
   s.from=data.a.id;s.to=data.b.id;
   const other=k==='from'?'to':'from',id=+el.value;
   if(s[other]===id)s[other]=s[k];
   s[k]=id;
 }else return;
 render();restoreFocus(el);
});

function hideTip(){$('#tip').hidden=true}
function tooltip(e){
 const el=e.target.closest('[data-tip]');if(!el)return hideTip();
 const tip=$('#tip');tip.replaceChildren();
 el.dataset.tip.split('|').forEach((l,i)=>{const a=document.createElement(i?'span':'b');a.textContent=l;tip.append(a)});
 tip.hidden=false;
 const r=el.getBoundingClientRect(),width=tip.offsetWidth,h=tip.offsetHeight;
 tip.style.left=Math.max(8,Math.min(innerWidth-width-8,r.left+(r.width-width)/2))+'px';
 tip.style.top=Math.max(4,r.top>h+10?r.top-h-8:Math.min(innerHeight-h-4,r.bottom+6))+'px';
}
document.addEventListener('pointerover',tooltip);document.addEventListener('focusin',tooltip);
document.addEventListener('focusout',hideTip);document.addEventListener('pointerout',e=>{if(!e.relatedTarget)hideTip()});
document.addEventListener('scroll',hideTip,true);
document.addEventListener('keydown',e=>{if(e.key==='Escape')hideTip()});
matchMedia('(max-width:579px)').addEventListener('change',render);

// The widget only notifies readiness and height. Filters, charts and
// downloads stay in memory; no app reruns, URLs, telemetry or local storage.
function post(type,data){
 const target=!hostOrigin||hostOrigin==='null'?'*':hostOrigin;
 window.parent.postMessage({isStreamlitMessage:true,type,...data},target);
}
function receive(payload){
 const revision=JSON.stringify(payload)??'';
 if(revision===previous)return;
 if($('#modal').open)$('#modal').close();
 $('#modal').replaceChildren();hideTip();$('#tip').replaceChildren();
 previous=revision;
 ({people,topics}=prepare(payload));
 s=null;
 document.body.hidden=false;
 if(!people.length){
   $('#top').replaceChildren();$('#footer').replaceChildren();
   $('#main').innerHTML='<div class="panel empty">Aucun parcours disponible pour cette sélection.</div>';
   return;
 }
 period=typeof payload.cohort==='string'&&payload.cohort?payload.cohort:'CDPO';
 locked=payload.role==='trainer'&&payload.writtenLocked===true;
 s={role:payload.role,p:payload.role==='learner'?0:-1,view:'overview',mode:'domain',show:'radar',comparison:2,unit:'pct',expanded:new Set()};
 reset();render();
}
window.addEventListener('message',e=>{
 if(e.source!==window.parent||e.data?.type!=='streamlit:render'||(hostOrigin&&e.origin!==hostOrigin))return;
 hostOrigin=e.origin;
 receive(e.data.args?.payload);
});
new ResizeObserver(()=>{
 if(!document.body.hidden)post('streamlit:setFrameHeight',{height:Math.ceil(document.body.getBoundingClientRect().height)+2});
}).observe(document.body);
post('streamlit:componentReady',{apiVersion:1});
