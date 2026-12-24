package cd.congo.congochat;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.provider.Telephony;
import android.telephony.SmsMessage;
import android.util.Log;

/**
 * Reçoit le SMS de vérification du numéro. Android ne remet ici que le SMS qui porte le jeton créé
 * pour CongoChat (SmsManager.createAppSpecificSmsToken) : l'application ne lit aucun autre SMS.
 */
public final class SmsProofReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || !Phone.ACTION_PROOF.equals(intent.getAction())) {
            return;
        }
        StringBuilder body = new StringBuilder();
        String sender = "";
        try {
            SmsMessage[] parts = Telephony.Sms.Intents.getMessagesFromIntent(intent);
            if (parts != null) {
                for (SmsMessage part : parts) {
                    if (part == null) {
                        continue;
                    }
                    if (sender.isEmpty() && part.getOriginatingAddress() != null) {
                        sender = part.getOriginatingAddress();
                    }
                    if (part.getMessageBody() != null) {
                        body.append(part.getMessageBody());
                    }
                }
            }
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "SMS de vérification illisible : " + e);
        }
        // Sans expéditeur lisible, la preuve est refusée : c'est lui qui montre que le numéro est celui de ce téléphone.
        Phone.proofArrived(context.getApplicationContext(), body.toString(), sender);
    }
}
