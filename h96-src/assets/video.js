(function(mode){
 var w=window,vs=Array.from(document.querySelectorAll('video'));
 var v=vs.find(function(el){return !el.paused&&el.readyState>=2;})||vs[0];
 if(mode==='playing'){
   return vs.some(function(el){
     return !el.paused&&!el.ended&&!el.error&&el.readyState>=2&&el.videoWidth>0;
   })?'ready':'wait';
 }
 if(mode==='wide'||mode==='exit'){
  if(w.junStopCanvas)w.junStopCanvas();
  if(w.junWide){
   w.junWide.disconnect();w.junWide=null;
   document.querySelectorAll('[data-jun-wide]').forEach(function(el){el.removeAttribute('data-jun-wide');});
   var old=document.getElementById('jun-wide-css');if(old)old.remove();
  }
  if(mode==='exit')return 'off';
  if(!v)return 'missing';
  var style=document.createElement('style');
  style.id='jun-wide-css';
  style.textContent='[data-jun-wide="path"]{transform:none!important;filter:none!important;perspective:none!important;contain:none!important;clip-path:none!important;opacity:1!important;visibility:visible!important;overflow:visible!important;animation:none!important;transition:none!important;isolation:auto!important;will-change:auto!important;backdrop-filter:none!important;content-visibility:visible!important;}[data-jun-wide="path"]>:not([data-jun-wide]):not(#jun-screen){visibility:hidden!important;pointer-events:none!important}video[data-jun-wide="v"]{position:fixed!important;top:0!important;left:0!important;margin:0!important;width:100vw!important;height:100vh!important;max-width:none!important;max-height:none!important;object-fit:contain!important;background:black!important;z-index:2147483645!important;display:block!important;visibility:visible!important;transform:none!important;opacity:1!important;border-radius:0!important;}';
  document.head.appendChild(style);
  function apply(el){
    document.querySelectorAll('[data-jun-wide]').forEach(function(n){n.removeAttribute('data-jun-wide');});
    el.setAttribute('data-jun-wide','v');
    for(var n=el.parentElement;n;n=n.parentElement)n.setAttribute('data-jun-wide','path');
    v=el;
  }
  apply(v);
  w.junWide=new MutationObserver(function(){
   if(document.contains(v))return;
   var n=document.querySelector('video');if(n)apply(n);
  });
  w.junWide.observe(document.body,{subtree:true,childList:true});
  return 'on';
 }
})
