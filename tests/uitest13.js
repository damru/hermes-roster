const fs=require('fs'),vm=require('vm'),cp=require('child_process'),assert=require('assert');
const html=fs.readFileSync(__dirname+'/../src/hermes_roster/roster.html','utf8');
const src=html.slice(html.lastIndexOf('<script>')+8,html.lastIndexOf('</script>'));
const els=new Map();
const mk=k=>{ if(els.has(k)) return els.get(k); const st={value:'',textContent:'',dataset:{},style:{},classList:{toggle(){},add(){},remove(){}}};
  const p=new Proxy(function(){},{get:(t,pr)=>pr in st?st[pr]:(pr===Symbol.toPrimitive?()=>'':(pr==='querySelectorAll'?()=>[]:(...a)=>p)),set:(t,pr,v)=>{st[pr]=v;return true},apply:()=>p});
  els.set(k,p); return p; };
const doc={querySelector:s=>mk(s),querySelectorAll:()=>[],createElement:()=>mk('x'+Math.random()),createElementNS:()=>mk('y'),addEventListener(){},activeElement:null,documentElement:{},body:{insertAdjacentHTML(p,h){console.log('BODY:',h.slice(0,200))}}};
fs.rmSync(require('path').join(require('os').tmpdir(),'roster-test-weights.json'),{force:true});
let calls=0;
const api=cp.spawn('python',['-X','utf8',__dirname+'/api_stdio.py'],{stdio:['pipe','pipe','inherit']}), waiting=[];
require('readline').createInterface({input:api.stdout}).on('line',l=>waiting.shift()(JSON.parse(l)));
api.on('exit',code=>{ if(waiting.length){ console.error('api_stdio.py exited with '+code); process.exit(1); } });
const listeners=[], parent={postMessage:async m=>{ if(m.type!=='roster:call') return; calls++;
  const r=await new Promise(done=>{ waiting.push(done); api.stdin.write(JSON.stringify({method:m.method,path:m.path,body:m.body})+'\n'); });
  listeners.forEach(f=>f({source:parent,data:{type:'roster:reply',id:m.id,...r}})); }};
const ctx={document:doc,parent,getComputedStyle:()=>({getPropertyValue:()=>''}),matchMedia:()=>({matches:false}),setTimeout,clearTimeout,URL,Blob,console,addEventListener:(t,f)=>{ if(t==='message') listeners.push(f); },Intl};
ctx.window=ctx; vm.createContext(ctx);
vm.runInContext(src+`
;globalThis.T={idle:async()=>{for(let i=0;i<200;i++){ if(!inflight&&!dirty&&SNAP) return; await new Promise(r=>setTimeout(r,50)); }},
 snap:()=>SNAP, st:()=>({PR,EDIT,SEPV,AUXL,ALIASL,HASFREE,PROVS,CUSTOM,PERSL,order:ORDER.join()}),
 slide:(i,v)=>applyW(setAxis(getW(EDIT.k,EDIT.id),i,v),i), imp:t=>importText(t), msg:()=>$('#savest').textContent,
 addAlias:(n,f)=>{$('#alnew').value=n;$('#alfloor2').value=f;$('#aladdbtn').onclick();return $('#almsg').textContent},
 addAux:n=>{$('#auxnew').value=n;$('#auxaddbtn').onclick();return $('#auxmsg').textContent},
 addPer:k=>{$('#pernew').value=k;$('#peraddbtn').onclick();return $('#permsg').textContent}, setEdit:(k,id)=>{EDIT={k,id};renderAll()}};`,ctx);
const T=ctx.T;
(async()=>{
  await T.idle(); let s=T.snap();
  assert.ok(s,'no bundle received at init');
  assert.deepStrictEqual([...s.order],['balanced','small','medium','deep','frontier']);
  assert.ok(s.models.length>0); assert.strictEqual(s.qpr.length,s.models.length);

  T.slide(3,0.5); T.slide(3,0.6); await T.idle();
  assert.deepStrictEqual(Object.keys(T.st().CUSTOM),['p:default']);
  assert.strictEqual(T.snap().config.profiles.default.weights[3],0.6);

  assert.strictEqual(T.addAlias('tiny','30'),''); await T.idle();
  assert.ok(T.snap().order.includes('tiny')); assert.strictEqual(T.snap().config.aliases.tiny.floor,30);
  assert.match(T.addAlias('x2','30'),/already has this floor/);

  const aux=Object.keys(T.snap().aux).length;
  T.addAux('zz_new'); await T.idle();
  assert.strictEqual(Object.keys(T.snap().aux).length,aux+1);
  assert.deepStrictEqual({...T.st().EDIT},{k:'a',id:'zz_new'});

  await T.imp(JSON.stringify({version:1,aliases:{only:{floor:30}},profiles:{ada:{weights:[.5,.2,.1,.2]}}})); await T.idle();
  assert.deepStrictEqual([...T.snap().order],['only']);
  assert.deepStrictEqual([...T.snap().config.profiles.ada.weights],[.5,.2,0,.1,0,0,0,.2]);
  await T.imp(JSON.stringify({version:2,aliases:{a:{floor:20},b:{floor:20}}}));
  assert.match(T.msg(),/floor already taken/);
  await T.imp(JSON.stringify({version:2,providers:['nous','openrouter']})); await T.idle();
  assert.deepStrictEqual([...T.st().PROVS],['nous','openrouter']);
  assert.ok(new Set(T.snap().models.map(m=>m.src)).size===2);

  T.setEdit('a','vision'); await T.idle();
  assert.ok(T.snap().edit.default); assert.ok(T.snap().edit.lam_default>0);

  assert.strictEqual(T.addPer('team.review'),''); await T.idle();
  assert.deepStrictEqual([...T.st().PERSL],['team.review']);
  assert.ok(T.snap().staff['team.review']); assert.ok(T.snap().config.staff['team.review']);
  assert.match(T.addPer('a..b'),/Invalid key/); assert.match(T.addPer('team'),/conflicts/);
  assert.match(T.addPer('model'),/Default model/); await T.idle();
  assert.deepStrictEqual([...T.st().PERSL],['team.review','model']);
  console.log('ok page ('+calls+' api calls)'); api.stdin.end();
})().catch(e=>{console.error(e);process.exit(1)});
