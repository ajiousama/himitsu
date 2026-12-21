package jp.jun.zenih96;
import android.app.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import android.graphics.*;
import android.webkit.*;
import android.net.Uri;

public final class Main extends Activity {
 static final String HOME="https://player.sankuria.sbs/";
 WebView web;
 FrameLayout root;
 TextView pointer, hint;
 View full;
 WebChromeClient.CustomViewCallback done;
 int x,y;
 boolean mouse=false,guide=false,ready=false;
 int generation;
 String script;
 void guideAction(String action){runGuide(action,++generation,0);}
 void runGuide(String action,int id,int tries){
  if(isFinishing()||isDestroyed()||id!=generation)return;
  web.evaluateJavascript(script+"('"+action+"')",raw->{
   if(isFinishing()||isDestroyed()||id!=generation)return;
   String r=raw==null?"":raw.replace("\"","");
   if(r.equals("panel")||r.equals("wait")||r.equals("retry")){
    String next=r.equals("panel")?"tab":"list";
    root.postDelayed(()->runGuide(next,id,0),180);return;
   }
   if((r.equals("empty")||r.equals("missing"))&&tries<8){
    root.postDelayed(()->runGuide("list",id,tries+1),270);return;
   }
   if(r.equals("ready")){
    guide=true;ready=true;
    if(action.equals("list"))notifyUser("見逃し　上下 選択　左右 8件移動　決定 再生　戻る 閉じる");
    else hide.run();
    return;
   }
   guide=false;
   if(r.equals("selected")||r.equals("live")){replay=showHelp=r.equals("selected");autoWide();}else if(!r.equals("closed"))resumeWide();
   if(r.equals("empty")){web.evaluateJavascript(script+"('close')",null);notifyUser("この局の見逃し番組がありません。番組表の読み込み後に再試行してください");}
   else if(r.equals("replaying"))notifyUser("見逃し再生中です。ライブに戻って選び直してください");
   else if(r.equals("selected"))replayHelp();
   else if(r.equals("live"))notifyUser("ライブに切り替えました");
   else if(r.equals("already"))notifyUser("ライブに戻るボタンがありません");
   else if(!r.equals("closed"))notifyUser("ライブ画面で見逃し対応局を選んでください");
  });
 }
 void requestGuide(boolean live){audio("manual");
  suspendWide();leaveFull();hide.run();ready=false;guide=!live;
  if(guide)notifyUser("見逃し番組を確認中…");
  guideAction(live?"live":"open");
 }
 final Runnable hide=()->{pointer.setVisibility(View.INVISIBLE);hint.setVisibility(View.GONE);};
 void notifyUser(String s){
  hint.setText(s);hint.setVisibility(View.VISIBLE);timer();
 }
 void timer(){root.removeCallbacks(hide);root.postDelayed(hide,4500);}
 void immersive(){getWindow().getDecorView().setSystemUiVisibility(5894);}
 public void onWindowFocusChanged(boolean focus){super.onWindowFocusChanged(focus);if(focus)immersive();else stopHold();}
 public void onCreate(Bundle state){
  super.onCreate(state);
  getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
  root=new FrameLayout(this);root.setBackgroundColor(0xff102235);setContentView(root);
  try{web=new WebView(this);}catch(RuntimeException e){
   new AlertDialog.Builder(this).setMessage("この端末ではWebViewを起動できません。").setPositiveButton("終了",(d,i)->finish()).setCancelable(false).show();return;
  }
  audioMode=getPreferences(MODE_PRIVATE).getInt("audioMode",2);
  try(java.util.Scanner scanner=new java.util.Scanner(getAssets().open("media.js"),"UTF-8")){
   mediaJs=scanner.useDelimiter("\\A").next().trim();
  }catch(java.io.IOException ex){finish();return;}
  try(java.util.Scanner scanner=new java.util.Scanner(getAssets().open("audio.js"),"UTF-8")){
   audioScript=scanner.useDelimiter("\\A").next().trim();
  }catch(java.io.IOException ex){finish();return;}
  try(java.util.Scanner scanner=new java.util.Scanner(getAssets().open("guide.js"),"UTF-8")){
   script=scanner.useDelimiter("\\A").next().trim();
  }catch(java.io.IOException ex){finish();return;}
  try(java.util.Scanner scanner=new java.util.Scanner(getAssets().open("channels.js"),"UTF-8")){
   channelsJs=scanner.useDelimiter("\\A").next().trim();
  }catch(java.io.IOException ex){finish();return;}
  try(java.util.Scanner scanner=new java.util.Scanner(getAssets().open("video.js"),"UTF-8")){
   videoJs=scanner.useDelimiter("\\A").next().trim();
  }catch(java.io.IOException ex){finish();return;}
  root.addView(web,-1,-1);web.setBackgroundColor(Color.BLACK);
  pointer=new TextView(this);pointer.setGravity(Gravity.CENTER);pointer.setText("◉");
  pointer.setTextSize(22);pointer.setTextColor(0xffffcf58);pointer.setShadowLayer(5,0,1,Color.BLACK);
  int side=(int)(40*getResources().getDisplayMetrics().density);
  root.addView(pointer,side,side);pointer.setVisibility(View.INVISIBLE);
  hint=new TextView(this);hint.setTextColor(Color.WHITE);hint.setBackgroundColor(0xe0102235);
  hint.setPadding(22,12,22,12);hint.setTextSize(15);
  FrameLayout.LayoutParams hp=new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
  hp.bottomMargin=36;root.addView(hint,hp);
  WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);
  s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setMediaPlaybackRequiresUserGesture(false);
  s.setUseWideViewPort(true);s.setLoadWithOverviewMode(true);
  web.setWebViewClient(new WebViewClient(){
   public void onPageStarted(WebView v,String url,android.graphics.Bitmap icon){replay=showHelp=false;autoTicket++;wide=waiting=restoreWide=false;}
   public void onPageFinished(WebView v,String url){audio("init");if(!wide&&!mouse&&!guide&&!loadingList&&!inList)autoWide();}
   public boolean shouldOverrideUrlLoading(WebView v,String url){return block(Uri.parse(url));}
   public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req){return req.isForMainFrame()&&block(req.getUrl());}
   public void onReceivedError(WebView v,WebResourceRequest r,WebResourceError e){
    if(r.isForMainFrame())notifyUser("接続できません  "+e.getErrorCode()+"　≡ で再読込");
   }
   public void onReceivedHttpError(WebView v,WebResourceRequest r,WebResourceResponse e){
    if(r.isForMainFrame())notifyUser("HTTP "+e.getStatusCode()+"　≡ で再読込");
   }
  });
  web.setWebChromeClient(new WebChromeClient(){
   public void onShowCustomView(View v,CustomViewCallback cb){
    if(full!=null){cb.onCustomViewHidden();return;}
    full=v;done=cb;root.addView(v,-1,-1);pointer.bringToFront();hint.bringToFront();v.requestFocus();immersive();
   }
   public void onHideCustomView(){leaveFull();}
  });
  web.requestFocus();web.loadUrl(HOME);
  root.post(()->{x=root.getWidth()/2;y=root.getHeight()/2;notifyUser("Jun 銭 H96　 決定 選局　左 メニュー　右 見逃し");});
 }
 boolean block(Uri u){
  if("https".equals(u.getScheme())&&"player.sankuria.sbs".equalsIgnoreCase(u.getHost())&&(u.getPort()==-1||u.getPort()==443))return false;
  notifyUser("外部ページへの移動を停止しました");return true;
 }
 void leaveFull(){
  if(full==null)return;
  root.removeView(full);full=null;WebChromeClient.CustomViewCallback cb=done;done=null;cb.onCustomViewHidden();web.requestFocus();immersive();
 }
 void move(int dx,int dy){
  int w=root.getWidth(),h=root.getHeight();
  if(full==null&&(y+dy<0||y+dy>=h))web.scrollBy(0,dy*4);
  x=Math.max(2,Math.min(w-3,x+dx));y=Math.max(2,Math.min(h-3,y+dy));
  pointer.setX(x-pointer.getWidth()/2f);pointer.setY(y-pointer.getHeight()/2f);
  pointer.setVisibility(View.VISIBLE);timer();
 }
 void tap(){audio("manual");
  long t=SystemClock.uptimeMillis();View dest=full==null?web:full;
  for(int i=0;i<2;i++){
   MotionEvent e=MotionEvent.obtain(t,t+i,i,x,y,0);
   e.setSource(InputDevice.SOURCE_TOUCHSCREEN);dest.dispatchTouchEvent(e);e.recycle();
  }
  timer();
 }
 String channelsJs;
 String videoJs; int autoTicket; boolean wide,restoreWide,waiting,inList;
 void autoWide(){
  restoreWide=false;waiting=true;
  int ticket=++autoTicket;
  root.postDelayed(()->awaitVideo(ticket,0),450);
 }
 void awaitVideo(int ticket,int attempt){
  if(ticket!=autoTicket||wide||mouse||guide||loadingList||full!=null||isDestroyed()||isFinishing())return;
  web.evaluateJavascript(videoJs+"('playing')",raw->{
   if(ticket!=autoTicket||wide||mouse||guide||loadingList||full!=null||isDestroyed()||isFinishing())return;
   if("\"ready\"".equals(raw))wideScreen(true);
   else if(attempt<80)root.postDelayed(()->awaitVideo(ticket,attempt+1),500);else waiting=false;
  });
 }
 void suspendWide(){boolean restore=restoreWide||wide||waiting;autoTicket++;waiting=false;if(wide)wideScreen(false);restoreWide=restore;}
 void resumeWide(){if(restoreWide)autoWide();}

 void wideScreen(boolean enable){waiting=false;restoreWide=false;int ticket=++autoTicket;
  leaveFull();hide.run();wide=enable;
  web.evaluateJavascript(videoJs+(enable?"('wide')":"('exit')"),raw->{
   if(ticket==autoTicket&&enable&&!"\"on\"".equals(raw)){
    wide=false;notifyUser("先に局を選択してください");
   }else if(ticket==autoTicket&&enable&&showHelp){showHelp=false;replayHelp();
   }
  });
 }
 boolean loadingList=false;
 void listChannels(int step){audio("manual");
  suspendWide();leaveFull();hide.run();guide=false;ready=false;loadingList=true;
  int token=++generation;
  readChannels(token,step,0);
 }
 void readChannels(int token,int step,int attempt){
  if(token!=generation||isDestroyed()||isFinishing())return;
  web.evaluateJavascript(channelsJs+(attempt==0?"('open')":"('read')"),raw->{
   if(token!=generation||isDestroyed()||isFinishing())return;
   if("\"wait\"".equals(raw)&&attempt<10){
    root.postDelayed(()->readChannels(token,step,attempt+1),220);return;
   }
   loadingList=false;
   if("\"start\"".equals(raw)){autoWide();notifyUser("接続中　局が表示されたら決定で選局");return;}
   try{
    org.json.JSONObject obj=new org.json.JSONObject(raw==null?"":raw);
    org.json.JSONArray rows=obj.getJSONArray("labels");
    String[] names=new String[rows.length()];
    for(int i=0;i<names.length;i++)names[i]=rows.getString(i);
    int selected=Math.max(0,Math.min(names.length-1,obj.getInt("current")+step));
    AlertDialog dialog=new AlertDialog.Builder(this)
     .setTitle("選局　上下で移動　左右で8局　決定で再生")
     .setSingleChoiceItems(names,selected,(d,i)->{
       d.dismiss();
       web.evaluateJavascript(channelsJs+"("+i+")",ok->{
        if("true".equals(ok)){replay=showHelp=false;autoWide();}else notifyUser("局一覧が変わりました。もう一度決定してください");
       });
     }).setOnCancelListener(d->{web.evaluateJavascript(channelsJs+"('cancel')",null);resumeWide();}).create();
    ListView list=dialog.getListView();
    dialog.setOnKeyListener((d,k,e)->{
     if(k!=21&&k!=22)return false;
     if(e.getAction()==KeyEvent.ACTION_DOWN){
      int pos=list.getSelectedItemPosition();
      if(pos<0)pos=selected;
      list.setSelection(Math.max(0,Math.min(names.length-1,pos+(k==21?-8:8))));
     }
     return true;
    });
    inList=true;dialog.setOnDismissListener(d->inList=false);dialog.show();list.requestFocus();list.setSelection(selected);
   }catch(org.json.JSONException ex){
    web.evaluateJavascript(channelsJs+"('cancel')",null);
    resumeWide();notifyUser("一覧を取得できません。左でメニュー → カーソル操作");
   }
  });
 }
 String audioScript;
 int audioMode;
 String audioLabel(){return new String[]{"切（計測のみ）","逆戻りのみ","逆戻り＋再開時"}[audioMode];}
 void audio(String action){
  if(web==null||audioScript==null)return;
  web.evaluateJavascript(audioScript+"("+audioMode+",'"+action+"')",result->{
   if(!action.equals("info")||isFinishing()||isDestroyed())return;
   String report;
   try{report=new org.json.JSONArray("["+result+"]").getString(0);}
   catch(Exception e){report="読込中";}
   new AlertDialog.Builder(this).setTitle("音声診断　"+audioLabel()).setMessage(report)
   .setNegativeButton("閉じる",null).setPositiveButton("設定変更",(d,i)->{
    new AlertDialog.Builder(this).setTitle("音声の繰り返し対策")
    .setSingleChoiceItems(new String[]{"切（計測のみ）","再生位置が少し戻ったときだけ消音","逆戻り＋読み込み再開時に約0.13秒消音"},audioMode,(dialog,n)->{
     audioMode=n;getPreferences(MODE_PRIVATE).edit().putInt("audioMode",n).apply();
     dialog.dismiss();audio("init");notifyUser("音声対策　"+audioLabel());
    }).show();
   }).show();
  });
 }
 boolean replay;
 boolean showHelp;
 void replayHelp(){
  hint.setGravity(Gravity.CENTER);
  notifyUser("← 10秒戻し　　↓ 再生 / 一時停止　　→ 30秒送り\n左右長押しで連続　　↑ メニュー　　OK 選局");
  root.removeCallbacks(hide);root.postDelayed(hide,5000);
 }
 int held, count;
 void stopHold(){held=0;if(root!=null)root.removeCallbacks(repeatSeek);}
 final Runnable repeatSeek=new Runnable(){
  public void run(){
   if(held==0||!hasWindowFocus()||guide||loadingList||isFinishing()||isDestroyed()||count>=10){stopHold();return;}
   count++;media(held==21?"-10":"30");
   root.postDelayed(this,650);
  }
 };
 String mediaJs;
 int mediaId;
 void media(String action){if(action.equals("30")||action.equals("-10"))audio("manual");
  if(guide||loadingList){notifyUser("戻るで一覧を閉じてから操作してください");return;}
  showHelp=false;final int id=++mediaId;
  web.evaluateJavascript(mediaJs+"('"+action+"')",raw->{
   if(id!=mediaId||isDestroyed()||isFinishing())return;
   String r=raw==null?"":raw.replace("\"","");
   if(r.equals("resume")){root.postDelayed(()->{if(id==mediaId&&!isDestroyed()&&!isFinishing())media("status");},600);return;}
   if(!r.startsWith("seek "))stopHold();
   if(r.startsWith("seek ")){
    String n=r.substring(5);
    notifyUser((n.startsWith("-")?"◀◀  "+n.substring(1)+"秒戻し":n+"秒送り  ▶▶")+(count>1?"　"+count+"回目":"　長押しで連続"));
    root.removeCallbacks(hide);root.postDelayed(hide,1500);
   }else if(r.equals("live")){replay=false;notifyUser("ライブ　OK 選局　左 メニュー　右 見逃し");}
   else if(r.equals("edge"))notifyUser("移動できる範囲の端です");
   else if(r.equals("paused"))notifyUser("一時停止");
   else if(r.equals("playing"))notifyUser("再生");
   else if(r.equals("wait"))notifyUser("まだ移動できません。読み込み後に再試行してください");
   else if(r.equals("missing"))notifyUser("動画を選択してください");
   else notifyUser("操作できませんでした。再生画面を確認してください");
  });
 }
 void options(){stopHold();
  if(loadingList){generation++;loadingList=false;web.evaluateJavascript(channelsJs+"('cancel')",null);}
  new AlertDialog.Builder(this).setTitle("Jun 銭 H96   1.0.0").setItems(new String[]{
   "ライブ放送に戻る","リモコンの使い方・端末情報","音声診断・設定　"+audioLabel(),"チャンネル一覧","キャッチアップ（見逃し）","一時停止 / 再生",mouse?"リモコン操作に戻る":"カーソル操作（戻るキーで解除）","再読み込み","トップに戻る","終了",wide?"全画面を解除":"全画面にする"},(d,i)->{
    if(i==1){new AlertDialog.Builder(this).setTitle("Jun 銭 H96　1.0.0").setMessage(
    "ライブ　OK 選局　右 見逃し　左 メニュー\n見逃し　左 10秒戻し　右 30秒送り\n下 再生・一時停止　上 メニュー　OK 選局\n一覧　上下 選択　左右 8件移動　OK 決定\n\n"+Build.MODEL+"　Android "+Build.VERSION.RELEASE+"　API "+Build.VERSION.SDK_INT+"\n"+web.getSettings().getUserAgentString()).setPositiveButton("閉じる",null).show();return;}
    if(i==2){audio("info");return;}
    if(i==0){mouse=false;requestGuide(true);return;}i-=3;
    if(guide){guide=false;ready=false;guideAction("close");}
    if(i==0){mouse=false;listChannels(0);}
    if(i==1){mouse=false;requestGuide(false);}if(i==2){media("toggle");return;}
    if(i==3){if(!mouse)suspendWide();mouse=!mouse;hide.run();if(mouse)move(0,0);else {web.requestFocus();resumeWide();}}
    if(i==4){leaveFull();web.reload();}
    if(i==5){leaveFull();web.loadUrl(HOME);}
    if(i==6)finish();
    if(i==7){mouse=false;wideScreen(!wide);}
   }).show();
 }
 public boolean dispatchKeyEvent(KeyEvent e){
  if(web==null)return super.dispatchKeyEvent(e);
  int k=e.getKeyCode();boolean down=e.getAction()==KeyEvent.ACTION_DOWN;
  if(!down&&k==held){stopHold();return true;}
  if(down&&k!=held)stopHold();
  if(k==KeyEvent.KEYCODE_MENU){if(down&&e.getRepeatCount()==0)options();return true;}
  if(guide&&((k>=19&&k<=23)||k==66)){
   if(down&&(e.getRepeatCount()==0||(k<23&&e.getRepeatCount()%3==0))){
    String action=k==19?"up":k==20?"down":k==21?"left":k==22?"right":"play";
    if(ready)guideAction(action);
   }
   return true;
  }
  if(!mouse&&!guide&&(k==KeyEvent.KEYCODE_CHANNEL_UP||k==KeyEvent.KEYCODE_CHANNEL_DOWN||k==KeyEvent.KEYCODE_PAGE_UP||k==KeyEvent.KEYCODE_PAGE_DOWN)){
   if(down&&e.getRepeatCount()==0&&!loadingList)listChannels(k==KeyEvent.KEYCODE_CHANNEL_UP||k==KeyEvent.KEYCODE_PAGE_UP?-1:1);
   return true;
  }
  if(!mouse&&replay&&k>=19&&k<=22){
   if(down&&e.getRepeatCount()==0&&!loadingList){
    if(k==19)options();else if(k==20)media("toggle");
    else{stopHold();held=k;count=1;media(k==21?"-10":"30");root.postDelayed(repeatSeek,750);}
   }
   return true;
  }
  if(!mouse&&((k>=19&&k<=23)||k==66)){
   if(down&&e.getRepeatCount()==0){
    if(k==21||k==19)options();
    else if(!loadingList){
     if(k==22)requestGuide(false);
     else listChannels(0);
    }
   }
   return true;
  }
  if(mouse){
   if(k>=19&&k<=22){
    if(down){int a=Math.max(4,root.getWidth()/(e.getRepeatCount()>6?38:130));move(k==21?-a:k==22?a:0,k==19?-a:k==20?a:0);}
    return true;
   }
   if(k==23||k==66){if(down&&e.getRepeatCount()==0){if(pointer.getVisibility()!=View.VISIBLE)move(0,0);else tap();}return true;}
  }
  return super.dispatchKeyEvent(e);
 }
 public void onBackPressed(){stopHold();
 if(loadingList){generation++;loadingList=false;web.evaluateJavascript(channelsJs+"('cancel')",null);resumeWide();return;}
 if(mouse){mouse=false;resumeWide();hide.run();notifyUser("リモコン操作　左 メニュー　決定 選局　右 見逃し");return;}
 if(guide){guide=false;hide.run();guideAction("close");resumeWide();return;}if(wide){wideScreen(false);return;}if(full!=null)leaveFull();else if(web!=null&&web.canGoBack())web.goBack();else finish();}
 protected void onPause(){stopHold();mediaId++;audio("stop");if(web!=null){web.evaluateJavascript("document.querySelectorAll('video,audio').forEach(function(v){v.pause()})",null);web.onPause();}super.onPause();}
 protected void onResume(){super.onResume();if(web!=null)web.onResume();audio("init");}
 protected void onDestroy(){root.removeCallbacks(hide);if(web!=null){leaveFull();root.removeView(web);web.destroy();}super.onDestroy();}
}