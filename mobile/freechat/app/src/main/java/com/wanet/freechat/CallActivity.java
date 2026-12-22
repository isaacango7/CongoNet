package com.wanet.freechat;

import android.Manifest;
import android.animation.ValueAnimator;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Full-screen, lock-screen call presentation for native audio calls. */
public class CallActivity extends Activity {
    private String id="",name="Contact",threadId="";
    private Local db;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private TextView state,timer,nameView,avatarLetters;
    private ImageView avatarPhoto;
    private LinearLayout controls;
    private VoiceWave wave;
    private ToneGenerator ringback;
    private ValueAnimator halo;
    private boolean resumed,starting,accepting,showingEnded;
    private String rendered="";
    private JSONObject call;
    private final Runnable tick=new Runnable(){public void run(){refresh();if(resumed)ui.postDelayed(this,350);}};

    @Override public void onCreate(Bundle saved){super.onCreate(saved);if(!Api.restore(this)){finish();return;}db=new Local(this);id=getIntent().getStringExtra("call");if(id==null||id.isEmpty()){finish();return;}setShowWhenLocked(true);setTurnScreenOn(true);getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);build();SyncService.start(this);}
    @Override public void onResume(){super.onResume();resumed=true;refresh();ui.removeCallbacks(tick);ui.post(tick);}
    @Override public void onPause(){resumed=false;ui.removeCallbacks(tick);super.onPause();}
    @Override public void onNewIntent(Intent i){super.onNewIntent(i);setIntent(i);String next=i.getStringExtra("call");if(next!=null&&!next.equals(id)){stopRingback();id=next;rendered="";call=null;starting=false;accepting=false;showingEnded=false;}}

    private int dp(float n){return Ui.dp(this,n);}
    private boolean dark(){return true;}
    private int ink(){return Ui.primary(this);}
    private int muted(){return Ui.secondary(this);}
    private void build(){
        LinearLayout root=Ui.col(this);
        int[] colors=dark()?new int[]{Color.rgb(8,15,21),Color.rgb(15,27,32),Color.rgb(12,17,24)}:new int[]{Color.rgb(247,249,249),Color.rgb(233,242,241),Color.rgb(246,248,249)};
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,colors));Ui.insets(this,root);Ui.darkBars(this,root);setContentView(root);
        LinearLayout top=Ui.row(this);top.setPadding(dp(12),dp(5),dp(20),dp(4));Ui.Icon back=Ui.icon(this,"back","Réduire l’appel",this::finish);back.tint(ink());top.addView(back);TextView brand=Ui.text(this,"FreeChat  ·  Appel audio",15,muted());brand.setPadding(dp(8),0,0,0);top.addView(brand);root.addView(top);
        LinearLayout center=Ui.col(this);center.setGravity(Gravity.CENTER);center.setPadding(dp(24),dp(16),dp(24),dp(12));root.addView(center,new LinearLayout.LayoutParams(-1,0,1));
        FrameLayout portrait=new FrameLayout(this);int portraitSize=dp(158);LinearLayout.LayoutParams portraitLp=new LinearLayout.LayoutParams(portraitSize,portraitSize);portraitLp.bottomMargin=dp(27);center.addView(portrait,portraitLp);
        View ring=new View(this);GradientDrawable outline=new GradientDrawable();outline.setShape(GradientDrawable.OVAL);outline.setColor(Color.TRANSPARENT);outline.setStroke(dp(2),Color.rgb(0,176,145));ring.setBackground(outline);portrait.addView(ring,new FrameLayout.LayoutParams(-1,-1));
        FrameLayout photoFrame=new FrameLayout(this);photoFrame.setBackground(Ui.shape(this,dark()?Color.rgb(34,49,51):Color.rgb(219,232,229),100));photoFrame.setClipToOutline(true);FrameLayout.LayoutParams photoLp=new FrameLayout.LayoutParams(dp(142),dp(142),Gravity.CENTER);portrait.addView(photoFrame,photoLp);
        avatarLetters=Ui.text(this,"FC",42,Color.rgb(0,128,105));avatarLetters.setGravity(Gravity.CENTER);avatarLetters.setTypeface(null,android.graphics.Typeface.BOLD);photoFrame.addView(avatarLetters,new FrameLayout.LayoutParams(-1,-1));
        avatarPhoto=new ImageView(this);avatarPhoto.setScaleType(ImageView.ScaleType.CENTER_CROP);photoFrame.addView(avatarPhoto,new FrameLayout.LayoutParams(-1,-1));
        halo=ValueAnimator.ofFloat(.94f,1.13f);halo.setDuration(1500);halo.setRepeatCount(ValueAnimator.INFINITE);halo.setRepeatMode(ValueAnimator.REVERSE);halo.addUpdateListener(v->{float scale=(float)v.getAnimatedValue();ring.setScaleX(scale);ring.setScaleY(scale);ring.setAlpha(.35f+(.65f*((scale-.94f)/.19f)));});halo.start();
        nameView=Ui.text(this,name,29,ink());nameView.setGravity(Gravity.CENTER);nameView.setTypeface(null,android.graphics.Typeface.BOLD);nameView.setMaxLines(2);nameView.setPadding(0,0,0,dp(9));center.addView(nameView);
        state=Ui.text(this,"Connexion à WanetLink…",16,muted());state.setGravity(Gravity.CENTER);center.addView(state);
        timer=Ui.text(this,"",14,muted());timer.setGravity(Gravity.CENTER);timer.setPadding(0,dp(12),0,0);center.addView(timer);
        wave=new VoiceWave();LinearLayout.LayoutParams waveLp=new LinearLayout.LayoutParams(dp(160),dp(42));waveLp.topMargin=dp(22);center.addView(wave,waveLp);
        controls=Ui.row(this);controls.setGravity(Gravity.CENTER);controls.setPadding(dp(12),dp(10),dp(12),dp(28));root.addView(controls);
    }
    private void updateAvatar(){if(db==null||call==null)return;threadId=call.optString("thread_id");JSONObject thread=db.thread(threadId);name=db.title(thread);if(nameView!=null)nameView.setText(name);if(avatarLetters!=null)avatarLetters.setText(name.isEmpty()?"?":name.substring(0,1).toUpperCase(java.util.Locale.ROOT));JSONArray people=thread.optJSONArray("members");for(int i=0;people!=null&&i<people.length();i++){JSONObject peer=people.optJSONObject(i);if(peer!=null&&!Api.user.equals(peer.optString("id"))){Avatars.load(this,peer,avatarPhoto);break;}}}
    private void action(String icon,String label,int fill,Runnable action){LinearLayout box=Ui.col(this);box.setGravity(Gravity.CENTER);Ui.Icon button=Ui.icon(this,icon,label,action);button.tint(Color.WHITE);button.setBackground(Ui.shape(this,fill,40));box.addView(button,new LinearLayout.LayoutParams(dp(62),dp(62)));TextView caption=Ui.text(this,label,11,ink());caption.setGravity(Gravity.CENTER);caption.setPadding(0,dp(8),0,0);box.addView(caption);LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);controls.addView(box,lp);}
    private void updateActions(boolean incoming,boolean connected,String key){if(key.equals(rendered))return;rendered=key;controls.removeAllViews();if(showingEnded){action("close","Fermer",Ui.GREEN,this::finish);return;}if(incoming){action("end","Refuser",Color.rgb(218,66,75),()->end("declined"));action("call","Décrocher",Color.rgb(0,175,113),this::accept);return;}if(connected){action(AudioService.muted?"mute":"mic",AudioService.muted?"Micro coupé":"Muet",dark()?Color.rgb(37,51,55):Color.rgb(75,93,91),()->{AudioService.muted=!AudioService.muted;refresh();});action("video","Vidéo",dark()?Color.rgb(0,87,73):Color.rgb(0,142,112),this::switchToVideo);action("speaker",AudioService.speaker?"Haut-parleur":"Écouteur",dark()?Color.rgb(37,51,55):Color.rgb(75,93,91),()->{AudioService.route(this,!AudioService.speaker);refresh();});}action("end",connected?"Raccrocher":"Annuler",Color.rgb(220,55,69),()->end("ended"));}
    private void refresh(){try{JSONArray list=new JSONArray(db.get("calls","[]"));for(int i=0;i<list.length();i++){JSONObject candidate=list.getJSONObject(i);if(candidate.optString("id").equals(id)){if(call==null||!"accepted".equals(call.optString("state"))||!"ringing".equals(candidate.optString("state")))call=candidate;break;}}
        if(call==null){state.setText("Connexion à WanetLink…");return;}
        if(!"video".equals(call.optString("mode"))){stopRingback();if(!id.equals(RtcActivity.active)){startActivity(new Intent(this,RtcActivity.class).putExtra("call",id).putExtra("audioOnly",true).addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));}finish();return;}
        updateAvatar();String s=call.optString("state");boolean incoming="ringing".equals(s)&&Api.user.equals(call.optString("callee_id"));boolean outgoing="ringing".equals(s)&&!incoming;boolean connected="accepted".equals(s);
        if("ended".equals(s)||"declined".equals(s)){stopRingback();showingEnded=true;state.setText("declined".equals(s)?"Appel refusé":AudioService.error.isEmpty()?"Appel terminé":AudioService.error);timer.setText("");updateActions(false,false,s+AudioService.error);return;}
        boolean calleeOnline=call.optBoolean("callee_online",false);if(outgoing&&calleeOnline)startRingback();else stopRingback();
        if(incoming)state.setText("Appel audio entrant");else if(outgoing)state.setText(calleeOnline?"Appel en cours":"Appel");else state.setText(AudioService.status==null?"Connexion audio…":AudioService.status);
        timer.setText(AudioService.connectedAt==0?"":duration(SystemClock.elapsedRealtime()-AudioService.connectedAt));wave.setActive(connected||outgoing&&calleeOnline);wave.setLevel(AudioService.audioLevel);
        if(connected&&AudioService.callId.isEmpty()&&!starting&&resumed)startAudio();
        updateActions(incoming,connected,s+incoming+connected+AudioService.muted+AudioService.speaker+calleeOnline);
    }catch(Exception ignored){if(state!=null)state.setText("Connexion à WanetLink…");}}
    private void startRingback(){if(ringback!=null)return;try{ringback=new ToneGenerator(AudioManager.STREAM_VOICE_CALL,72);ringback.startTone(ToneGenerator.TONE_SUP_RINGTONE,-1);}catch(RuntimeException ignored){stopRingback();}}
    private void stopRingback(){if(ringback!=null){try{ringback.stopTone();ringback.release();}catch(Exception ignored){}ringback=null;}}
    private static String duration(long ms){long sec=ms/1000;return String.format(java.util.Locale.ROOT,"%02d:%02d",sec/60,sec%60);}
    private boolean permission(){if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)return true;requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},42);return false;}
    private void accept(){if(accepting||!permission())return;accepting=true;state.setText("Connexion audio…");io.execute(()->{try{Api.request("/api/call-state",Api.obj("call_id",id,"state","accepted"));ui.post(()->{try{call.put("state","accepted");}catch(Exception ignored){}getSystemService(NotificationManager.class).cancel(id.hashCode());startAudio();refresh();});}catch(Exception e){ui.post(()->{accepting=false;Toast.makeText(this,e.getMessage(),Toast.LENGTH_LONG).show();});}});}
    private void startAudio(){if(!resumed||starting||!permission())return;starting=true;try{startForegroundService(new Intent(this,AudioService.class).putExtra("call",id).putExtra("label",name));}catch(RuntimeException e){starting=false;state.setText("Autorisez le microphone pour cet appel");}}
    private void switchToVideo(){if(checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED){requestPermissions(new String[]{Manifest.permission.CAMERA},71);Toast.makeText(this,"Autorisez la caméra puis touchez Vidéo à nouveau.",Toast.LENGTH_LONG).show();return;}stopService(new Intent(this,AudioService.class));io.execute(()->{try{Api.request("/api/call-state",Api.obj("call_id",id,"state","ended"));JSONObject next=Api.request("/api/call",Api.obj("thread_id",threadId,"mode","video"));ui.post(()->startActivity(new Intent(this,RtcActivity.class).putExtra("call",next.optString("id"))));}catch(Exception e){ui.post(()->Toast.makeText(this,"Appel vidéo indisponible : "+e.getMessage(),Toast.LENGTH_LONG).show());}});}
    private void end(String state){stopRingback();stopService(new Intent(this,AudioService.class));io.execute(()->{try{Api.request("/api/call-state",Api.obj("call_id",id,"state",state));}catch(Exception ignored){}});finish();}
    @Override public void onBackPressed(){finish();}
    @Override public void onDestroy(){stopRingback();ui.removeCallbacks(tick);if(halo!=null)halo.cancel();io.shutdown();super.onDestroy();}

    private final class VoiceWave extends View {
        private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);private boolean active;private float phase,level;
        private final Runnable frame=new Runnable(){public void run(){phase+=.22f;invalidate();if(active)postDelayed(this,55);}};
        VoiceWave(){super(CallActivity.this);paint.setColor(Color.rgb(0,178,143));paint.setStrokeWidth(dp(3));paint.setStrokeCap(Paint.Cap.ROUND);setLayerType(View.LAYER_TYPE_SOFTWARE,null);}
        void setActive(boolean value){if(active==value)return;active=value;removeCallbacks(frame);if(active)post(frame);else invalidate();}
        void setLevel(float value){level=Math.max(0,Math.min(1,value));}
        @Override protected void onDraw(Canvas c){super.onDraw(c);float w=getWidth(),h=getHeight(),step=w/17f;for(int i=0;i<17;i++){float envelope=1-Math.abs(i-8)/10f;float pulse=active?(float)(.5+.5*Math.sin(phase+i*.63)):0;float height=Math.max(dp(4),h*(.1f+envelope*(.13f+pulse*.32f+level*.65f)));float x=step*(i+.5f);c.drawLine(x,(h-height)/2,x,(h+height)/2,paint);}}
    }
}
