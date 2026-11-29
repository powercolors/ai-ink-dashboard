// Exercise the generated native UI's actual data callback and paint acknowledgement.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2] || '.native-package/ai-dashboard/native.html', 'utf8');
const fetchStart = html.indexOf('window.fetchData=function(){');
const fetchEnd = html.indexOf('window.retryZcode=', fetchStart);
const nativeStart = html.indexOf('function nativeAction(');
const nativeEnd = html.indexOf('var fontScale=', nativeStart);
assert(fetchStart >= 0 && fetchEnd > fetchStart && nativeStart >= 0 && nativeEnd > nativeStart);

function harness(withFrames = true) {
  const events = [], requests = [], frames = [], timers = new Map();
  const settings = { style: { display: 'none' } };
  let nextTimer = 0;
  const context = {
    console, JSON, Date, Math, Number,
    regionAlerts: { observe() {}, pending() { return false; }, flash() {}, configure() {}, notice() { return null; } },
    data: null, offset: 0, networkFailed: false, busy: false, lastSuccess: 0,
    el: id => id === 'nativeSettings' ? settings : { style:{}, blur() {} },
    now: () => 1000, pad: n => String(n).padStart(2,'0'), setText: (node,text) => { node.text=text; },
    render() { events.push('render:' + context.data.label); },
    scheduleFetch() {},
    setTimeout(fn, ms) { const id = ++nextTimer; timers.set(id, { fn, ms }); return id; },
    clearTimeout(id) { timers.delete(id); },
    XMLHttpRequest: function () {
      requests.push(this);
      this.open = function (method, url) { this.method = method; this.url = url; };
      this.send = function () { if (this.method === 'POST') events.push('notify:' + this.url); };
    },
  };
  context.window = context;
  if (withFrames) context.requestAnimationFrame = fn => frames.push(fn);
  vm.createContext(context);
  vm.runInContext(html.slice(nativeStart, nativeEnd) + html.slice(fetchStart, fetchEnd), context);
  const hideStart = html.indexOf('window.hideSettings=function(){');
  const hideEnd = html.indexOf('\n', hideStart);
  vm.runInContext(html.slice(hideStart, hideEnd), context);
  function deliver(revision, label = 'new', pending = true) {
    context.fetchData();
    const request = requests.at(-1);
    assert.equal(request.method, 'GET');
    Object.assign(request, { readyState: 4, status: 200,
      responseText: JSON.stringify({ windows: [], resets: {}, serverTime: 1000,
        label, attentionPending: pending, displayRevision: revision }) });
    request.onreadystatechange();
  }
  function runFrames() { while (frames.length) frames.shift()(); }
  function runTimers() {
    const queued = [...timers]; timers.clear();
    for (const [, timer] of queued) timer.fn();
  }
  return { context, deliver, events, requests, frames, timers, settings, runFrames, runTimers,
    posts: () => requests.filter(r => r.method === 'POST') };
}

{
  const ui = harness();
  ui.deliver(1, 'baseline', false);
  assert.equal(ui.posts().length, 0);
  ui.deliver(2);
  assert.deepEqual(ui.events, ['render:baseline', 'render:new']);
  assert.equal(ui.frames.length, 1);
  ui.frames.shift()(); // The first animation frame cannot notify.
  assert.equal(ui.posts().length, 0);
  ui.runFrames();
  assert.equal(ui.posts().length, 0);
  assert.equal([...ui.timers.values()][0].ms, 600);
  ui.runTimers();
  assert.equal(ui.posts().length, 1);
  assert(ui.posts()[0].url.endsWith('rendered?revision=2'));
}
{
  const ui = harness();
  ui.deliver(2, 'old'); ui.deliver(3, 'latest');
  ui.runFrames(); ui.runTimers();
  assert.equal(ui.posts().length, 1);
  assert(ui.posts()[0].url.endsWith('rendered?revision=3'));
}
{
  const ui = harness();
  ui.settings.style.display = 'block';
  ui.deliver(4);
  ui.runFrames(); ui.runTimers();
  assert.equal(ui.posts().length, 0);
  ui.context.hideSettings();
  ui.runFrames(); ui.runTimers();
  assert.equal(ui.posts().length, 1);
  assert(ui.posts()[0].url.endsWith('rendered?revision=4'));
}
{
  const ui = harness(false);
  ui.deliver(5);
  ui.runTimers(); // Old WebKit's frame fallback, followed by the settle interval.
  assert.equal(ui.posts().length, 0);
  ui.runTimers();
  assert.equal(ui.posts().length, 1);
}
{
  const ui = harness();
  const inputs = { blinkInterval: { value: '2' }, blinkCount: { value: '3' },
    steadySeconds: { value: '60' }, regionFlashSeconds: { value: '5' }, attentionEnabled: { checked: true }, settingsNotice: {} };
  const originalEl = ui.context.el;
  ui.context.el = id => inputs[id] || originalEl(id);
  ui.context.setText = (node, text) => { node.text = text; };
  let saved = false;
  ui.context.saveHost = () => { saved = true; };
  const start = html.indexOf('window.saveSettings=function(){');
  vm.runInContext(html.slice(start, html.indexOf('\n', start)), ui.context);
  ui.context.saveSettings();
  assert(ui.posts()[0].url.endsWith('attention?enabled=1&interval=2&count=3&hold=60&region=5'));
  const request = ui.posts()[0];
  Object.assign(request, { readyState: 4, status: 204 });
  request.onreadystatechange();
  assert(saved);
  inputs.blinkInterval.value = '0';
  ui.context.saveSettings();
  assert.equal(ui.posts().length, 1);
  assert(inputs.settingsNotice.text.includes('1–10'));
}
{
  const ui=harness(), notice={style:{display:'none'}};
  const originalEl=ui.context.el;
  ui.context.el=id=>id==='updateNotice'?notice:originalEl(id);
  ui.context.now=()=>1000;
  ui.context.pad=n=>String(n).padStart(2,'0');
  ui.context.setText=(node,text)=>{node.text=text;ui.events.push('notice');};
  ui.context.regionAlerts.notice=()=>({version:1,text:'CODEX 已完成：Build'});
  ui.deliver(1);
  assert.equal(ui.events[0],'render:new');assert.equal(ui.events[1],'notice');
  assert(notice.text.includes('CODEX 已完成：Build'));assert.equal(notice.style.display,'block');
  assert.equal(ui.posts().length,0,'notice appears before flash acknowledgement');
  ui.context.showUpdateNotice();assert.equal(ui.events.length,2,'same poll cannot rewrite notice');
}
{
 const ui=harness(),notice={style:{display:'none'}};const originalEl=ui.context.el;
 ui.context.el=id=>id==='updateNotice'?notice:originalEl(id);
 ui.deliver(1,'baseline',false);
 assert(notice.text.includes('已同步任务'));assert.equal(notice.style.display,'block');assert.equal(ui.posts().length,0);
 ui.context.regionAlerts.notice=()=>({version:1,text:'ZCODE 已完成：Task'});
 ui.deliver(2);assert(notice.text.includes('ZCODE 已完成：Task'));
}
console.log('Native paint ordering and configurable blink parameters passed');
