package com.wanet.congochat;
import android.content.*;
public class BootReceiver extends BroadcastReceiver {public void onReceive(Context c,Intent i){if(Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())&&Api.restore(c))try{SyncService.start(c);}catch(RuntimeException ignored){}}}
