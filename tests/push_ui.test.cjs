const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const requests=[],timers=[];let refreshes=0;
const context={Math,Number,JSON,fetchData(){refreshes++;},clearTimeout(){},setTimeout(fn,ms){timers.push({fn,ms});return timers.length;},XMLHttpRequest:function(){requests.push(this);this.open=(method,url)=>{this.url=url;};this.send=()=>{};}};
vm.createContext(context);vm.runInContext(fs.readFileSync('kindle/native/push-ui.js','utf8'),context);
function reply(request,revision){Object.assign(request,{readyState:4,status:200,responseText:JSON.stringify({revision})});request.onreadystatechange();}
context.watchNativeUpdates(1);assert.equal(requests.length,1);assert(requests[0].url.endsWith('updates?revision=1'));
context.watchNativeUpdates(1);assert.equal(requests.length,1,'no duplicate outstanding waits');
reply(requests[0],2);assert.equal(refreshes,1,'cache push immediately requests data');
context.watchNativeUpdates(2);reply(requests[1],2);assert.equal(refreshes,1);assert.equal(requests.length,3,'timeout quietly renews local wait');
requests[2].onerror();assert.equal(timers.at(-1).ms,5000);timers.at(-1).fn();assert.equal(requests.length,4);
console.log('Native cache notifications refresh UI immediately; waits deduplicate and retry locally');
