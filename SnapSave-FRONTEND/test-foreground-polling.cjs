const assert=require('node:assert/strict'), vm=require('node:vm');
function harness(){
 let now=0,next=1,timers=new Map(),focused=true;
 const target=()=>{const listeners=new Map();return{addEventListener(k,fn){if(!listeners.has(k))listeners.set(k,new Set());listeners.get(k).add(fn)},removeEventListener(k,fn){listeners.get(k)?.delete(fn)},emit(k){listeners.get(k)?.forEach(fn=>fn({type:k}));},count(){return [...listeners.values()].reduce((a,s)=>a+s.size,0)}}};
 const document={...target(),hidden:false,hasFocus:()=>focused},window=target();
 const c=vm.createContext({document,window,Date:{now:()=>now},setTimeout(fn,delay){const id=next++;timers.set(id,{fn,at:now+delay});return id},clearTimeout(id){timers.delete(id)},console,DOMException,Intl});
 async function tick(ms){let end=now+ms;while(true){let due=[...timers].filter(([id,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];if(!due)break;now=due[1].at;timers.delete(due[0]);due[1].fn();for(let i=0;i<12;i++)await Promise.resolve();}now=end;}
 const hide=()=>{document.hidden=true;document.emit('visibilitychange')};const show=()=>{document.hidden=false;document.emit('visibilitychange')};const blur=()=>{focused=false;window.emit('blur')};const focus=()=>{focused=true;window.emit('focus')};
 return {c,document,window,hide,show,blur,focus,tick,pending:()=>timers.size,advance:ms=>{now+=ms}};
}
async function testSnap(source){
 const h=harness();vm.runInContext(source.slice(source.indexOf('// Only poll'),source.indexOf('function showAlert')),h.c);
 let calls=0, finish, held=false;h.c.callback=async guard=>{calls++;if(held){await new Promise(r=>finish=r);assert.equal(typeof guard(),'boolean')}};
 const stop=vm.runInContext('singleFlightPolling(callback,1000)',h.c);
 await h.tick(1000);assert.equal(calls,1);h.hide();assert.equal(h.pending(),0);await h.tick(30000);assert.equal(calls,1);
 h.show();h.focus();await h.tick(0);assert.equal(calls,2);h.blur();await h.tick(20000);assert.equal(calls,2);h.focus();await h.tick(0);assert.equal(calls,3);
 // idle expiry, no work until a real interaction.
 await h.tick(61000);const before=calls;assert.equal(h.pending(),0);await h.tick(10000);assert.equal(calls,before);h.document.emit('keydown');await h.tick(0);assert.equal(calls,before+1);
 // An in-flight request is not duplicated when several wake events arrive.
 held=true;await h.tick(1000);const inflight=calls;h.hide();h.show();h.focus();h.document.emit('pointerdown');assert.equal(calls,inflight);held=false;finish();for(let i=0;i<12;i++)await Promise.resolve();await h.tick(0);assert.equal(calls,inflight+1);
 stop();assert.equal(h.pending(),0);assert.equal(h.document.count()+h.window.count(),0);h.document.emit('keydown');await h.tick(10000);assert.equal(calls,inflight+1);
 console.log('PASS SnapSave polling: visible focus, hidden/blur/idle pause, transition wake dedupe, in-flight single-flight, cleanup');
}

const fs=require('node:fs');
testSnap(fs.readFileSync(__dirname+'/common.js','utf8')).catch(e=>{console.error(e);process.exitCode=1});
