package com.wanet.congochat;

import android.content.*;
import android.security.keystore.*;
import android.util.Base64;
import org.json.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;

final class Api {
    static final String BASE="https://congochat.wanet.com";
    static final String ACCOUNT="https://compte.wanet.com";
    static volatile String token="", user="";
    static class Failure extends IOException { final int status; Failure(int s,String m){super(m);status=s;} }
    static JSONObject obj(Object... pairs) { JSONObject j=new JSONObject();try{for(int i=0;i<pairs.length;i+=2)j.put(pairs[i].toString(),pairs[i+1]);}catch(JSONException e){throw new IllegalArgumentException(e);}return j; }
    static String hash(byte[] bytes) {try{byte[] d=MessageDigest.getInstance("SHA-256").digest(bytes);StringBuilder s=new StringBuilder();for(byte b:d)s.append(String.format("%02x",b&255));return s.toString();}catch(Exception e){throw new IllegalStateException(e);} }
    static String hash(String s){return hash(s.getBytes(StandardCharsets.UTF_8));}
    static String random(){byte[] b=new byte[32];new SecureRandom().nextBytes(b);return Base64.encodeToString(b,Base64.URL_SAFE|Base64.NO_WRAP|Base64.NO_PADDING);}
    static String enc(String s){try{return URLEncoder.encode(s,"UTF-8");}catch(Exception e){throw new IllegalStateException(e);}}
    static HttpsURLConnection connection(String path,String method,String mime)throws Exception{
        if(!path.startsWith("/api/"))throw new IOException("Adresse invalide");
        HttpsURLConnection c=(HttpsURLConnection)new URL(BASE+path).openConnection();
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(8000);c.setReadTimeout(20000);c.setRequestMethod(method);
        if(!token.isEmpty())c.setRequestProperty("Authorization","Bearer "+token);
        if(mime!=null)c.setRequestProperty("Content-Type",mime);
        return c;
    }
    static byte[] read(InputStream in,int max)throws IOException{
        try(InputStream input=in;ByteArrayOutputStream b=new ByteArrayOutputStream()){byte[] buf=new byte[16384];int n;while((n=input.read(buf))!=-1){if(b.size()+n>max)throw new IOException("Fichier trop volumineux");b.write(buf,0,n);}return b.toByteArray();}
    }
    static JSONObject request(String path,JSONObject data)throws Exception{
        HttpsURLConnection c=connection(path,data==null?"GET":"POST",data==null?null:"application/json");
        try{
            if(data!=null){byte[] bytes=data.toString().getBytes(StandardCharsets.UTF_8);c.setDoOutput(true);c.setFixedLengthStreamingMode(bytes.length);try(OutputStream out=c.getOutputStream()){out.write(bytes);}}
            int code=c.getResponseCode();String raw=new String(read(code<400?c.getInputStream():c.getErrorStream(),8*1024*1024),StandardCharsets.UTF_8);
            JSONObject result=new JSONObject(raw);if(code>=400)throw new Failure(code,result.optString("error","Erreur du serveur"));return result;
        }finally{c.disconnect();}
    }
    static JSONObject upload(String tid,String client,String name,String mime,File file,String caption)throws Exception{
        return uploadTo("/api/upload?thread="+enc(tid)+"&client="+enc(client)+"&name="+enc(name)+"&caption="+enc(caption),client,mime,file);
    }
    static JSONObject uploadTo(String path,String client,String mime,File file)throws Exception{
        HttpsURLConnection c=connection(path,"POST",mime);
        Transfers.State transfer=Transfers.start(client,file.length(),"Envoi",c);
        try{c.setReadTimeout(300000);c.setDoOutput(true);c.setFixedLengthStreamingMode(file.length());try(InputStream in=new FileInputStream(file);OutputStream out=c.getOutputStream()){byte[] b=new byte[32768];int n;long count=0;while((n=in.read(b))!=-1){Transfers.progress(transfer,count);out.write(b,0,n);count+=n;Transfers.progress(transfer,count);}}
            transfer.label="Traitement sur le serveur…";int code=c.getResponseCode();JSONObject r=new JSONObject(new String(read(code<400?c.getInputStream():c.getErrorStream(),1000000),StandardCharsets.UTF_8));if(code>=400)throw new Failure(code,r.optString("error"));transfer.finished=true;transfer.label="Envoyé";return r;
        }catch(Exception e){transfer.error=transfer.cancelled?"Envoi annulé":"En attente du réseau";if(transfer.cancelled)throw new Failure(499,"Envoi annulé · Réessayer");throw e;}finally{c.disconnect();transfer.connection=null;}
    }
    static void download(String mid,String expected,File destination,Transfers.State transfer)throws Exception{
        downloadFrom("/api/media/"+mid,expected,destination,transfer);
    }
    static void downloadFrom(String path,String expected,File destination,Transfers.State transfer)throws Exception{
        HttpsURLConnection c=connection(path,"GET",null);File part=new File(destination+".part");
        transfer.label="Téléchargement";transfer.connection=c;
        try{Transfers.progress(transfer,0);if(c.getResponseCode()!=200)throw new IOException("Fichier déjà livré ou expiré sur le serveur");
            transfer.total=c.getContentLengthLong();
            MessageDigest digest=MessageDigest.getInstance("SHA-256");long total=0;
            try(InputStream in=c.getInputStream();FileOutputStream out=new FileOutputStream(part)){byte[] b=new byte[32768];int n;while((n=in.read(b))!=-1){total+=n;Transfers.progress(transfer,total);if(total>64L*1024*1024)throw new IOException("Fichier trop volumineux");digest.update(b,0,n);out.write(b,0,n);}out.getFD().sync();}
            Transfers.progress(transfer,total);
            StringBuilder hex=new StringBuilder();for(byte b:digest.digest())hex.append(String.format("%02x",b&255));
            if(!MessageDigest.isEqual(hex.toString().getBytes(StandardCharsets.UTF_8),expected.getBytes(StandardCharsets.UTF_8)))throw new IOException("Fichier incomplet, réessayez");
            if(!part.renameTo(destination))throw new IOException("Enregistrement impossible");
            transfer.label="Téléchargé";transfer.finished=true;
        }finally{part.delete();c.disconnect();transfer.connection=null;}
    }
    static JSONObject avatar(File file)throws Exception{
        HttpsURLConnection c=connection("/api/avatar","POST","image/jpeg");try{c.setDoOutput(true);c.setFixedLengthStreamingMode(file.length());try(InputStream in=new FileInputStream(file);OutputStream out=c.getOutputStream()){byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}int code=c.getResponseCode();JSONObject result=new JSONObject(new String(read(code<400?c.getInputStream():c.getErrorStream(),100000),StandardCharsets.UTF_8));if(code>=400)throw new Failure(code,result.optString("error"));return result;}finally{c.disconnect();}
    }
    static SecretKey key()throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);if(ks.containsAlias("congochat"))return (SecretKey)ks.getKey("congochat",null);
        KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");gen.init(new KeyGenParameterSpec.Builder("congochat",KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());return gen.generateKey();
    }
    static void save(Context c,JSONObject result)throws Exception{
        String value=result.getString("token");String uid=result.getJSONObject("user").getString("id");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key());
        c.getSharedPreferences("session",0).edit().putString("token",Base64.encodeToString(cipher.doFinal(value.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP)).putString("iv",Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)).putString("user",uid).putString("profile",result.getJSONObject("user").toString()).commit();token=value;user=uid;
    }
    static boolean restore(Context c){try{SharedPreferences p=c.getSharedPreferences("session",0);if(!p.contains("token"))return false;Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("iv",""),Base64.NO_WRAP)));token=new String(cipher.doFinal(Base64.decode(p.getString("token",""),Base64.NO_WRAP)),StandardCharsets.UTF_8);user=p.getString("user","");return true;}catch(Exception e){token="";return false;}}
    static void forget(Context c){token="";user="";c.getSharedPreferences("session",0).edit().clear().commit();}
}
