"use strict";
// node tests/test_dashboard.js — aucun serveur ni paquet supplémentaire.
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const widget=path.join(__dirname,"..","utils","progress_widget");
const nodes={}, none=()=>{};
const target=id=>nodes[id]??={replaceChildren:none,scrollIntoView:none,focus:none};
const ctx=vm.createContext({
 document:{querySelector:target,addEventListener:none,body:{}},
 window:{parent:{postMessage:none},addEventListener:none},
 ResizeObserver:class {observe(){}},matchMedia:()=>({addEventListener:none}),innerWidth:1280
});
for(const file of ["model.js","app.js"])vm.runInContext(fs.readFileSync(path.join(widget,file),"utf8"),ctx);
const call=code=>vm.runInContext(code,ctx);
const make=(stage,unit,score,max=10,count=2)=>({
 stage,unit,title:unit,state:"published",score,max,
 details:[{d:0,topic:"<img src=quiz>",got:score,total:max,count}]
});
const a=[make(0,"initial",2),...[1,2,3,4].map(i=>make(1,"J"+i,i)),
 make(2,"QCM-3",5),make(3,"écrit",6),make(1,"P20",7),make(1,"P20+",8)];
const show=(attempts,role="learner",others=[])=>{
 ctx.payload={role,people:[{name:"A",attempts},...others]};
 return call("receive(payload); document.querySelector('#main').innerHTML");
};
for(let mask=0;mask<512;mask++){
 const chosen=a.filter((_,slot)=>mask&(1<<slot));
 const html=show(chosen);
 const expected=chosen.reduce((acc,r)=>acc+r.score,0);
 assert.equal(call("grades(who()).reduce((sum,r)=>sum+r.got,0)"),expected);
 assert.equal(call("grades(who()).reduce((sum,r)=>sum+r.total,0)"),10*chosen.length);
 assert.equal(call("s.workshops.length"),chosen.filter(r=>r.stage===1).length);
 assert.equal(html.includes("Résultats par sous-domaine"),!!mask);
 assert.ok(!html.includes("<img")&&!html.includes("NaN"));
 if(mask)assert.ok(html.indexOf("topicPanel")<html.indexOf("panel matrix"));
}
const attempts=[...a,make(0,"initial",9),make(1,"P20",0),make(2,"QCM-4",1),
 make(3,"écrit 2",3),{...make(3,"inédit",10),state:"submitted"},make(1,"P20X",9)];
const html=show(attempts);
assert.equal(call("grades(who())[0].got"),2);
assert.equal(call("grades(who())[1].got"),18);
assert.equal(call("grades(who())[2].got"),1);
assert.equal(call("grades(who())[3].got"),3);
assert.equal(call("seriesResults(who(),5).length"),2);
assert.equal(call("seriesResults(who(),6).length"),2);
assert.ok(html.includes("Examens par série"));
assert.equal(call("topicCounts(who(),stagesMap[1]).get('0-0')"),12);
call("s.picks[7]=7; render()");
assert.equal(call("grades(who())[1].got"),25);
assert.equal(call("grades(who())[2].got"),1);
assert.equal(call("s.workshops.length"),6);
show([make(1,"P20",0,10,null)]);
assert.equal(call("topicCounts(who(),stagesMap[1]).get('0-0')"),null);
assert.equal(call("grades(who())[1].pct"),0);
show([a[0],a[1]],"trainer",[{name:"B",attempts:[a[0]]}]);
call("s.paired=true;render()");
assert.equal(call("who().length"),1);
show(a,"learner",[{name:"B",attempts:a}]);
assert.equal(call("people.length"),0);
console.log("OK · 512 sélections et contrôles de reprise, profils, séries, effectifs et ventilation.");
