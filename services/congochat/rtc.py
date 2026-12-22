"""Authenticated, participant-only WebRTC signalling with retry deduplication."""
import json
import os
from services.platform import store as s
from . import store as f


def exchange(user,data):
    cid=s.text(data,'call_id');messages=data.get('signals',[])
    cursor=data.get('cursor',0)
    if not isinstance(cursor,int) or cursor<0 or not isinstance(messages,list) or len(messages)>32:raise s.Problem('Signalisation invalide.')
    with s.db(True) as c:
        call=f.call_for(c,user,cid)
        if call['mode'] not in ('audio','video'):raise s.Problem('Type d’appel incompatible.',409)
        if f.blocked(c,call['caller_id'],call['callee_id']):raise s.Problem('Contact bloqué.',403)
        if call['state'] not in ('ringing','accepted'):return {'state':call['state'],'signals':[],'cursor':cursor}
        column='caller_seen' if user==call['caller_id'] else 'callee_seen'
        c.execute(f'UPDATE congochat_calls SET {column}=?,updated_at=? WHERE id=?',(s.now(),s.now(),cid))
        if messages and call['state']!='accepted':raise s.Problem('Attendez que le correspondant accepte.',409)
        count=c.execute('SELECT count(*) FROM congochat_signals WHERE call_id=?',(cid,)).fetchone()[0]
        if count+len(messages)>6000:raise s.Problem('Limite de signalisation atteinte.',429)
        for value in messages:
            if not isinstance(value,dict):raise s.Problem('Signal invalide.')
            client=s.text(value,'id',8,100);payload=value.get('payload')
            if not isinstance(payload,dict) or payload.get('type') not in ('offer','answer','candidate','ready'):raise s.Problem('Signal invalide.')
            if payload['type'] in ('offer','answer') and (not isinstance(payload.get('sdp'),str) or len(payload['sdp'])>24000):raise s.Problem('Description invalide.')
            if payload['type']=='candidate' and not isinstance(payload.get('candidate'),dict):raise s.Problem('Candidat invalide.')
            raw=json.dumps(payload)
            if len(raw)>26000:raise s.Problem('Signal trop long.')
            c.execute('INSERT OR IGNORE INTO congochat_signals(call_id,sender_id,payload,created_at,client_id) VALUES (?,?,?,?,?)',(cid,user,raw,s.now(),client))
        rows=c.execute('SELECT id,payload FROM congochat_signals WHERE call_id=? AND sender_id<>? AND id>? ORDER BY id LIMIT 100',(cid,user,cursor)).fetchall()
        # TURN is optional on a shared LAN. Only a locally operated relay is configured.
        ice=[]
        url=os.environ.get('WANET_TURN_URL','')
        if url.startswith(('turn:','turns:')):
            import hashlib,hmac,base64
            secret=os.environ.get('WANET_TURN_SECRET','')
            if secret:
                username=str(s.now()+3600)+':'+user
                credential=base64.b64encode(hmac.new(secret.encode(),username.encode(),hashlib.sha1).digest()).decode()
                ice=[{'urls':[url],'username':username,'credential':credential}]
        return {'state':call['state'],'caller':call['caller_id']==user,'iceServers':ice,
            'signals':[dict(id=r['id'],payload=json.loads(r['payload'])) for r in rows], 'cursor':rows[-1]['id'] if rows else cursor}
