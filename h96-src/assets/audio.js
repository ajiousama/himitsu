(function(mode,cmd){
 if(location.origin!=='https://player.sankuria.sbs')return '対象ページの読み込みを待っています';
 if(!window.junAudio){
  let active=null,prev=null,stable=0,ignore=0,own=null,deadline=0,goal=null,stalled=false,restoreTimer=0;
  let modeNow=0,last='なし',back=0,wait=0,applied=0,lastGuard=-Infinity,stamp=-1,enabled=true;
  function release(){
   clearTimeout(restoreTimer);
   if(own&&own.muted)own.muted=false;
   own=null;goal=null;deadline=0;
  }
  function reset(ms){
   release();prev=null;stable=0;stalled=false;ignore=performance.now()+ms;
  }
  function suppress(ms,pos){
   let t=performance.now();
   if(!modeNow||own||!active||active.muted||!active.volume||active.paused||t-lastGuard<1200)return;
   own=active;own.muted=true;goal=pos;deadline=t+ms;lastGuard=t;
   applied++;restoreTimer=setTimeout(release,ms);
  }
  function check(){
   if(!enabled||document.hidden){if(active){reset(0);active=null;}return;}
   const t=performance.now();
   let v=active;
   if(!v||!v.isConnected||v.paused||v.ended||v.error||v.currentSrc!==vsrc){
    v=Array.from(document.querySelectorAll('video,audio')).find(x=>!x.paused&&!x.ended&&!x.error&&x.readyState>=2);
    if(active!==v||(v&&vsrc!==v.currentSrc)){
     reset(600);active=v;vsrc=v?v.currentSrc:'';lastGuard=-Infinity;
    }
   }
   if(!v)return;
   const p=v.currentTime;
   if(own&&(t>=deadline||!own.muted||(goal!==null&&p>=goal)))release();
   if(!Number.isFinite(p)||p<=0||v.playbackRate!==1||t<ignore){prev=null;stable=0;return;}
   if(prev!==null){
    let diff=prev-p;
    if(diff>=0.035&&diff<=0.85&&stable>=4){
     back++;last='再生位置が '+Math.round(diff*1000)+' ms 戻った';stamp=t;
     suppress(Math.min(900,Math.ceil(diff*1000)+65),prev);
     stable=0;stalled=false;
    }else if(diff>0.85||diff< -1.5){reset(400);return;}
    else if(diff<0)stable++;
   }
   prev=p;
  }
  let vsrc='';
  function event(e){
   if(e.target!==active||!active)return;
   if(['pause','emptied','ended','error','ratechange'].includes(e.type)){reset(400);return;}
   if(e.type==='seeking'){check();return;}
   if(performance.now()<ignore||active.paused||active.seeking)return;
   if(e.type==='waiting'&&stable>=4&&!stalled){
    stalled=true;wait++;last='読み込み待ち';stamp=performance.now();
   }else if(e.type==='playing'&&stalled){
    check();if(stalled&&modeNow===2)suppress(130,null);stalled=false;
   }
  }
  for(let n of ['seeking','waiting','playing','pause','emptied','ended','error','ratechange'])document.addEventListener(n,event,true);
  document.addEventListener('visibilitychange',()=>reset(600));
  window.addEventListener('pagehide',()=>reset(600));
  setInterval(check,40);
  window.junAudio=function(m,c){
   if(c==='manual'){reset(1200);return;}
   if(c==='stop'){enabled=false;reset(0);active=null;return;}
   if(c==='init'){enabled=true;}
   if(m!==modeNow){reset(0);modeNow=m;}
   let secs=stamp<0?'':'（'+Math.floor((performance.now()-stamp)/1000)+'秒前）';
   return '再生位置の逆戻り　'+back+' 回　　待ち　'+wait+' 回\n短い消音　'+applied+' 回\n直近　'+last+secs+'\n\nこのページを開いてからの累計です。\n音声波形の重複そのものは判定できません。';
  };
 }
 return window.junAudio(mode,cmd);
})
