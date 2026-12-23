package com.wanet.congochat;

import android.app.RemoteInput;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.util.Log;

import java.util.UUID;

/** Actions des notifications, exécutées sans ouvrir l'application : répondre, marquer comme lu, refuser un appel. */
public class ReplyReceiver extends BroadcastReceiver {
    static final String REPLY = "com.wanet.congochat.REPONDRE";
    static final String READ = "com.wanet.congochat.LU";
    static final String DECLINE = "com.wanet.congochat.REFUSER";
    static final String DISMISS = "com.wanet.congochat.ECARTER";
    static final String EXTRA_ID = "id";
    static final String KEY_TEXT = "reponse";

    /** Un récepteur dispose d'une dizaine de secondes : les requêtes doivent tenir dedans. */
    private static final int TIMEOUT_MS = 7000;

    @Override
    public void onReceive(Context context, Intent intent) {
        final Context c = context.getApplicationContext();
        final String action = intent.getAction() == null ? "" : intent.getAction();
        final String id = intent.getStringExtra(EXTRA_ID);
        if (id == null || id.isEmpty()) {
            return;
        }
        if (DISMISS.equals(action)) {
            Notices.forgetThread(id);
            return;
        }
        final CharSequence typed;
        if (REPLY.equals(action)) {
            Bundle input = RemoteInput.getResultsFromIntent(intent);
            typed = input == null ? null : input.getCharSequence(KEY_TEXT);
        } else {
            typed = null;
        }
        final PendingResult pending = goAsync();
        new Thread(() -> {
            try {
                if (Api.token(c).isEmpty()) {
                    Notices.cancelThread(c, id);
                    Notices.cancelCall(c, id);
                    return;
                }
                if (REPLY.equals(action)) {
                    String body = typed == null ? "" : typed.toString().trim();
                    if (!body.isEmpty()) {
                        try {
                            Api.post(c, "/api/messages", Api.obj("thread_id", id, "body", body, "client_id", UUID.randomUUID().toString()), TIMEOUT_MS);
                        } catch (Exception e) {
                            Log.w(Notices.TAG, "Réponse rapide non envoyée : " + e);
                            Notices.replyFailed(c, id);
                            return;
                        }
                    }
                    Notices.cancelThread(c, id);
                    markRead(c, id);
                } else if (READ.equals(action)) {
                    Notices.cancelThread(c, id);
                    markRead(c, id);
                } else if (DECLINE.equals(action)) {
                    Notices.cancelCall(c, id);
                    try {
                        Api.post(c, "/api/call-state", Api.obj("call_id", id, "state", "declined"), TIMEOUT_MS);
                    } catch (Exception e) {
                        Log.w(Notices.TAG, "Refus d'appel non transmis : " + e);
                    }
                }
            } finally {
                pending.finish();
            }
        }, "CongoChat-action").start();
    }

    private static void markRead(Context c, String thread) {
        try {
            Api.post(c, "/api/read", Api.obj("thread_id", thread), 3000);
        } catch (Exception e) {
            Log.w(Notices.TAG, "Lecture non transmise : " + e);
        }
    }
}
