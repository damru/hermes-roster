const fs=require('fs'),vm=require('vm'),cp=require('child_process');
const html=fs.readFileSync(__dirname+'/../src/hermes_roster/roster.html','utf8');
const src=html.slice(html.lastIndexOf('<script>')+8,html.lastIndexOf('</script>'));
const els=new Map();
const mk=k=>{ if(els.has(k)) return els.get(k); const st={value:'',textContent:'',dataset:{},style:{},classList:{toggle(){},add(){},remove(){}}};
  const p=new Proxy(function(){},{get:(t,pr)=>pr in st?st[pr]:(pr===Symbol.toPrimitive?()=>'':(pr==='querySelectorAll'?()=>[]:(...a)=>p)),set:(t,pr,v)=>{st[pr]=v;return true},apply:()=>p});
  els.set(k,p); return p; };
const doc={querySelector:s=>mk(s),querySelectorAll:()=>[],createElement:()=>mk('x'+Math.random()),createElementNS:()=>mk('y'),addEventListener(){},activeElement:null,documentElement:{},body:{insertAdjacentHTML(p,h){console.log('BODY:',h.slice(0,200))}}};
let calls=0;
const fetchStub=async(path,o)=>{ calls++; const r=JSON.parse(cp.execFileSync('python',['-X','utf8',__dirname+'/api_stdio.py'],{input:JSON.stringify({method:o.method,path,body:o.body?JSON.parse(o.body):null}),encoding:'utf8'}));
  return {ok:r.status<400,status:r.status,json:async()=>JSON.parse(r.body)}; };
const ctx={document:doc,window:{},fetch:fetchStub,getComputedStyle:()=>({getPropertyValue:()=>''}),matchMedia:()=>({matches:false}),setTimeout,clearTimeout,navigator:{},URL,Blob,console,addEventListener(){},Intl};
ctx.window=ctx; vm.createContext(ctx);
vm.runInContext(src+`
;globalThis.T={idle:async()=>{for(let i=0;i<200;i++){ if(!inflight&&!dirty&&SNAP) return; await new Promise(r=>setTimeout(r,50)); }},
 snap:()=>SNAP, st:()=>({PR,EDIT,SEPV,AUXL,ALIASL,HASFREE,PROVS,CUSTOM,PERSL,order:ORDER.join()}),
 slide:(i,v)=>applyW(setAxis(getW(EDIT.k,EDIT.id),i,v),i), imp:t=>importText(t), msg:()=>$('#cfgmsg').textContent,
 addAlias:(n,f)=>{$('#alname').value=n;$('#alfloor').value=f;$('#aladd').onsubmit({preventDefault(){}});return $('#almsg').textContent},
 addAux:n=>{$('#auxname').value=n;$('#auxadd').onsubmit({preventDefault(){}});return $('#auxmsg').textContent},
 addPer:k=>{$('#pernew').value=k;$('#peraddbtn').onclick();return $('#permsg').textContent}, setEdit:(k,id)=>{EDIT={k,id};renderAll()}};`,ctx);
const T=ctx.T;
(async()=>{
  await T.idle(); let s=T.snap(); console.log('msg after init:',JSON.stringify(T.msg()));
  console.log('init order',s.order.join(),'| profils',Object.keys(s.profiles).length,'| aux',Object.keys(s.aux).length,'| models',s.models.length,'| qpr',s.qpr.length);
  console.log('ada',Object.entries(s.profiles.ada).map(([t,x])=>t+':'+(x&&s.models[x.mi].name)).join(' '));
  T.slide(3,0.5); T.slide(3,0.6); await T.idle(); s=T.snap();
  console.log('slide: custom',Object.keys(T.st().CUSTOM),'| config.profiles',Object.keys(s.config.profiles),'| w',s.config.profiles.default&&s.config.profiles.default.weights.join(','));
  console.log('alias add:',JSON.stringify(T.addAlias('tiny','30')),'|'); await T.idle(); console.log('order',T.snap().order.join(),'| cfg',Object.keys(T.snap().config.aliases).join());
  console.log('alias dup floor:',T.addAlias('x2','30'));
  console.log('aux add:',JSON.stringify(T.addAux('zz_new')),'|'); await T.idle(); console.log('aux',Object.keys(T.snap().aux).length,'edit',JSON.stringify(T.st().EDIT));
  await T.imp(JSON.stringify({version:1,aliases:{only:{floor:30}},profiles:{ada:{weights:[.5,.2,.1,.2]}}})); await T.idle(); console.log('import v1:',T.msg(),'| order',T.snap().order.join(),'| ada w',T.snap().config.profiles.ada.weights.join(','));
  await T.imp(JSON.stringify({version:2,aliases:{a:{floor:20},b:{floor:20}}})); console.log('dup import:',T.msg());
  await T.imp(JSON.stringify({version:2,providers:['nous','openrouter']})); await T.idle(); console.log('providers:',T.st().PROVS.join(),'models',T.snap().models.length,'n',T.snap().meta.n_scored);
  T.setEdit('a','vision'); await T.idle(); console.log('edit aux vision default:',JSON.stringify(T.snap().edit.default&&T.snap().models[T.snap().edit.default.mi].name),'lam',T.snap().edit.lam_default.toFixed(2));
  console.log('per add:',JSON.stringify(T.addPer('team.review')),'|'); await T.idle(); console.log('per',JSON.stringify(T.st().PERSL),'cfg',JSON.stringify(T.snap().config.staff),'elected',JSON.stringify(T.snap().staff['team.review']&&T.snap().models[T.snap().staff['team.review'].mi].name),'edit',JSON.stringify(T.st().EDIT));
  console.log('per bad:',T.addPer('a..b'),'| per conflict:',T.addPer('team'),'| per model warn:',T.addPer('model'));
  await T.idle(); console.log('per final',JSON.stringify(T.st().PERSL));
  console.log('api calls',calls);
})().catch(e=>{console.log('ERR',e);process.exit(1)});
