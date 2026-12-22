package com.wanet.congochat;
import android.content.*;
import android.database.*;
import android.database.sqlite.*;
import org.json.*;
import java.io.*;
import java.util.*;

final class Local extends SQLiteOpenHelper {
    final String owner;final Context context;
    Local(Context c){super(c,"congochat-"+Api.hash(Api.user).substring(0,20)+".db",null,2);owner=Api.user;context=c.getApplicationContext();setWriteAheadLoggingEnabled(true);}
    public void onCreate(SQLiteDatabase d){d.execSQL("CREATE TABLE messages(id TEXT PRIMARY KEY,tid TEXT,client TEXT,json TEXT,path TEXT DEFAULT '',is_read INTEGER DEFAULT 0,star INTEGER DEFAULT 0)");d.execSQL("CREATE INDEX message_thread ON messages(tid)");d.execSQL("CREATE TABLE threads(id TEXT PRIMARY KEY,json TEXT)");d.execSQL("CREATE TABLE kv(k TEXT PRIMARY KEY,v TEXT)");d.execSQL("CREATE TABLE outbox(id TEXT PRIMARY KEY,json TEXT)");d.execSQL("CREATE TABLE acks(id TEXT PRIMARY KEY,json TEXT)");d.execSQL("CREATE TABLE social_outbox(id TEXT PRIMARY KEY,json TEXT)");}
    public void onUpgrade(SQLiteDatabase d,int a,int b){if(a<2)d.execSQL("CREATE TABLE IF NOT EXISTS social_outbox(id TEXT PRIMARY KEY,json TEXT)");}
    synchronized String get(String key,String def){try(Cursor c=getReadableDatabase().rawQuery("SELECT v FROM kv WHERE k=?",new String[]{key})){return c.moveToFirst()?c.getString(0):def;}}
    synchronized void put(String key,String value){ContentValues v=new ContentValues();v.put("k",key);v.put("v",value);getWritableDatabase().insertWithOnConflict("kv",null,v,SQLiteDatabase.CONFLICT_REPLACE);}
    synchronized long cursor(){return Long.parseLong(get("cursor","0"));}
    File directory(){File f=new File(context.getFilesDir(),"media/"+Api.hash(owner).substring(0,20));f.mkdirs();return f;}
    synchronized boolean merge(JSONObject m)throws JSONException{
        String id=m.getString("id"),client=m.optString("client_id");JSONObject old=null;String path="";int read=0,star=0;
        try(Cursor c=getReadableDatabase().rawQuery("SELECT json,path,is_read,star FROM messages WHERE id=? OR id=? ORDER BY id=? DESC LIMIT 1",new String[]{id,m.optString("sender_id").equals(owner)?"local-"+client:"",id})){if(c.moveToFirst()){old=new JSONObject(c.getString(0));path=c.getString(1);read=c.getInt(2);star=c.getInt(3);}}
        boolean fresh=old==null;
        if(old!=null&&m.optString("body").isEmpty()&&!m.optBoolean("local")&&m.isNull("deleted_at"))m.put("body",old.optString("body"));
        if(!m.isNull("deleted_at")){m.put("body","");if(!path.isEmpty()){try(Cursor refs=getReadableDatabase().rawQuery("SELECT count(*) FROM messages WHERE path=? AND id<>?",new String[]{path,id})){if(refs.moveToFirst()&&refs.getInt(0)==0)new File(path).delete();}}path="";}
        m.remove("local");
        ContentValues v=new ContentValues();v.put("id",id);v.put("tid",m.getString("thread_id"));v.put("client",client);v.put("json",m.toString());v.put("path",path);v.put("is_read",read);v.put("star",star);
        if(!client.isEmpty()&&m.optString("sender_id").equals(owner))getWritableDatabase().delete("messages","id=? AND id<>?",new String[]{"local-"+client,id});
        getWritableDatabase().insertWithOnConflict("messages",null,v,SQLiteDatabase.CONFLICT_REPLACE);if(m.optString("sender_id").equals(owner)&&!id.startsWith("local-")&&!client.isEmpty()){getWritableDatabase().delete("outbox","id=?",new String[]{client});put("error-"+client,"");}return fresh;
    }
    synchronized List<JSONObject> apply(JSONObject response)throws JSONException{
        SQLiteDatabase d=getWritableDatabase();List<JSONObject> news=new ArrayList<>();d.beginTransaction();
        try{
            JSONArray ts=response.getJSONArray("threads");d.delete("threads",null,null);for(int i=0;i<ts.length();i++){JSONObject t=ts.getJSONObject(i);ContentValues v=new ContentValues();v.put("id",t.getString("id"));v.put("json",t.toString());d.insertWithOnConflict("threads",null,v,SQLiteDatabase.CONFLICT_REPLACE);}
            JSONArray es=response.getJSONArray("events");for(int i=0;i<es.length();i++){JSONObject m=es.getJSONObject(i).optJSONObject("message");if(m==null)continue;boolean fresh=merge(m);if(!m.optString("sender_id").equals(owner)){if(fresh)news.add(m);JSONArray receipts=m.optJSONArray("receipts");for(int k=0;receipts!=null&&k<receipts.length();k++){JSONObject r=receipts.getJSONObject(k);if(r.optString("user_id").equals(owner)&&r.isNull("delivered_at"))ack(m.optString("id"),false,false,"");}}}
            put("profile",response.getJSONObject("user").toString());put("statuses",response.getJSONArray("statuses").toString());put("calls",response.getJSONArray("calls").toString());put("blocks",response.getJSONArray("blocks").toString());put("cursor",response.get("cursor").toString());d.setTransactionSuccessful();
        }finally{d.endTransaction();}return news;
    }
    synchronized List<JSONObject> threads(){List<JSONObject> result=new ArrayList<>();try(Cursor c=getReadableDatabase().rawQuery("SELECT json FROM threads",null)){while(c.moveToNext())try{result.add(new JSONObject(c.getString(0)));}catch(Exception ignored){}}result.sort((a,b)->Long.compare(b.optLong("updated_at"),a.optLong("updated_at")));return result;}
    synchronized JSONObject thread(String id){try(Cursor c=getReadableDatabase().rawQuery("SELECT json FROM threads WHERE id=?",new String[]{id})){if(c.moveToFirst())return new JSONObject(c.getString(0));}catch(Exception ignored){}return Api.obj("id",id,"title","Discussion","members",new JSONArray());}
    synchronized List<JSONObject> messages(String tid){List<JSONObject> result=new ArrayList<>();try(Cursor c=getReadableDatabase().rawQuery("SELECT json,path,is_read,star FROM messages WHERE tid=? ORDER BY rowid",new String[]{tid})){while(c.moveToNext())try{JSONObject m=new JSONObject(c.getString(0));m.put("local_path",c.getString(1));m.put("is_read",c.getInt(2));m.put("star",c.getInt(3));result.add(m);}catch(Exception ignored){}}result.sort(Comparator.comparingLong(m->m.optLong("created_at")));return result;}
    synchronized int unread(String tid){try(Cursor c=getReadableDatabase().rawQuery("SELECT json FROM messages WHERE tid=? AND is_read=0",new String[]{tid})){int n=0;while(c.moveToNext())try{JSONObject m=new JSONObject(c.getString(0));if(!m.optString("sender_id").equals(owner)&&m.isNull("deleted_at"))n++;}catch(Exception ignored){}return n;}}
    synchronized void read(String tid){if(unread(tid)==0)return;for(JSONObject m:messages(tid)){if(m.optInt("is_read")==0&&!m.optString("sender_id").equals(owner)&&!m.optString("id").startsWith("local-")){ack(m.optString("id"),true,false,"");}}ContentValues v=new ContentValues();v.put("is_read",1);getWritableDatabase().update("messages",v,"tid=?",new String[]{tid});}
    synchronized void ack(String mid,boolean read,boolean downloaded,String hash){int revision=0;try(Cursor mc=getReadableDatabase().rawQuery("SELECT json FROM messages WHERE id=?",new String[]{mid})){if(mc.moveToFirst())revision=new JSONObject(mc.getString(0)).optInt("revision");}catch(Exception ignored){}JSONObject value=Api.obj("revision",revision,"message_id",mid,"read",read,"downloaded",downloaded,"sha256",hash);try(Cursor c=getReadableDatabase().rawQuery("SELECT json FROM acks WHERE id=?",new String[]{mid})){if(c.moveToFirst()){JSONObject old=new JSONObject(c.getString(0));value.put("read",read||old.optBoolean("read"));value.put("played",old.optBoolean("played"));value.put("downloaded",downloaded||old.optBoolean("downloaded"));if(hash.isEmpty())value.put("sha256",old.optString("sha256"));}}catch(Exception ignored){}ContentValues v=new ContentValues();v.put("id",mid);v.put("json",value.toString());getWritableDatabase().insertWithOnConflict("acks",null,v,SQLiteDatabase.CONFLICT_REPLACE);}
    synchronized void played(JSONObject message){String mid=message.optString("id");if(message.optString("sender_id").equals(owner)||get("played-"+mid,"false").equals("true"))return;ack(mid,true,false,"");try(Cursor c=getReadableDatabase().rawQuery("SELECT json FROM acks WHERE id=?",new String[]{mid})){if(c.moveToFirst()){JSONObject ack=new JSONObject(c.getString(0));ack.put("played",true);ContentValues v=new ContentValues();v.put("json",ack.toString());getWritableDatabase().update("acks",v,"id=?",new String[]{mid});put("played-"+mid,"true");}}catch(Exception ignored){}}
    synchronized void retry(String client){put("error-"+client,"");Transfers.states.remove(client);}
    synchronized void downloaded(JSONObject m,File file){ContentValues v=new ContentValues();v.put("path",file.toString());getWritableDatabase().update("messages",v,"id=?",new String[]{m.optString("id")});ack(m.optString("id"),false,true,m.optString("sha256"));}
    synchronized void star(JSONObject m){ContentValues v=new ContentValues();v.put("star",m.optInt("star")==1?0:1);getWritableDatabase().update("messages",v,"id=?",new String[]{m.optString("id")});}
    synchronized void enqueue(String tid,String text,String reply,File file,String name,String mime)throws JSONException{
        String client=UUID.randomUUID().toString();JSONObject out=Api.obj("thread_id",tid,"body",text,"client_id",client,"reply_to",reply==null?JSONObject.NULL:reply,"path",file==null?"":file.toString(),"name",name,"mime",mime);
        JSONObject m=Api.obj("id","local-"+client,"client_id",client,"thread_id",tid,"sender_id",owner,"kind",file==null?"text":mime.startsWith("image/")?"image":mime.startsWith("video/")?"video":mime.startsWith("audio/")?"audio":"file","body",text,"created_at",System.currentTimeMillis()/1000,"filename",name,"mime",mime,"reply_to",reply==null?JSONObject.NULL:reply,"deleted_at",JSONObject.NULL,"receipts",new JSONArray());
        SQLiteDatabase d=getWritableDatabase();d.beginTransaction();try{merge(m);ContentValues v=new ContentValues();v.put("id",client);v.put("json",out.toString());d.insertOrThrow("outbox",null,v);if(file!=null){ContentValues p=new ContentValues();p.put("path",file.toString());d.update("messages",p,"id=?",new String[]{"local-"+client});}d.setTransactionSuccessful();}finally{d.endTransaction();}
    }
    synchronized List<JSONObject> queue(String table){List<JSONObject> result=new ArrayList<>();try(Cursor c=getReadableDatabase().rawQuery("SELECT json FROM "+table+" ORDER BY rowid",null)){while(c.moveToNext())try{result.add(new JSONObject(c.getString(0)));}catch(Exception ignored){}}return result;}
    void flush()throws Exception{
        for(JSONObject out:queue("outbox")){if(!Api.user.equals(owner))return;if(!get("error-"+out.optString("client_id"),"").isEmpty())continue;JSONObject r;try{r=out.optString("path").isEmpty()?Api.request("/api/messages",out):Api.upload(out.getString("thread_id"),out.getString("client_id"),out.optString("name"),out.optString("mime"),new File(out.getString("path")),out.optString("body"));}catch(Api.Failure e){if(e.status==499||e.status==400||e.status==403||e.status==404||e.status==413){put("error-"+out.getString("client_id"),e.getMessage());continue;}throw e;}
            synchronized(this){if(!Api.user.equals(owner))return;merge(r.getJSONObject("message"));getWritableDatabase().delete("outbox","id=?",new String[]{out.getString("client_id")});}}
        for(JSONObject ack:queue("acks")){if(!Api.user.equals(owner))return;try{Api.request("/api/ack",ack);}catch(Api.Failure e){if(e.status!=404)throw e;}synchronized(this){getWritableDatabase().delete("acks","id=? AND json=?",new String[]{ack.getString("message_id"),ack.toString()});}}
    }
    synchronized void enqueuePost(String body,File file,String mime)throws Exception{
        String id=UUID.randomUUID().toString();JSONObject out=Api.obj("client_id",id,"body",body,"path",file==null?"":file.toString(),"mime",mime);
        ContentValues v=new ContentValues();v.put("id",id);v.put("json",out.toString());getWritableDatabase().insertOrThrow("social_outbox",null,v);
    }
    synchronized void removePostDraft(String id){getWritableDatabase().delete("social_outbox","id=?",new String[]{id});put("error-"+id,"");}
    void flushPosts()throws Exception{
        for(JSONObject out:queue("social_outbox")){if(!Api.user.equals(owner))return;String id=out.getString("client_id");if(!get("error-"+id,"").isEmpty())continue;
            try{if(out.optString("path").isEmpty())Api.request("/api/post-create",out);else Api.uploadTo("/api/post-upload?client="+Api.enc(id)+"&body="+Api.enc(out.optString("body")),id,out.optString("mime"),new File(out.getString("path")));
                if(!Api.user.equals(owner))return;removePostDraft(id);put("feed-dirty","true");if(!out.optString("path").isEmpty())new File(out.optString("path")).delete();
            }catch(Api.Failure e){if(e.status==400||e.status==403||e.status==404||e.status==413||e.status==415||e.status==422||e.status==499){put("error-"+id,e.getMessage());continue;}throw e;}
        }
    }
    static String name(JSONObject p){String preferred=p.optString("display_name");if(!preferred.isEmpty())return preferred;String n=(p.optString("first_name")+" "+p.optString("last_name")).trim();return n.isEmpty()?p.optString("username","Contact"):n;}
    String title(JSONObject t){if(!t.optString("title").isEmpty())return t.optString("title");JSONArray ms=t.optJSONArray("members");for(int i=0;ms!=null&&i<ms.length();i++){JSONObject p=ms.optJSONObject(i);if(p!=null&&!p.optString("id").equals(owner))return name(p);}return "Discussion";}
}
