/* Offline regression exercising the actual shipped order submission handlers. */
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/index.html','utf8');
const chat=html.slice(html.indexOf('window.handleSendChat ='),html.indexOf('document.getElementById("chat-textarea").addEventListener'));
const structured=html.slice(html.indexOf('window.submitStructuredGroceryList ='),html.indexOf('// ── Help & Support ──'));
const calls=[],alerts=[];
let quantity='1', address='a', status=0, release;
const elements={"grocery-addr-select":{value:'a'}, "btn-submit-grocery":{disabled:false},"btn-send-chat":{disabled:false},"chat-textarea":{value:'Milk'}};
const c=vm.createContext({window:{},document:{getElementById:id=>elements[id],querySelectorAll:()=>[{querySelector:s=>({value:s==='.g-name'?'Milk':quantity})}]},crypto:{randomUUID:()=>String(++status)},alert:x=>alerts.push(x),customerSending:false,customerRequests:new Map(),customerDrafts:new Map(),selectedHistoryOrderId:null,activeOrder:null,customerViewLoading:false,savedAddresses:[{id:'a'}],sendKey:null,sendPayload:null,newOrderDraft:true,orderRequest:0,conversationFeedback(){},setLoading:(id,on)=>{elements[id].disabled=on},renderActiveTracker(){},hideGroceryModal(){},loadOrders:async()=>{},pollMessages:async()=>{},apiRequest:async (path,method,body,key)=>{calls.push({body,key});if(release) await release;throw Error('synthetic lost response')}});
vm.runInContext(chat+'\n'+structured,c);
(async()=>{
  for(quantity of ['','0','-1','1.5','1001','NaN']){
    await c.window.submitStructuredGroceryList();
  }
  assert.equal(calls.length,0);assert.equal(alerts.length,6);
  quantity='2';
  await c.window.submitStructuredGroceryList();
  await c.window.submitStructuredGroceryList();
  assert.equal(calls[0].key,calls[1].key);assert.equal(calls[0].body.items[0].quantity,2);
  let finish;release=new Promise(r=>finish=r);
  const inflight=c.window.submitStructuredGroceryList();
  await c.window.submitStructuredGroceryList();await c.window.handleSendChat();
  assert.equal(calls.length,3);finish();await inflight;release=null;
  // The same typed list at a changed address requires a new request ID.
  await c.window.handleSendChat();await c.window.handleSendChat();
  assert.equal(calls[3].key,calls[4].key);
  c.savedAddresses=[{id:'b'}];await c.window.handleSendChat();
  assert.notEqual(calls[5].key,calls[4].key);assert.equal(calls[5].body.address_id,'b');
  console.log('PASS: quantity validation, pending submit guard, same-payload key reuse, changed-address key reset');
})().catch(e=>{console.error(e);process.exitCode=1});
