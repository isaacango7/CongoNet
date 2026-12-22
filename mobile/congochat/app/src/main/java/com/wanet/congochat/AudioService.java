package com.wanet.congochat;

import android.app.*;import android.content.*;import android.content.pm.*;import android.media.*;import android.media.audiofx.*;import android.os.*;
import javax.net.ssl.*;import java.io.*;import java.util.concurrent.*;

/** PCM16 framed over Wanet TLS. Only this service owns microphone and call lifetime. */
public class AudioService extends Service {
 static volatile String callId="",label="",error="",status="Connexion…";
 static volatile boolean muted=false,speaker=false;static volatile long connectedAt=0;static volatile float audioLevel=0;
 private volatile long healthyAt;private volatile boolean live;private volatile SSLSocket socket;private AudioRecord recorder;private AudioTrack player;
 private AudioManager manager;private AudioFocusRequest focus;private PowerManager.WakeLock wake;
 private AcousticEchoCanceler echo;private NoiseSuppressor noise;private Thread worker;private final Handler main=new Handler(Looper.getMainLooper());
 public void onCreate(){super.onCreate();SyncService.channels(this);manager=getSystemService(AudioManager.class);}
 public int onStartCommand(Intent i,int flags,int id){
  if(i==null){stopSelf();return START_NOT_STICKY;}
  if("end".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}
  if(live)return START_NOT_STICKY;
  if(checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){error="Autorisez le microphone";stopSelf();return START_NOT_STICKY;}
  callId=i.getStringExtra("call");label=i.getStringExtra("label");if(callId==null||callId.isEmpty()){stopSelf();return START_NOT_STICKY;}
  error="";status="Connexion audio…";muted=false;speaker=false;connectedAt=0;audioLevel=0;
  Intent end=new Intent(this,AudioService.class).setAction("end");
  Notification n=new Notification.Builder(this,"connection").setSmallIcon(R.drawable.ic_congochat).setContentTitle(label).setContentText("Appel audio CongoChat").setOngoing(true).setCategory(Notification.CATEGORY_CALL).setContentIntent(SyncService.open(this,"",callId)).addAction(new Notification.Action.Builder(null,"Raccrocher",PendingIntent.getService(this,42,end,PendingIntent.FLAG_IMMUTABLE)).build()).build();
  if(Build.VERSION.SDK_INT>=30)startForeground(2,n,ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE|ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);else startForeground(2,n);
  live=true;worker=new Thread(this::run,"CongoChat-call");worker.start();return START_NOT_STICKY;
 }
 private void run(){
  final String id=callId;long lostAt=0;
  try{
   focus=new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT).setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()).setOnAudioFocusChangeListener(change->{if(change==AudioManager.AUDIOFOCUS_LOSS)stopSelf();},main).build();
   if(manager.requestAudioFocus(focus)!=AudioManager.AUDIOFOCUS_REQUEST_GRANTED)throw new IOException("Un autre appel utilise le microphone");
   manager.setMode(AudioManager.MODE_IN_COMMUNICATION);route(false);
   wake=getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"CongoChat:call");wake.acquire(4*60*60*1000L);
   if(checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)throw new SecurityException("Microphone refusé");
   recorder=new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION,16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,Math.max(6400,AudioRecord.getMinBufferSize(16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT)));
   if(recorder.getState()!=AudioRecord.STATE_INITIALIZED)throw new IOException("Microphone indisponible");
   if(AcousticEchoCanceler.isAvailable()){echo=AcousticEchoCanceler.create(recorder.getAudioSessionId());if(echo!=null)echo.setEnabled(true);}
   if(NoiseSuppressor.isAvailable()){noise=NoiseSuppressor.create(recorder.getAudioSessionId());if(noise!=null)noise.setEnabled(true);}
   player=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()).setAudioFormat(new AudioFormat.Builder().setSampleRate(16000).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build()).setBufferSizeInBytes(Math.max(3840,AudioTrack.getMinBufferSize(16000,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT))).setTransferMode(AudioTrack.MODE_STREAM).build();
   recorder.startRecording();
   while(live){
    try{transport(id);if(!live)break;throw new IOException("Flux interrompu");}
    catch(Exception e){if(!live)break;if(lostAt==0||healthyAt>lostAt)lostAt=SystemClock.elapsedRealtime();status="Reconnexion au réseau…";
     try{org.json.JSONObject snapshot=Api.request("/api/sync?cursor=9223372036854775806",null);org.json.JSONArray calls=snapshot.getJSONArray("calls");for(int n=0;n<calls.length();n++){org.json.JSONObject call=calls.getJSONObject(n);if(call.optString("id").equals(id)&&!call.optString("state").equals("accepted")){live=false;break;}}}catch(Api.Failure auth){if(auth.status==401)live=false;}catch(Exception ignored){}
     if(!live)break;if(SystemClock.elapsedRealtime()-lostAt>25000){error="Appel interrompu : réseau indisponible";break;}Thread.sleep(800);
    }
   }
  }catch(Exception e){if(live)error=e.getMessage()==null?"Audio indisponible":e.getMessage();}
  finally{live=false;closeSocket();releaseAudio();main.post(this::stopSelf);}
 }
 private void transport(String id)throws Exception{
  SSLSocket link=(SSLSocket)SSLSocketFactory.getDefault().createSocket();socket=link;link.setTcpNoDelay(true);link.connect(new java.net.InetSocketAddress("congochat.wanet.com",443),8000);SSLParameters parameters=link.getSSLParameters();parameters.setEndpointIdentificationAlgorithm("HTTPS");link.setSSLParameters(parameters);link.setSoTimeout(12000);link.startHandshake();
  DataOutputStream out=new DataOutputStream(link.getOutputStream());out.write(("GET /api/audio/"+id+" HTTP/1.1\r\nHost: congochat.wanet.com\r\nAuthorization: Bearer "+Api.token+"\r\nConnection: Upgrade\r\nUpgrade: CongoChatAudio/2\r\n\r\n").getBytes(java.nio.charset.StandardCharsets.US_ASCII));out.flush();
  DataInputStream in=new DataInputStream(link.getInputStream());ByteArrayOutputStream bytes=new ByteArrayOutputStream();String header="";while(bytes.size()<4096&&!header.endsWith("\r\n\r\n")){bytes.write(in.readUnsignedByte());header=bytes.toString("US-ASCII");}
  if(!header.startsWith("HTTP/1.0 101")&&!header.startsWith("HTTP/1.1 101"))throw new IOException("Audio non disponible");
  ArrayBlockingQueue<short[]> jitter=new ArrayBlockingQueue<>(8);java.util.concurrent.atomic.AtomicBoolean connected=new java.util.concurrent.atomic.AtomicBoolean(true);
  Thread receive=new Thread(()->{try{while(live&&connected.get()){int size=in.readUnsignedShort();if(size==0)continue;if(size!=640)throw new IOException("Trame invalide");byte[] frame=new byte[640];in.readFully(frame);short[] pcm=new short[320];for(int n=0;n<320;n++)pcm[n]=(short)((frame[n*2]&255)|(frame[n*2+1]<<8));if(!jitter.offer(pcm)){jitter.poll();jitter.offer(pcm);}}}catch(Exception e){connected.set(false);try{link.close();}catch(IOException ignored){}}},"CongoChat-receive");
  Thread playback=new Thread(()->{try{boolean primed=false;while(live&&connected.get()){if(!primed){if(jitter.size()<3){Thread.sleep(10);continue;}player.play();primed=true;status="En communication";if(connectedAt==0)connectedAt=SystemClock.elapsedRealtime();}short[] pcm=jitter.poll(120,TimeUnit.MILLISECONDS);if(pcm==null){player.pause();player.flush();primed=false;status="En attente du correspondant…";continue;}healthyAt=SystemClock.elapsedRealtime();int offset=0;while(offset<pcm.length&&live){int n=player.write(pcm,offset,pcm.length-offset,AudioTrack.WRITE_BLOCKING);if(n<=0)throw new IOException("Sortie audio interrompue");offset+=n;}}}catch(Exception e){connected.set(false);try{link.close();}catch(IOException ignored){}}},"CongoChat-playback");
  receive.start();playback.start();status="Connexion du correspondant…";
  try{short[] samples=new short[320];byte[] frame=new byte[640];while(live&&connected.get()){int offset=0;while(offset<samples.length&&live){int n=recorder.read(samples,offset,samples.length-offset,AudioRecord.READ_BLOCKING);if(n<=0)throw new IOException("Microphone interrompu");offset+=n;}if(!live)break;double energy=0;for(int n=0;n<320;n++){energy+=(double)samples[n]*samples[n];short sample=muted?0:samples[n];frame[n*2]=(byte)sample;frame[n*2+1]=(byte)(sample>>8);}audioLevel=muted?0:(float)Math.min(1,Math.sqrt(energy/320.0)/9000.0);out.writeShort(640);out.write(frame);out.flush();}}
  finally{connected.set(false);link.close();receive.join(2000);playback.join(2000);player.pause();player.flush();}
 }
 void route(boolean value){speaker=value;if(Build.VERSION.SDK_INT>=31){for(AudioDeviceInfo device:manager.getAvailableCommunicationDevices())if(device.getType()==(value?AudioDeviceInfo.TYPE_BUILTIN_SPEAKER:AudioDeviceInfo.TYPE_BUILTIN_EARPIECE)){manager.setCommunicationDevice(device);return;}}manager.setSpeakerphoneOn(value);}
 static void route(Context c,boolean value){speaker=value;AudioManager manager=c.getSystemService(AudioManager.class);if(Build.VERSION.SDK_INT>=31){for(AudioDeviceInfo device:manager.getAvailableCommunicationDevices())if(device.getType()==(value?AudioDeviceInfo.TYPE_BUILTIN_SPEAKER:AudioDeviceInfo.TYPE_BUILTIN_EARPIECE)){manager.setCommunicationDevice(device);return;}}manager.setSpeakerphoneOn(value);}
 private void closeSocket(){SSLSocket s=socket;socket=null;if(s!=null)try{s.close();}catch(IOException ignored){}}
 private synchronized void releaseAudio(){try{if(recorder!=null){recorder.stop();recorder.release();recorder=null;}}catch(Exception ignored){}try{if(player!=null){player.stop();player.release();player=null;}}catch(Exception ignored){}if(echo!=null){echo.release();echo=null;}if(noise!=null){noise.release();noise=null;}if(wake!=null&&wake.isHeld())wake.release();if(manager!=null){if(Build.VERSION.SDK_INT>=31)manager.clearCommunicationDevice();else manager.setSpeakerphoneOn(false);manager.setMode(AudioManager.MODE_NORMAL);if(focus!=null)manager.abandonAudioFocusRequest(focus);}}
 public void onDestroy(){live=false;String id=callId;callId="";connectedAt=0;audioLevel=0;closeSocket();if(worker!=null)worker.interrupt();new Thread(()->{try{if(worker!=null)worker.join(2500);}catch(InterruptedException ignored){}releaseAudio();try{Api.request("/api/call-state",Api.obj("call_id",id,"state","ended"));}catch(Exception ignored){}}).start();super.onDestroy();}
 public IBinder onBind(Intent i){return null;}
}
