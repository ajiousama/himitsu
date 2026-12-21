(function(action){
 if(location.origin!=='https://player.sankuria.sbs')return null;
 function buttons(selector){return Array.prototype.slice.call(document.querySelectorAll(selector));}
 function findLabel(name){return buttons('button').find(function(b){return b.textContent.trim().toLowerCase()===name&&!b.disabled;});}
 var panel=document.querySelector('.tv-panel');
 if(action==='cancel'){
   var close=panel&&panel.querySelector('button[aria-label="Close"]');
   if(close)close.click();
   window.junTVRows=null;return true;
 }
 if(typeof action==='number'){
   var item=(window.junTVRows||[])[action];
   window.junTVRows=null;
   if(!item||!document.contains(item.button)||item.button.disabled||item.getName()!==item.name)return false;
   item.button.click();return true;
 }
 var start=findLabel('start watching');
 if(start&&action==='open'){start.click();return 'start';}
 var rows=buttons('button.live-channel');
 if(panel){
   if(action==='open'){
     var tab=buttons('.tv-panel button').find(function(b){return b.textContent.trim()==='Channels';});
     if(tab){tab.click();return 'wait';}
   }
   rows=buttons('.tv-panel button.tv-row');
 }
 if(!rows.length){
   if(action==='open'&&!panel)window.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true}));
   return 'wait';
 }
 var current=0;
 window.junTVRows=rows.map(function(b,index){
    function getName(){
      var label=b.children[2]&&b.children[2].children[0];
      return (label||b).textContent.trim().slice(0,110);
    }
    if(b.getAttribute('aria-current')==='true'||b.classList.contains('tv-row-active'))current=index;
    var sub=b.children[2]&&b.children[2].children[1];
    return {button:b,name:getName(),getName:getName,show:sub?sub.textContent.trim().slice(0,80):''};
 });
 return {current:current,labels:window.junTVRows.map(function(o,i){return (i+1)+'   '+o.name+(o.show?'　｜　'+o.show:'');})};
})
