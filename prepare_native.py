"""Prepare private USB payload; pairing grants display access only."""
import json
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER_ROOT = ROOT / 'mac-server' if (ROOT / 'mac-server').is_dir() else ROOT
sys.path.insert(0, str(SERVER_ROOT))
from discovery import pairing_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ui-only', action='store_true', help='Reuse the existing native binary for interface-only changes')
    parser.add_argument('--public', action='store_true', help='Build without personal pairing data')
    parser.add_argument('--output', type=Path, help='Build output directory')
    parser.add_argument('--go', help='Go 1.23.x compiler path')
    args = parser.parse_args()
    access = None if args.public else json.loads((ROOT / '.local-access.json').read_text())
    output = args.output.resolve() if args.output else ROOT / '.native-package'
    if args.public and (output / 'ai-dashboard/pairing.json').exists():
        raise SystemExit('Public build output already contains private pairing; use a fresh directory')
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = output / 'ai-dashboard'
    payload.mkdir(mode=0o700, exist_ok=True)
    if args.ui_only:
        with (payload / 'native-dashboard').open('rb') as stream:
            if stream.read(4) != b'\x7fELF':
                raise SystemExit('A previously built native binary is required for --ui-only')
    else:
        compiler = Path(args.go) if args.go else ROOT / '.toolchains/go1.23.12/go/bin/go'
        if not compiler.is_file():
            compiler = Path(shutil.which('go') or '/tmp/kindle-go123/go/bin/go')
        compiler = compiler.resolve()
        version = subprocess.check_output([str(compiler), 'version'], text=True)
        if not re.search(r'go1\.23\.', version):
            raise SystemExit('Go 1.23.x is required for the supported old Kindle kernel; use --go PATH')
        subprocess.run([str(compiler), 'build', '-trimpath', '-buildvcs=false', '-ldflags=-s -w',
                    '-o', str(payload / 'native-dashboard'), '.'],
                   cwd=ROOT / 'kindle/native', check=True,
                   env={**os.environ, 'GOOS': 'linux', 'GOARCH': 'arm',
                        'GOARM': '7', 'CGO_ENABLED': '0', 'GOTOOLCHAIN': 'local',
                        'GOCACHE': '/tmp/kindle-go-cache'})
    if access:
        pair = payload / 'pairing.json'
        pair.write_text(json.dumps({'session': access['session'],
                                   'discoveryKey': pairing_key(access['session'])}))
        pair.chmod(0o600)
    html = (SERVER_ROOT / 'dashboard.html').read_text()
    html = html.replace('<header>', '''<div class="native-controls">
<button class="button icon-button" aria-label="Rotate left" onclick="rotateNative('L')"><svg width="42" height="42" viewBox="0 0 48 48"><path d="M12 16 A16 16 0 1 1 9 30 M12 6 L12 17 L23 17" fill="none" stroke="black" stroke-width="4"/></svg></button>
<button class="button icon-button" aria-label="Rotate right" onclick="rotateNative('R')"><svg width="42" height="42" viewBox="0 0 48 48"><path d="M36 16 A16 16 0 1 0 39 30 M36 6 L36 17 L25 17" fill="none" stroke="black" stroke-width="4"/></svg></button>
<button class="button icon-button" aria-label="Portrait" onclick="rotateNative('U')"><svg width="42" height="42" viewBox="0 0 48 48"><rect x="13" y="4" width="22" height="40" rx="2" fill="none" stroke="black" stroke-width="3"/><path d="M21 37 H27" stroke="black" stroke-width="3"/></svg></button>
<button class="button" aria-label="Increase font size" onclick="changeFont(10)">A+</button>
<button class="button" aria-label="Decrease font size" onclick="changeFont(-10)">A−</button>
<button class="button icon-button" aria-label="Connection settings" onclick="openSettings()"><svg width="42" height="42" viewBox="0 0 48 48"><circle cx="24" cy="24" r="13" fill="none" stroke="black" stroke-width="4"/><circle cx="24" cy="24" r="5" fill="none" stroke="black" stroke-width="3"/><path d="M24 3 V11 M24 37 V45 M3 24 H11 M37 24 H45 M9 9 L15 15 M33 33 L39 39 M9 39 L15 33 M33 15 L39 9" stroke="black" stroke-width="4"/></svg></button>
<span class="toolbar-clock" id="clock">--:--</span>
<button class="button native-close" aria-label="Exit" onclick="closeNative()">×</button>
<span id="rotationNotice"></span></div><header>''')
    html = html.replace('<div class="subtitle" id="clock">正在连接 Mac…</div>', '')
    html = html.replace('</style>', '''
body{font-size:23px}.page{max-width:none;padding:20px 28px}
.native-controls{margin-bottom:15px;white-space:nowrap}.toolbar-clock{display:inline-block;vertical-align:middle;font-size:22px;margin-left:7px}.button{font-size:30px;min-height:64px;min-width:82px;padding:9px 20px;margin-right:12px;vertical-align:middle}.icon-button{padding:7px 18px;line-height:0}
.native-close{float:right;margin-right:0;font-size:40px;line-height:1}
.update-notice{border:2px solid black;padding:8px 12px;margin-top:10px;font-size:20px;font-weight:bold;word-wrap:break-word}
.settings-overlay{display:none;position:fixed;left:0;top:0;width:100%;height:100%;background:white;z-index:10;padding:25px;overflow-y:auto}
.settings-box{border:4px solid black;padding:30px;max-width:850px;margin:auto}
.settings-box input{font-size:38px;width:100%;padding:16px;border:3px solid black;margin:15px 0}
.settings-box .setting-row{display:block;font-size:24px;margin:8px 0}.settings-box input[type=number]{width:135px;font-size:27px;padding:7px;margin:0 10px}.settings-box input[type=checkbox]{width:30px;height:30px;vertical-align:middle;margin:0 15px 0 0;padding:0}.settings-box fieldset{margin:15px 0;padding:15px;border:2px solid black}.settings-box .settings-help{font-size:20px;margin:10px 0}
.region-flash-inverse,.region-flash-inverse *{background-color:#000!important;color:#fff!important;border-color:#fff!important}
.region-flash-inverse .fill{background-color:#fff!important}
.region-flash-inverse.task-active,.region-flash-inverse.task-active *,.region-flash-inverse.board-tab.selected{background-color:#fff!important;color:#000!important;border-color:#000!important}
h1{font-size:38px}.subtitle,.detail{font-size:21px}.board-name{font-size:32px}
.task-title{font-size:25px;max-height:68px}.task-status{font-size:20px}.task-time,.board-summary{font-size:19px}
.label{font-size:28px}.value{font-size:62px}.small,.source-note,.footer{font-size:18px}
.boards td{padding-right:18px}.boards td+td{padding-left:18px}
@media (orientation:landscape){.page{padding:12px 25px}.native-controls{margin-bottom:8px}h1{font-size:31px}
.card{padding:8px 0}.task{padding:5px 0}.task-active{padding:8px 12px}.task-title{font-size:23px;max-height:62px}
.task-time{display:none}.task-title{max-height:31px;white-space:nowrap;text-overflow:ellipsis}
header h1{display:none}.page>.button,.page>.small{display:none}
.board-name{font-size:29px}.value{font-size:49px}.label{font-size:25px}
.detail{font-size:19px}.footer{margin:8px 0}.small{margin:8px 0}}
</style>''')
    html = html.replace('</head>', '<style id="nativeFontStyles"></style></head>')
    html = html.replace('</header>', '</header><div id="updateNotice" class="update-notice" role="status" aria-live="polite" style="display:none"></div>')
    html = html.replace('<body>', '''<body><div id="nativeSettings" class="settings-overlay"><div class="settings-box">
<p>Mac IP · 留空使用自动发现</p><input id="macHost" type="text" maxlength="15" autocomplete="off" autocapitalize="off" spellcheck="false">
<p id="connectionState"></p><p id="settingsNotice"></p>
<fieldset><legend>数据变化提醒</legend>
<label class="setting-row">局部闪动时长（秒）<input id="regionFlashSeconds" type="number" min="0" max="30" step="1" value="5"></label>
<label class="setting-row"><input id="attentionEnabled" type="checkbox" checked>启用前光提醒</label>
<label class="setting-row">闪动／前光间隔（秒）<input id="blinkInterval" type="number" min="1" max="10" step="1" value="1"></label>
<label class="setting-row">前光闪烁次数<input id="blinkCount" type="number" min="0" max="10" step="1" value="5"></label>
<label class="setting-row">闪烁后常亮（秒）<input id="steadySeconds" type="number" min="1" max="600" step="1" value="60"></label>
<p class="settings-help">先更新内容，变化区域再反白闪动，默认 5 秒；时长设为 0 可关闭。前光提醒独立开关，默认 5 次、间隔 1 秒。首次加载、时钟及运行时长变化不提醒。</p>
<p id="attentionState" class="settings-help"></p></fieldset>
<button class="button" aria-label="Save" onclick="saveSettings()">✓</button>
<button class="button" aria-label="Automatic discovery" onclick="resetHost()">↺</button>
<button class="button" aria-label="Close settings" onclick="hideSettings()">×</button>
</div></div>''')
    html = re.sub(r'<button id="zcodeRetry".*?</button>', '', html)
    html = re.sub(r'<button class="button" onclick="fetchData\(\)">.*?</button>', '', html)
    html = html.replace("el('zcodeRetry').style.display=zr&&!zr.available&&zr.error!=='loading'?'inline-block':'none';", '')
    html = html.replace("xhr.open('GET','api?t='+", "xhr.open('GET','__LOCAL_API__api?t='+")
    html = html.replace("zr&&!zr.available&&zr.error!=='loading'?'inline-block':'none'", "'none'")
    html = html.replace('data=v;offset=', 'regionAlerts.observe(v);data=v;offset=')
    html = html.replace('busy=false;render();scheduleFetch();}catch(e)',
                        'busy=false;render();showUpdateNotice();if(v.attentionPending||regionAlerts.pending())afterNativePaint(v.displayRevision);watchNativeUpdates(v.displayRevision);scheduleFetch();}catch(e)')
    html = html.replace("fetchData();setInterval", '''
function nativeAction(action,done){var x=new XMLHttpRequest(),finished=false;function finish(ok){if(finished)return;finished=true;if(done)done(ok);}x.open('POST','__LOCAL_API__'+action,true);x.timeout=12000;x.onreadystatechange=function(){if(x.readyState===4)finish(x.status===204);};x.onerror=function(){finish(false);};x.ontimeout=function(){finish(false);};x.send(null);}
var shownNoticeVersion=-1;
function showUpdateNotice(){var notice=regionAlerts.notice();if((!notice&&shownNoticeVersion>=0)||(notice&&notice.version===shownNoticeVersion))return;shownNoticeVersion=notice?notice.version:0;var date=new Date((now()+(data&&Number(data.timezoneOffsetSeconds)||0))*1000);setText(el('updateNotice'),pad(date.getUTCHours())+':'+pad(date.getUTCMinutes())+(notice?' 更新：'+notice.text:' 已同步任务、周额度和重置卡，暂无新增变化'));el('updateNotice').style.display='block';}
var paintRevision=0,paintGeneration=0,paintTimer=null;
function afterNativePaint(revision){if(!revision)return;paintRevision=Math.max(paintRevision,revision);var current=paintRevision,generation=++paintGeneration;clearTimeout(paintTimer);
 function visible(){return el('nativeSettings').style.display!=='block';}
 function painted(){if(generation!==paintGeneration||!visible())return;paintTimer=setTimeout(function(){if(generation===paintGeneration&&visible())nativeAction('rendered?revision='+current,function(ok){if(ok)regionAlerts.flash();});},600);}
 var frame=window.requestAnimationFrame||window.webkitRequestAnimationFrame;
 if(frame)frame.call(window,function(){frame.call(window,painted);});else paintTimer=setTimeout(painted,50);
}
var fontScale=100,savedHost='';
function applyFont(){var landscape=window.innerWidth>window.innerHeight,s=fontScale/100,rules={'body':23,'h1':landscape?31:38,'.subtitle':21,'.detail':landscape?19:21,'.board-name':landscape?29:32,'.task-title':landscape?23:25,'.task-status':20,'.task-time,.board-summary':19,'.label':landscape?25:28,'.value':landscape?49:62,'.unit':21,'.countdown':23,'.small,.source-note,.footer':18,'.warning':23},css='',key;
 for(key in rules){if(rules.hasOwnProperty(key))css+=key+'{font-size:'+Math.round(rules[key]*s)+'px;}';}css+='.task-title{max-height:'+Math.round((landscape?31:68)*s)+'px;}';setText(el('nativeFontStyles'),css);}
window.changeFont=function(delta){var next=Math.max(80,Math.min(160,fontScale+delta));nativeAction('font?value='+next,function(ok){if(ok){fontScale=next;applyFont();}setText(el('rotationNotice'),ok?'✓':'×');});};
window.rotateNative=function(value){setText(el('rotationNotice'),'…');nativeAction('orientation?value='+value,function(ok){
 setTimeout(function(){applyFont();var isLandscape=window.innerWidth>window.innerHeight;setText(el('rotationNotice'),ok&&(value==='U'?!isLandscape:isLandscape)?'✓':'×');},1200);
});};
window.closeNative=function(){nativeAction('close');};
function loadPreferences(){var preferences=new XMLHttpRequest();preferences.open('GET','__LOCAL_API__settings',true);preferences.onreadystatechange=function(){if(preferences.readyState===4&&preferences.status===200){try{var p=JSON.parse(preferences.responseText),states={'snapshot received':'已连接 Mac','discovery unavailable':'自动发现未连接，请检查 Wi-Fi 或输入 Mac IP','configured Mac unavailable':'无法连接已保存的 Mac，请检查地址与 Wi-Fi','HTTP connection unavailable':'Mac 服务连接失败，请检查服务是否运行','HTTP response unavailable':'Mac 服务暂时无法提供数据'},a=p.attention||{enabled:true,blinkIntervalSeconds:1,blinkCount:5,steadySeconds:60};fontScale=p.fontScale||100;savedHost=p.serverHost||'';el('macHost').value=savedHost;el('attentionEnabled').checked=a.enabled;el('blinkInterval').value=a.blinkIntervalSeconds;el('blinkCount').value=a.blinkCount;el('steadySeconds').value=a.steadySeconds;el('regionFlashSeconds').value=typeof a.regionFlashSeconds==='number'?a.regionFlashSeconds:5;regionAlerts.configure(Number(el('regionFlashSeconds').value),a.blinkIntervalSeconds);setText(el('attentionState'),p.attentionAvailable===false?'此设备的前光接口尚未就绪':'');setText(el('connectionState'),states[p.connection]||'正在连接…');applyFont();}catch(ignore){}}};preferences.send(null);}
window.openSettings=function(){regionAlerts.stop();el('macHost').value=savedHost;setText(el('settingsNotice'),'');el('nativeSettings').style.display='block';loadPreferences();};
window.hideSettings=function(){el('macHost').blur();el('nativeSettings').style.display='none';afterNativePaint(paintRevision);};
window.saveHost=function(){var value=el('macHost').value.replace(/^\\s+|\\s+$/g,'');nativeAction('host?value='+encodeURIComponent(value),function(ok){setText(el('settingsNotice'),ok?'已保存，正在连接…':'地址无效，请输入局域网 IPv4 地址');if(ok){savedHost=value;hideSettings();setTimeout(fetchData,1500);}});};
window.resetHost=function(){el('macHost').value='';saveHost();};
window.saveSettings=function(){var interval=Number(el('blinkInterval').value),count=Number(el('blinkCount').value),hold=Number(el('steadySeconds').value),region=Number(el('regionFlashSeconds').value);if(region%1||region<0||region>30||interval%1||count%1||hold%1||interval<1||interval>10||count<0||count>10||hold<1||hold>600){setText(el('settingsNotice'),'局部闪动需 0–30 秒，间隔需 1–10 秒，次数需 0–10 次，常亮需 1–600 秒');return;}nativeAction('attention?enabled='+(el('attentionEnabled').checked?'1':'0')+'&interval='+interval+'&count='+count+'&hold='+hold+'&region='+region,function(ok){if(ok){regionAlerts.configure(region,interval);saveHost();}else setText(el('settingsNotice'),'提醒设置保存失败，请重试');});};
loadPreferences();
window.onresize=applyFont;applyFont();
fetchData();setInterval''')
    html = html.replace('function nativeAction(', (ROOT / 'kindle/region-alerts.js').read_text() + '\nfunction nativeAction(', 1)
    html = html.replace('var fontScale=', (ROOT / 'kindle/native/push-ui.js').read_text() + '\nvar fontScale=', 1)
    (payload / 'native.html').write_text(html)
    shutil.copy2(ROOT / 'kindle/config.xml', payload / 'config.xml')
    for name in ('start-dashboard.sh', 'stop-dashboard.sh'):
        shutil.copy2(ROOT / 'kindle' / name, output / ('codex-' + name))
    print('Unpaired public client built.' if args.public else 'Private USB payload prepared; pairing values omitted.')


if __name__ == '__main__':
    main()
