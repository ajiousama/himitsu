(function(action){
 if(location.origin!=='https://player.sankuria.sbs')return 'origin';
 function button(root,label){
   return Array.from(root.querySelectorAll('button')).find(function(b){
     return b.textContent.trim().toLowerCase()===label && !b.disabled;
   });
 }
 var panel=document.querySelector('.tv-panel');
 var sheet=document.querySelector('#catchup-title');
 var dialog=sheet&&sheet.closest('[role=dialog]');
 function close(root){var b=root&&root.querySelector('button[aria-label="Close"]');if(b)b.click();}
 if(action==='close'){close(dialog);close(panel);return 'closed';}
 if(action==='live'){
   close(dialog);close(panel);
   var back=button(document,'back to live');
   if(back){back.click();return 'live';}
   return 'already';
 }
 if(action==='open'){
   if(dialog)return 'wait';
   if(panel){
     var tab=button(panel,'catch up');
     if(tab){tab.click();return 'wait';}
   }
   var up=document.querySelector('button.btn-replay')||button(document,'catch up');
   if(up){up.click();return 'wait';}
   if(button(document,'back to live'))return 'replaying';
   window.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true}));
   return 'panel';
 }
 if(action==='tab'){
   var t=panel&&button(panel,'catch up');
   if(!t)return 'unavailable';
   t.click();return 'wait';
 }
 var root=dialog||panel;
 if(!root)return 'missing';
 var rows=dialog?Array.from(dialog.querySelectorAll('button.group:not([disabled])')):
   Array.from(panel.querySelectorAll('button.tv-row:not([disabled])')).filter(function(b){
      return b.lastElementChild&&b.lastElementChild.textContent.trim()==='Play';
   });
 if(!rows.length)return 'empty';
 var index=rows.findIndex(function(b){return b.hasAttribute('data-jun-selected');});
 if(action==='play'){
   if(index<0)return 'retry';
   rows[index].click();return 'selected';
 }
 if(index>=0){
   rows[index].removeAttribute('data-jun-selected');
   rows[index].style.removeProperty('box-shadow');
 }
 var delta={up:-1,down:1,left:-8,right:8}[action]||0;
 index=Math.min(rows.length-1,Math.max(0,index<0?0:index+delta));
 var current=rows[index];
 current.setAttribute('data-jun-selected','1');
 current.style.boxShadow='inset 0 0 0 3px #ffca49';
 current.scrollIntoView({block:'nearest'});
 return 'ready';
})
