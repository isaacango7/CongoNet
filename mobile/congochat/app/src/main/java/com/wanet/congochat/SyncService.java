package com.wanet.congochat;
import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.os.*;
import org.json.*;
import java.util.*;

public class SyncService extends Service {
    static volatile boolean visible=false;static volatile String opened="",state="Connexion à CongoNet…";
    private volatile boolean running;private Thread worker,sender;private Local db;private final Set<String> ringing=new HashSet<>();
    static final String UPDATE="com.wanet.congochat.UPDATE";
    static void start(Context c){if(!Api.token.isEmpty())c.startForegroundService(new Intent(c,SyncService.class));}
    static void channels(Context c){NotificationManager n=c.getSystemService(NotificationManager.class);
        n.createNotificationChannel(new NotificationChannel("connection","Connexion CongoNet",NotificationManager.IMPORTANCE_LOW));
        NotificationChannel messages=new NotificationChannel("messages","Messages",NotificationManager.IMPORTANCE_HIGH);messages.enableVibration(true);n.createNotificationChannel(messages);
        NotificationChannel calls=new NotificationChannel("calls","Appels",NotificationManager.IMPORTANCE_HIGH);calls.setSound(android.provider.Settings.System.DEFAULT_RINGTONE_URI,new android.media.AudioAttributes.Builder().setUsage(android.media.AudioAttributes.USAGE_NOTIFICATION_RINGTONE).build());calls.enableVibration(true);n.createNotificationChannel(calls);}
    static PendingIntent open(Context c,String tid,String call){Intent i=new Intent(c,call.isEmpty()?MainActivity.class:CallActivity.class).putExtra("thread",tid).putExtra("call",call).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);return PendingIntent.getActivity(c,(tid+call).hashCode(),i,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);}
    Notification connection(){return new Notification.Builder(this,"connection").setSmallIcon(R.drawable.ic_congochat).setContentTitle("CongoChat · CongoNet").setContentText(state).setContentIntent(open(this,"","")).setOngoing(true).setOnlyAlertOnce(true).build();}
    public void onCreate(){super.onCreate();channels(this);Api.restore(this);if(Api.token.isEmpty()){stopSelf();return;}db=new Local(this);if(Build.VERSION.SDK_INT>=34)startForeground(1,connection(),ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING);else startForeground(1,connection());running=true;worker=new Thread(this::loop,"CongoChat-sync");worker.start();sender=new Thread(()->{while(running&&!Api.token.isEmpty()&&Api.user.equals(db.owner)){try{db.flush();db.flushPosts();}catch(Exception ignored){}try{Thread.sleep(1000);}catch(InterruptedException e){break;}}},"CongoChat-outbox");sender.start();}
    public int onStartCommand(Intent i,int flags,int id){return START_STICKY;}
    void loop(){while(running&&!Api.token.isEmpty()&&Api.user.equals(db.owner)){
        try{JSONObject r=Api.request("/api/sync?cursor="+db.cursor(),null);if(!running||!Api.user.equals(db.owner)||!r.getJSONObject("user").getString("id").equals(db.owner))break;List<JSONObject> news=db.apply(r);state="Connecté au réseau CongoNet";
            for(JSONObject m:news){String tid=m.optString("thread_id");if(visible&&opened.equals(tid)){db.read(tid);continue;}if(!db.get("mute-"+tid,"false").equals("true")&&m.isNull("deleted_at"))notifyMessage(m);}
            if(visible)Api.request("/api/presence",Api.obj("thread_id",opened));
            JSONArray calls=r.getJSONArray("calls");Set<String> active=new HashSet<>();for(int j=0;j<calls.length();j++){JSONObject call=calls.getJSONObject(j);String id=call.getString("id");if(call.optString("state").equals("ringing")&&call.optString("callee_id").equals(Api.user)){active.add(id);if(ringing.add(id))incoming(call);}}
            for(String id:new HashSet<>(ringing))if(!active.contains(id)){getSystemService(NotificationManager.class).cancel(id.hashCode());ringing.remove(id);}

        }catch(Api.Failure e){state=e.status==401?"Reconnectez votre compte Wanet":e.getMessage();if(e.status==401){running=false;}}
        catch(Exception e){state="En attente de CongoNet · envois conservés";}
        getSystemService(NotificationManager.class).notify(1,connection());sendBroadcast(new Intent(UPDATE).setPackage(getPackageName()));
        try{Thread.sleep(1800);}catch(InterruptedException e){break;}
    }}
    void notifyMessage(JSONObject m){String tid=m.optString("thread_id");String title=db.title(db.thread(tid));String text=m.optString("body");if(text.isEmpty())text=m.optString("filename","Pièce jointe");
        Intent reply=new Intent(this,ReplyReceiver.class).setAction("reply").putExtra("thread",tid).putExtra("user",Api.user);
        PendingIntent pi=PendingIntent.getBroadcast(this,tid.hashCode(),reply,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_MUTABLE);
        Notification.Action action=new Notification.Action.Builder(android.graphics.drawable.Icon.createWithResource(this,R.drawable.ic_congochat),"Répondre",pi).addRemoteInput(new RemoteInput.Builder("reply").setLabel("Votre message").build()).setAllowGeneratedReplies(true).build();
        Intent read=new Intent(this,ReplyReceiver.class).setAction("read").putExtra("thread",tid).putExtra("user",Api.user);
        Person self=new Person.Builder().setName("Vous").build();Person sender=new Person.Builder().setName(m.optJSONObject("sender")==null?title:Local.name(m.optJSONObject("sender"))).setKey(m.optString("sender_id")).build();
        Notification.MessagingStyle style=new Notification.MessagingStyle(self).setConversationTitle(title).setGroupConversation(db.thread(tid).optString("kind").equals("group"));style.addMessage(text,m.optLong("created_at")*1000,sender);
        Notification n=new Notification.Builder(this,"messages").setSmallIcon(R.drawable.ic_congochat).setStyle(style).setContentTitle(title).setContentText(text).setCategory(Notification.CATEGORY_MESSAGE).setVisibility(Notification.VISIBILITY_PRIVATE).setContentIntent(open(this,tid,"")).setAutoCancel(true).addAction(action).addAction(new Notification.Action.Builder(null,"Marquer comme lu",PendingIntent.getBroadcast(this,tid.hashCode()+1,read,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE)).build()).build();getSystemService(NotificationManager.class).notify(tid.hashCode(),n);
    }
    void incoming(JSONObject call){String id=call.optString("id"),tid=call.optString("thread_id");PendingIntent open=open(this,tid,id);
        Intent decline=new Intent(this,ReplyReceiver.class).setAction("decline").putExtra("call",id).putExtra("user",Api.user);
        PendingIntent reject=PendingIntent.getBroadcast(this,id.hashCode(),decline,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        String callerName=db.title(db.thread(tid));Notification.Builder builder=new Notification.Builder(this,"calls").setSmallIcon(R.drawable.ic_congochat).setContentTitle(callerName).setContentText(call.optString("mode").equals("video")?"Appel vidéo CongoChat":"Appel audio CongoChat").setCategory(Notification.CATEGORY_CALL).setVisibility(Notification.VISIBILITY_PRIVATE).setOngoing(true).setTimeoutAfter(60000).setContentIntent(open).setFullScreenIntent(open,true);
        if(Build.VERSION.SDK_INT>=31){Person person=new Person.Builder().setName(callerName).setImportant(true).build();builder.setStyle(Notification.CallStyle.forIncomingCall(person,reject,open).setIsVideo("video".equals(call.optString("mode"))));}
        else builder.addAction(new Notification.Action.Builder(null,"Décrocher",open).build()).addAction(new Notification.Action.Builder(null,"Refuser",reject).build());
        getSystemService(NotificationManager.class).notify(id.hashCode(),builder.build());
    }
    public void onDestroy(){running=false;if(worker!=null)worker.interrupt();if(sender!=null)sender.interrupt();super.onDestroy();}
    public IBinder onBind(Intent i){return null;}
}
