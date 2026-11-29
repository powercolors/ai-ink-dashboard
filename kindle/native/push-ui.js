// Long wait on 127.0.0.1 only: Mac push wakes the native cache, then this wakes
// the UI immediately. Existing twenty-second UI reads remain a fallback.
var updatesRequest=null,updatesRevision=0,updatesRetry=null;
function watchNativeUpdates(revision){
 updatesRevision=Math.max(updatesRevision,Number(revision)||0);
 if(updatesRequest)return;
 clearTimeout(updatesRetry);
 var request=new XMLHttpRequest(),done=false;
 updatesRequest=request;
 function finish(ok){if(done)return;done=true;updatesRequest=null;
  if(ok){try{var current=JSON.parse(request.responseText).revision;if(current>updatesRevision){fetchData();return;}watchNativeUpdates(updatesRevision);return;}catch(ignore){}}
  updatesRetry=setTimeout(function(){watchNativeUpdates(updatesRevision);},5000);
 }
 request.open('GET','__LOCAL_API__updates?revision='+updatesRevision,true);
 request.timeout=30000;
 request.onreadystatechange=function(){if(request.readyState===4)finish(request.status===200);};
 request.onerror=function(){finish(false);};request.ontimeout=function(){finish(false);};request.send(null);
}
