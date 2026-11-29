// Local, discrete black/white emphasis; ES5 for Kindle Mesquite WebKit.
function createRegionAlerts(doc, timers) {
 var previous={},pending={},active={},timer=null,finishTimer=null,duration=5000,interval=1000,noticeVersion=0,noticeText='';
 function minute(value){return typeof value==='number'&&value>0?Math.floor(value/60):null;}
 function expiries(values){var out=[],i;for(i=0;i<(values||[]).length;i++)out.push(minute(values[i]));return out.sort(function(a,b){return a-b;});}
 function groups(data){
  var result={},names=['codex','zcode'],i,j,name,board,entries,task,quota,weekly,window,reset,items;
  for(i=0;i<names.length;i++){
   name=names[i];board=data.taskBoards&&data.taskBoards[name];
   if(board&&board.available){entries={};entries[name+':summary']=[board.counts,board.total];
    for(j=0;j<(board.tasks||[]).length;j++){task=board.tasks[j];entries[name+':task:'+task.title]=[task.title,task.status,task.status==='running'&&!task.durationApproximate?task.startedAt:null,task.status==='completed'||task.status==='failed'||task.status==='interrupted'?task.finishedAt||null:null];}
    result[name+':tasks']=entries;
   }
   quota=name==='codex'?{available:!data.error&&!data.stale&&data.updatedAt>0,windows:data.windows}:data.zcodeQuota;
   if(quota&&quota.available&&!quota.error){weekly=[];
    for(j=0;j<(quota.windows||[]).length;j++){window=quota.windows[j];if((window.windowDurationMins===10080||window.label==='每周额度')&&typeof window.remaining==='number')weekly.push([window.remaining,minute(window.resetsAt)]);}
    entries={};entries[name+':quota']=weekly;result[name+':weekly']=entries;
   }
  }
  reset=data.resets;if(!data.error&&!data.stale&&data.updatedAt>0&&reset&&typeof reset.available==='number')result.codexResets={'codex:resets':[reset.available,expiries(reset.expiries)]};
  reset=data.zcodeResets;if(reset&&reset.available){items=[];for(i=0;i<(reset.groups||[]).length;i++)items.push([reset.groups[i].label,reset.groups[i].available,expiries(reset.groups[i].expiries)]);result.zcodeResets={'zcode:resets':items};}
  return result;
 }
 function canonical(value){if(!value||typeof value!=='object')return JSON.stringify(value);var i,keys=[],out=[];if(Object.prototype.toString.call(value)==='[object Array]'){for(i=0;i<value.length;i++)out.push(canonical(value[i]));return '['+out.join(',')+']';}for(i in value)if(Object.prototype.hasOwnProperty.call(value,i))keys.push(i);keys.sort();for(i=0;i<keys.length;i++)out.push(JSON.stringify(keys[i])+':'+canonical(value[keys[i]]));return '{'+out.join(',')+'}';}
 function describe(key,value,old){var name=key.split(':')[0].toUpperCase(),labels={running:'运行中',completed:'已完成',failed:'失败',interrupted:'已中断',waiting:'等待操作',queued:'排队中',paused:'已暂停',idle:'空闲'},a,b,i;
  if(key.indexOf(':task:')>=0)return name+' '+(labels[value[1]]||'任务状态更新')+'：'+value[0];
  if(key.indexOf(':summary')>=0){a=value[0]||{};return name+' 任务更新：运行 '+(a.running||0)+'，完成 '+(a.completed||0);}
  if(key.indexOf(':quota')>=0){a=old&&old[0];b=value[0];return !a&&b?name+' 周额度已更新：'+b[0]+'%':a&&b&&a[0]!==b[0]?name+' 周额度：'+a[0]+'% → '+b[0]+'%':name+' 周额度重置时间更新';}
  if(key==='codex:resets')return old&&old[0]!==value[0]?name+' 重置卡：'+old[0]+' → '+value[0]+' 张':name+' 重置卡到期信息更新';
  if(key==='zcode:resets'){a=0;b=0;for(i=0;i<(old||[]).length;i++)a+=Number(old[i][1])||0;for(i=0;i<value.length;i++)b+=Number(value[i][1])||0;return a!==b?name+' 重置卡：'+a+' → '+b+' 张':name+' 重置卡到期信息更新';}
  return name+' 数据已更新';
 }
 function observe(data){var current=groups(data),group,key,values,old,encoded,changed=[],hasTasks={},messages=[],i,item;for(group in current)if(Object.prototype.hasOwnProperty.call(current,group)){values=current[group];old=previous[group];encoded={};for(key in values)if(Object.prototype.hasOwnProperty.call(values,key)){encoded[key]=canonical(values[key]);if(old&&old[key]!==encoded[key]){pending[key]=true;changed.push({key:key,value:values[key],old:old[key]?JSON.parse(old[key]):null});if(key.indexOf(':task:')>=0)hasTasks[key.split(':')[0]]=true;}}previous[group]=encoded;}
  for(i=0;i<changed.length;i++){item=changed[i];if(item.key.indexOf(':summary')>=0&&hasTasks[item.key.split(':')[0]])continue;messages.push(describe(item.key,item.value,item.old));}
  if(messages.length){noticeVersion++;noticeText=messages.join('；');}
 }
 function paint(inverse){var nodes=doc.querySelectorAll('[data-alert-region]'),i,node,key,base;for(i=0;i<nodes.length;i++){node=nodes[i];key=node.getAttribute('data-alert-region');base=(' '+node.className+' ').replace(/\sregion-flash-inverse(?=\s)/g,' ').replace(/^\s+|\s+$/g,'');node.className=base+(inverse&&active[key]?' region-flash-inverse':'');}}
 function stop(){timers.clearTimeout(timer);timers.clearTimeout(finishTimer);timer=null;finishTimer=null;paint(false);active={};}
 function flash(){var key,any=false;for(key in pending)if(pending[key])any=true;if(!any)return;stop();active=pending;pending={};if(duration<=0){active={};return;}var inverse=true;paint(true);
  function tick(){inverse=!inverse;paint(inverse);timer=timers.setTimeout(tick,interval);}
  timer=timers.setTimeout(tick,interval);finishTimer=timers.setTimeout(stop,duration);
 }
 function hasPending(){for(var key in pending)if(pending[key])return true;return false;}
 function configure(seconds,spacing){duration=typeof seconds==='number'&&seconds>=0&&seconds<=30?seconds*1000:5000;interval=typeof spacing==='number'&&spacing>=1&&spacing<=10?spacing*1000:1000;stop();}
 return {observe:observe,flash:flash,pending:hasPending,configure:configure,stop:stop,notice:function(){return noticeVersion?{version:noticeVersion,text:noticeText}:null;}};
}
var regionAlerts=createRegionAlerts(document,window);
