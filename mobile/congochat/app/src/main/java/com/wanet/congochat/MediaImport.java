package com.wanet.congochat;
import android.content.*;import android.database.Cursor;import android.graphics.*;import android.media.MediaMetadataRetriever;import android.net.Uri;import android.provider.OpenableColumns;import org.json.*;import java.io.*;import java.util.*;
final class MediaImport {
 static JSONObject copy(Context c,Local db,Uri uri,boolean publication)throws Exception{
  if(uri==null||!"content".equals(uri.getScheme())||"com.wanet.congochat.media".equals(uri.getAuthority())&&Api.user.isEmpty())throw new IOException("Fichier partagé inaccessible");
  String name="fichier",mime=c.getContentResolver().getType(uri);if(mime==null)mime="application/octet-stream";
  try(Cursor cursor=c.getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){if(cursor!=null&&cursor.moveToFirst())name=cursor.getString(0);}
  if(publication&&!mime.startsWith("image/")&&!mime.startsWith("video/"))throw new IOException("Choisissez une photo ou une vidéo");
  File file=new File(db.directory(),"import-"+UUID.randomUUID());boolean success=false;
  try{try(InputStream in=c.getContentResolver().openInputStream(uri);FileOutputStream out=new FileOutputStream(file)){if(in==null)throw new IOException("Fichier indisponible");byte[] bytes=new byte[32768];int n;long total=0;while((n=in.read(bytes))!=-1){total+=n;if(total>64L*1024*1024)throw new IOException("Fichier limité à 64 Mo");out.write(bytes,0,n);}out.getFD().sync();}
   if(publication&&mime.startsWith("image/")){Bitmap bitmap=MediaActivity.decode(file,1600);if(bitmap==null)throw new IOException("Image illisible");File compressed=new File(db.directory(),file.getName()+".jpg");try(FileOutputStream out=new FileOutputStream(compressed)){if(!bitmap.compress(Bitmap.CompressFormat.JPEG,82,out))throw new IOException("Compression impossible");out.getFD().sync();}finally{bitmap.recycle();}file.delete();file=compressed;mime="image/jpeg";name="photo.jpg";}
   if(publication&&mime.startsWith("video/")){MediaMetadataRetriever meta=new MediaMetadataRetriever();try{meta.setDataSource(file.toString());String duration=meta.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);if(duration==null||Long.parseLong(duration)>180000)throw new IOException("Vidéo limitée à 3 minutes. Raccourcissez-la avant publication.");}finally{meta.release();}}
   success=true;return Api.obj("path",file.toString(),"name",name,"mime",mime);
  }finally{if(!success)file.delete();}
 }
}
