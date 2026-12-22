package com.wanet.congochat;
import android.content.Context;import android.media.*;import android.os.*;

/** A single audio player: voice bubbles never play on top of one another. */
final class Playback {
 static MediaPlayer player;static String path="",failure="";static boolean preparing;static float speed=1f;static Runnable onHeard;static boolean heard;
 static AudioManager manager;static AudioFocusRequest focus;static final Handler ui=new Handler(Looper.getMainLooper());
 static final Runnable check=new Runnable(){public void run(){if(player==null)return;try{if(!heard&&player.isPlaying()&&player.getCurrentPosition()>=800){heard=true;if(onHeard!=null)onHeard.run();}}catch(Exception ignored){}ui.postDelayed(this,250);}};
 // Both call engines reserve the audio route while a call is active.
 static void toggle(Context c,String file,Runnable listened){if(!AudioService.callId.isEmpty()||!RtcActivity.active.isEmpty()){failure="Terminez l’appel pour écouter ce vocal";return;}try{
  if(file.equals(path)&&player!=null&&!preparing){if(player.isPlaying())player.pause();else{if(focus())player.start();}return;}
  stop();path=file;onHeard=listened;heard=false;failure="";preparing=true;manager=c.getApplicationContext().getSystemService(AudioManager.class);focus=new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN).setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()).setOnAudioFocusChangeListener(change->{if(change<=AudioManager.AUDIOFOCUS_LOSS_TRANSIENT)pause();},ui).build();
  player=new MediaPlayer();player.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());player.setDataSource(file);player.setOnPreparedListener(p->{preparing=false;if(focus()){p.setPlaybackParams(new PlaybackParams().setSpeed(speed));p.start();ui.post(check);}});player.setOnCompletionListener(p->{if(!heard&&onHeard!=null){heard=true;onHeard.run();}if(manager!=null&&focus!=null)manager.abandonAudioFocusRequest(focus);});player.setOnErrorListener((p,w,e)->{failure="Impossible de lire cet audio";stop();return true;});player.prepareAsync();
 }catch(Exception e){failure="Impossible de lire cet audio";stop();}}
 static boolean focus(){return manager==null||focus==null||manager.requestAudioFocus(focus)==AudioManager.AUDIOFOCUS_REQUEST_GRANTED;}
 static boolean playing(String file){try{return file.equals(path)&&player!=null&&!preparing&&player.isPlaying();}catch(Exception e){return false;}}
 static int position(String file){try{return file.equals(path)&&player!=null&&!preparing?player.getCurrentPosition():0;}catch(Exception e){return 0;}}
 static int duration(String file){try{return file.equals(path)&&player!=null&&!preparing?player.getDuration():0;}catch(Exception e){return 0;}}
 static void seek(int ms){try{if(player!=null&&!preparing)player.seekTo(ms);}catch(Exception ignored){}}
 static void rate(){speed=speed==1?1.5f:speed==1.5f?2:1;try{if(player!=null&&!preparing){boolean active=player.isPlaying();player.setPlaybackParams(new PlaybackParams().setSpeed(speed));if(!active)player.pause();}}catch(Exception ignored){}}
 static void pause(){try{if(player!=null&&!preparing)player.pause();}catch(Exception ignored){}}
 static void stop(){ui.removeCallbacks(check);try{if(player!=null)player.release();}catch(Exception ignored){}player=null;path="";preparing=false;if(manager!=null&&focus!=null)manager.abandonAudioFocusRequest(focus);}
 static String time(int ms){int sec=Math.max(0,ms/1000);return String.format(java.util.Locale.ROOT,"%d:%02d",sec/60,sec%60);}
}
