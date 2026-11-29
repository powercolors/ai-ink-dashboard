const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
let now=0,id=0;
const jobs=new Map();
const timers={setTimeout(fn,ms){jobs.set(++id,{fn,at:now+ms});return id;},clearTimeout(n){jobs.delete(n);}};
function advance(ms){const target=now+ms;let limit=100;while(limit--){const next=[...jobs].filter(e=>e[1].at<=target).sort((a,b)=>a[1].at-b[1].at||a[0]-b[0])[0];if(!next)break;jobs.delete(next[0]);now=next[1].at;next[1].fn();}assert(limit>0);now=target;}
function node(key,cls='task'){return {key,className:cls,getAttribute(){return this.key;}};}
const nodes=[node('codex:task:Build','task task-active'),node('codex:task:Other'),node('codex:summary'),node('codex:quota','board-tab selected'),node('codex:quota','card'),node('zcode:task:Z'),node('zcode:summary'),node('zcode:quota','board-tab'),node('codex:resets'),node('zcode:resets')];
const doc={querySelectorAll(){return nodes;}};
const context={document:doc,window:timers};vm.createContext(context);
vm.runInContext(fs.readFileSync('kindle/region-alerts.js','utf8'),context);
const alerts=context.regionAlerts;
const changed=n=>nodes[n].className.includes('region-flash-inverse');
let data={updatedAt:1000,windows:[{windowDurationMins:10080,remaining:80,resetsAt:10000}],resets:{available:2,expiries:[10000]},
 taskBoards:{codex:{available:true,total:2,counts:{running:1,completed:1},tasks:[{title:'Build',status:'running',startedAt:900,updatedAt:1000},{title:'Other',status:'completed'}]},zcode:{available:true,total:1,counts:{completed:1},tasks:[{title:'Z',status:'completed'}]}},
 zcodeQuota:{available:true,windows:[{windowDurationMins:10080,remaining:70,resetsAt:10000}]},zcodeResets:{available:true,groups:[{label:'Cards',available:1,expiries:[10000]}]}};
alerts.observe(data);assert(!alerts.pending(),'initial load is silent');assert.equal(alerts.notice(),null);
data=JSON.parse(JSON.stringify(data));data.updatedAt++;data.taskBoards.codex.tasks[0].updatedAt++;data.taskBoards.codex.checkedAt=2000;
alerts.observe(data);assert(!alerts.pending(),'timestamps and duration progression are silent');
data.taskBoards.codex.tasks[0].status='completed';data.taskBoards.codex.counts={completed:2};alerts.observe(data);assert(alerts.pending());assert(!changed(0),'observe cannot flash before render');alerts.flash();
assert(changed(0)&&changed(2));assert(alerts.notice().text.includes('CODEX 已完成：Build'));assert(!alerts.notice().text.includes('任务更新：'));assert(!changed(1)&&!changed(3)&&!changed(5),'only changed task row and summary flash');
advance(999);assert(changed(0));advance(1);assert(!changed(0));advance(1000);assert(changed(0));advance(3000);assert(!changed(0));assert.equal(nodes[0].className,'task task-active');assert.equal(jobs.size,0,'five seconds ends the region flash and all timers');
data.windows[0].remaining=79;alerts.observe(data);alerts.flash();assert(changed(3)&&changed(4),'quota label and visible detail both flash');assert(alerts.notice().text.includes('80% → 79%'));assert(!changed(0));advance(5000);
// Failures preserve the last successful baseline; recovery alone is silent.
data.zcodeQuota.available=false;alerts.observe(data);data.zcodeQuota.available=true;alerts.observe(data);assert(!alerts.pending());
data.zcodeResets.groups[0].available=2;alerts.observe(data);alerts.flash();assert(changed(9)&&!changed(8));assert(alerts.notice().text.includes('ZCODE 重置卡：1 → 2 张'));advance(5000);
// A newly appearing task in a previously seen board is highlighted.
data.taskBoards.zcode.tasks=[{title:'New',status:'running',startedAt:1100}];data.taskBoards.zcode.counts={running:1};nodes.push(node('zcode:task:New'));alerts.observe(data);alerts.configure(2,1);alerts.flash();assert(changed(nodes.length-1));advance(2000);assert(!changed(nodes.length-1));assert.equal(jobs.size,0);
data.taskBoards.codex.tasks[0].finishedAt=1200.123;alerts.observe(data);alerts.configure(5,1);alerts.flash();assert(changed(0),'a newer completion flashes even when both snapshots say completed');advance(5000);
alerts.configure(0,1);data.resets.available=1;alerts.observe(data);alerts.flash();assert(!changed(8));assert.equal(jobs.size,0);
console.log('Only changed regions flash; five-second stop, unchanged values, outages and configuration passed');
