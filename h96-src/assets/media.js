(function(action){
 if(location.origin!=='https://player.sankuria.sbs')return 'missing';
 var vs=Array.from(document.querySelectorAll('video'));
 var v=vs.find(function(x){return !x.paused&&x.readyState>0;})||
       vs.find(function(x){return x.readyState>0&&x.getBoundingClientRect().width>0;})||vs[0];
 if(!v)return 'missing';
 try{
  if(action==='toggle'){
   if(!v.paused){v.pause();return 'paused';}
   var p=v.play();if(p&&p.catch)p.catch(function(){});
   return 'resume';
  }
  if(action==='status')return v.paused?'blocked':'playing';
  var replay=document.querySelector('.live-dot.is-replay')||
    Array.from(document.querySelectorAll('button')).some(function(b){return b.textContent.trim().toLowerCase()==='back to live';});
  if(!replay)return 'live';
  var ranges=v.seekable,now=v.currentTime,delta=Number(action);
  if(!isFinite(now)||!isFinite(delta)||!ranges.length)return 'wait';
  for(var i=0;i<ranges.length;i++){
   var lo=ranges.start(i),hi=ranges.end(i);
   if(now<lo-0.1||now>hi+0.1)continue;
   var target=Math.min(Math.max(lo,hi-0.15),Math.max(lo,now+delta));
   if((target-now)*Math.sign(delta)<0.2)return 'edge';
   v.currentTime=target;
   return 'seek '+Math.round(target-now);
  }
  return 'wait';
 }catch(e){return 'blocked';}
})
