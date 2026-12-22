package com.wanet.congochat;
import android.content.Context;import android.os.*;import org.json.JSONObject;import java.io.*;import java.util.concurrent.*;import javax.net.ssl.HttpsURLConnection;

final class Transfers {
 static final class State {volatile long done,total;volatile String label="Préparation…",error="";volatile boolean cancelled,finished;volatile HttpsURLConnection connection;int percent(){return finished&&error.isEmpty()?100:total<=0?0:(int)Math.min(99,done*100/total);}}
 static final ConcurrentHashMap<String,State> states=new ConcurrentHashMap<>();static final ExecutorService executor=Executors.newFixedThreadPool(2);
 static State start(String key,long total,String label,HttpsURLConnection c){State s=new State();s.total=total;s.label=label;s.connection=c;states.put(key,s);return s;}
 static void progress(State s,long count)throws IOException{if(s.cancelled)throw new IOException("Transfert annulé");s.done=count;}
 static void cancel(String key){State s=states.get(key);if(s!=null){s.cancelled=true;s.error="Annulé · touchez pour réessayer";if(s.connection!=null)s.connection.disconnect();}}
 interface Complete {void done(File file,Exception error);}
 static void download(Context c,Local db,JSONObject m,Complete callback){String key=m.optString("id");State existing=states.get(key);if(existing!=null&&!existing.finished)return;State reserved=new State();states.put(key,reserved);Handler main=new Handler(Looper.getMainLooper());executor.execute(()->{File file=new File(db.directory(),key);Exception error=null;try{if(reserved.cancelled)throw new IOException("Téléchargement annulé");Api.download(key,m.optString("sha256"),file,reserved);if(reserved.cancelled)throw new IOException("Téléchargement annulé");if(!Api.user.equals(db.owner))throw new IOException("Compte déconnecté");db.downloaded(m,file);}catch(Exception e){error=e;State s=states.get(key);if(s!=null)s.error=e.getMessage()==null?"Téléchargement interrompu":e.getMessage();}State s=states.get(key);if(s!=null)s.finished=true;Exception result=error;main.post(()->callback.done(file,result));});}
}
