"""Authorised delivery, receipts and bounded temporary storage. TLS is required."""
import hashlib
import re
import threading
from pathlib import Path
from services.platform import store as s

MAX_MEDIA = 64 * 1024 * 1024
RETENTION = 30 * 86400
_cleanup_lock = threading.Lock()
_last_cleanup = 0


def media_root():
    p = Path(s.registry.DATABASE).parent / 'congochat'
    old = p.parent / 'freechat'
    if old.is_dir() and not p.exists():
        old.rename(p)  # ancien nom du service
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    return p


def media_file(stored):
    """Fichier d'un média enregistré. Seul le nom compte : le dossier du projet peut être déplacé ou renommé."""
    return media_root() / Path(stored).name


def preferences(c,user):
    row=c.execute('SELECT user_id,display_name,about,avatar_version,presence_visibility,avatar_visibility,status_visibility,read_receipts FROM congochat_profiles WHERE user_id=?',(user,)).fetchone()
    return dict(row) if row else dict(display_name='',about='Disponible sur CongoChat',avatar_version='',presence_visibility='contacts',avatar_visibility='contacts',status_visibility='contacts',read_receipts=1)


def contacts(c,a,b):
    return a==b or bool(c.execute('SELECT 1 FROM congochat_members a JOIN congochat_members b ON a.thread_id=b.thread_id WHERE a.user_id=? AND b.user_id=?',(a,b)).fetchone())


def profile(c, user, viewer=None):
    r = c.execute('SELECT id,username,first_name,last_name FROM users WHERE id=?',(user,)).fetchone()
    if not r: return {}
    result=dict(r);pref=preferences(c,user)
    result.update(display_name=pref['display_name'],about=pref['about'],avatar_version=pref['avatar_version'])
    if viewer is not None and viewer!=user and (pref['avatar_visibility']=='nobody' or blocked(c,user,viewer) or not contacts(c,user,viewer)):
        result.update(about='',avatar_version='')
    if viewer==user: result['privacy']={key:pref[key] for key in ('presence_visibility','avatar_visibility','status_visibility','read_receipts')}
    return result


def set_avatar(user,payload):
    if not 10<len(payload)<=256*1024 or not payload.startswith(b'\xff\xd8\xff') or not payload.endswith(b'\xff\xd9'):
        raise s.Problem('Photo JPEG requise, 256 Ko maximum.')
    with s.db(True) as c:
        c.execute("INSERT OR IGNORE INTO congochat_profiles(user_id,about) VALUES (?,'Disponible sur CongoChat')",(user,))
        c.execute('UPDATE congochat_profiles SET avatar=?,avatar_version=? WHERE user_id=?',(payload,hashlib.sha256(payload).hexdigest(),user))
        return {'user':profile(c,user,user)}


def member(c, user, thread):
    row = c.execute('SELECT t.* FROM congochat_threads t JOIN congochat_members m ON m.thread_id=t.id WHERE t.id=? AND m.user_id=?',(thread,user)).fetchone()
    if not row:
        raise s.Problem('Discussion inaccessible.',404)
    return row


def participants(c, thread):
    return [r[0] for r in c.execute('SELECT user_id FROM congochat_members WHERE thread_id=?',(thread,))]


def event(c, users, kind, object_id):
    c.executemany('INSERT INTO congochat_events(user_id,kind,object_id,created_at) VALUES (?,?,?,?)',[(u,kind,object_id,s.now()) for u in set(users)])


def blocked(c, a, b):
    return bool(c.execute('SELECT 1 FROM congochat_blocks WHERE (user_id=? AND blocked_id=?) OR (user_id=? AND blocked_id=?)',(a,b,b,a)).fetchone())


def authenticate(token):
    if not token or len(token)>200:
        raise s.Problem('Connexion Wanet requise.',401)
    with s.db(True) as c:
        r=c.execute('SELECT * FROM congochat_tokens WHERE token_hash=? AND expires_at>?',(s.digest(token),s.now())).fetchone()
        if not r or not s.valid_session(c,r['session_id']):
            raise s.Problem('Session Wanet expirée. Reconnectez-vous.',401)
        c.execute('UPDATE sessions SET last_seen=? WHERE id=?',(s.now(),r['session_id']))
        return r['user_id']


def exchange(data):
    code=s.text(data,'code',16,100)
    verifier=s.text(data,'verifier',32,128)
    with s.db(True) as c:
        row=c.execute('SELECT * FROM auth_codes WHERE code_hash=?',(s.digest(code),)).fetchone()
        if not row or row['audience'] not in ('congochat.android','congochat.wanet.com') or row['expires_at']<=s.now() or not s.hmac.compare_digest(row['challenge'],s.digest(verifier)):
            raise s.Problem('Autorisation expirée ou invalide.',403)
        session=s.valid_session(c,row['session_id'])
        if not session:
            raise s.Problem('Compte déconnecté.',401)
        c.execute('DELETE FROM auth_codes WHERE code_hash=?',(s.digest(code),))
        token=s.uid()+s.uid()
        c.execute('INSERT INTO congochat_tokens VALUES (?,?,?,?,?)',(s.digest(token),session['user_id'],session['id'],s.now(),session['expires_at']))
        return {'token':token,'user':profile(c,session['user_id'])}


def thread_messages(user, thread_id, limit=100):
    """Return the bounded message window still retained by the delivery service."""
    with s.db() as c:
        member(c,user,thread_id)
        rows=c.execute('SELECT id FROM congochat_messages WHERE thread_id=? ORDER BY created_at DESC,id DESC LIMIT ?', (thread_id, min(max(int(limit),1),200))).fetchall()
        return {'messages':[message(c,row['id'],user) for row in reversed(rows)]}


def message(c, mid, viewer=None):
    row=c.execute('SELECT * FROM congochat_messages WHERE id=?',(mid,)).fetchone()
    if not row:
        return None
    value=dict(row)
    value['media_available']=bool(value.pop('media_path'))
    value['sender']=profile(c,value['sender_id'],viewer)
    value['receipts']=[dict(r) for r in c.execute('SELECT user_id,delivered_at,read_at,downloaded_at,played_at FROM congochat_receipts WHERE message_id=?',(mid,))]
    for receipt in value['receipts']:
        if not preferences(c,receipt['user_id'])['read_receipts'] or not preferences(c,value['sender_id'])['read_receipts']:
            receipt.update(read_at=None,played_at=None)
    return value


def threads(c,user):
    result=[]
    for row in c.execute('SELECT t.* FROM congochat_threads t JOIN congochat_members m ON m.thread_id=t.id WHERE m.user_id=? ORDER BY t.updated_at DESC',(user,)):
        value=dict(row)
        value['members']=[dict(r) for r in c.execute('''SELECT u.id,u.username,u.first_name,u.last_name,p.seen_at,p.typing_thread,p.typing_at FROM congochat_members m JOIN users u ON u.id=m.user_id LEFT JOIN congochat_presence p ON p.user_id=u.id WHERE m.thread_id=?''',(row['id'],))]
        for person in value['members']:
            person.update(profile(c,person['id'],user))
            if person['id']!=user and (preferences(c,person['id'])['presence_visibility']=='nobody' or preferences(c,user)['presence_visibility']=='nobody' or blocked(c,user,person['id'])):
                person.update(seen_at=None,typing_at=0,typing_thread='')
        result.append(value)
    return result


def sync(user,cursor):
    cleanup()
    with s.db() as c:
        # The always-on Android remote-messaging service polls this endpoint
        # while the app is backgrounded. Its authenticated heartbeat keeps
        # availability accurate even when no activity is visible.
        c.execute('INSERT INTO congochat_presence(user_id,seen_at,typing_thread,typing_at) VALUES (?,?,?,0) ON CONFLICT(user_id) DO UPDATE SET seen_at=excluded.seen_at',(user,s.now(),''))
        events=[]
        for r in c.execute('SELECT * FROM congochat_events WHERE user_id=? AND id>? ORDER BY id LIMIT 200',(user,cursor)):
            value=dict(r)
            if r['kind']=='message':
                value['message']=message(c,r['object_id'],user)
                if value['message'] and user not in participants(c,value['message']['thread_id']): value['message']=None
            events.append(value)
        contacts=[r[0] for r in c.execute('''SELECT DISTINCT m.user_id FROM congochat_members m JOIN congochat_members me ON me.thread_id=m.thread_id WHERE me.user_id=?''',(user,))]
        statuses=[]
        for row in c.execute('SELECT * FROM congochat_statuses WHERE expires_at>? ORDER BY created_at DESC',(s.now(),)):
            if row['user_id'] not in contacts+[user] or blocked(c,user,row['user_id']) or (row['user_id']!=user and preferences(c,row['user_id'])['status_visibility']=='nobody'):
                continue
            v=dict(row);v.pop('media_path');v['user']=profile(c,v['user_id'],user)
            v['views']=c.execute('SELECT count(*) FROM congochat_status_views WHERE status_id=?',(v['id'],)).fetchone()[0]
            statuses.append(v)
        calls=[]
        for row in c.execute('SELECT * FROM congochat_calls WHERE (caller_id=? OR callee_id=?) ORDER BY created_at DESC LIMIT 50',(user,user)):
            value=dict(row)
            callee_privacy=preferences(c,row['callee_id'])
            seen=c.execute('SELECT seen_at FROM congochat_presence WHERE user_id=?',(row['callee_id'],)).fetchone()
            value['callee_online']=bool(seen and seen['seen_at']>=s.now()-10 and callee_privacy['presence_visibility']!='nobody')
            calls.append(value)
        return {'user':profile(c,user,user),'threads':threads(c,user),'events':events,'cursor':events[-1]['id'] if events else cursor,'statuses':statuses,'calls':calls,'server_time':s.now(),'blocks':[r[0] for r in c.execute('SELECT blocked_id FROM congochat_blocks WHERE user_id=?',(user,))]}


def action(user, path, data):
    with s.db(True) as c:
        if path=='profile':
            name=s.text(data,'display_name',1,80);about=s.text(data,'about',0,180)
            c.execute("INSERT OR IGNORE INTO congochat_profiles(user_id,about) VALUES (?,'Disponible sur CongoChat')",(user,))
            c.execute('UPDATE congochat_profiles SET display_name=?,about=? WHERE user_id=?',(name,about,user))
            return {'user':profile(c,user,user)}
        if path=='privacy':
            c.execute("INSERT OR IGNORE INTO congochat_profiles(user_id,about) VALUES (?,'Disponible sur CongoChat')",(user,))
            for key in ('presence_visibility','avatar_visibility','status_visibility'):
                if key in data:
                    if data[key] not in ('contacts','nobody'): raise s.Problem('Réglage de confidentialité invalide.')
                    c.execute(f'UPDATE congochat_profiles SET {key}=? WHERE user_id=?',(data[key],user))
            if 'read_receipts' in data:
                if not isinstance(data['read_receipts'],bool): raise s.Problem('Réglage invalide.')
                c.execute('UPDATE congochat_profiles SET read_receipts=? WHERE user_id=?',(int(data['read_receipts']),user))
            return {'user':profile(c,user,user)}
        if path=='presence':
            thread=data.get('thread_id','')
            if thread: member(c,user,thread)
            if 'typing' not in data:
                previous=c.execute('SELECT typing_thread,typing_at FROM congochat_presence WHERE user_id=?',(user,)).fetchone()
                typing_at=previous['typing_at'] if previous and previous['typing_thread']==thread else 0
            else:
                typing_at=s.now() if data.get('typing') else 0
            c.execute('INSERT INTO congochat_presence VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET seen_at=excluded.seen_at,typing_thread=excluded.typing_thread,typing_at=excluded.typing_at',(user,s.now(),thread,typing_at))
            return {'ok':True}
        if path=='threads':
            names=data.get('usernames',[])
            if not isinstance(names,list) or not 1<=len(names)<=100 or any(not isinstance(n,str) for n in names):
                raise s.Problem('Choisissez entre 1 et 100 contacts Wanet.')
            ids={user}
            for name in names:
                r=c.execute('SELECT id FROM users WHERE username=? COLLATE NOCASE',(name.lower().removesuffix('@wanet.com').strip(),)).fetchone()
                if not r: raise s.Problem('Compte Wanet introuvable : '+name[:80],404)
                if blocked(c,user,r['id']): raise s.Problem('Contact bloqué.',403)
                ids.add(r['id'])
            kind='group' if data.get('group') or len(ids)>2 else 'direct'
            if len(ids)<2: raise s.Problem('Choisissez un autre compte.')
            if kind=='direct':
                for r in c.execute("SELECT t.id FROM congochat_threads t JOIN congochat_members m ON m.thread_id=t.id WHERE t.kind='direct' AND m.user_id=?",(user,)):
                    if set(participants(c,r['id']))==ids: return {'id':r['id']}
            title=s.text(data,'title',1,80) if kind=='group' else ''
            tid=s.uid();c.execute('INSERT INTO congochat_threads VALUES (?,?,?,?,?,?)',(tid,kind,title,user,s.now(),s.now()))
            c.executemany('INSERT INTO congochat_members VALUES (?,?,?,0)',[(tid,u,s.now()) for u in ids])
            event(c,ids,'thread',tid)
            return {'id':tid}
        if path=='group':
            tid=s.text(data,'thread_id');thread=member(c,user,tid)
            if thread['kind']!='group': raise s.Problem('Discussion de groupe requise.')
            operation=data.get('action')
            old_users=participants(c,tid)
            if operation!='leave' and thread['created_by']!=user: raise s.Problem('Seul le créateur peut gérer ce groupe.',403)
            if operation=='rename':
                c.execute('UPDATE congochat_threads SET title=?,updated_at=? WHERE id=?',(s.text(data,'title',1,80),s.now(),tid))
            elif operation=='add':
                name=s.text(data,'username',1,80).lower().removesuffix('@wanet.com')
                other=c.execute('SELECT id FROM users WHERE username=? COLLATE NOCASE',(name,)).fetchone()
                if not other: raise s.Problem('Compte introuvable.',404)
                if blocked(c,user,other['id']): raise s.Problem('Contact bloqué.',403)
                if len(old_users)>=101: raise s.Problem('Groupe limité à 101 membres.')
                c.execute('INSERT OR IGNORE INTO congochat_members VALUES (?,?,?,0)',(tid,other['id'],s.now()))
            elif operation in ('remove','leave'):
                other=user if operation=='leave' else s.text(data,'user_id')
                if other==thread['created_by'] and operation=='remove': raise s.Problem('Utilisez Quitter le groupe.')
                c.execute('DELETE FROM congochat_members WHERE thread_id=? AND user_id=?',(tid,other))
                remaining=participants(c,tid)
                if other==thread['created_by'] and remaining: c.execute('UPDATE congochat_threads SET created_by=? WHERE id=?',(remaining[0],tid))
                # Leaving stops pending deliveries to that member; other recipients still retain their copy.
                c.execute('DELETE FROM congochat_receipts WHERE user_id=? AND message_id IN (SELECT id FROM congochat_messages WHERE thread_id=?)',(other,tid))
                c.execute("DELETE FROM congochat_events WHERE user_id=? AND ((kind='thread' AND object_id=?) OR (kind='message' AND object_id IN (SELECT id FROM congochat_messages WHERE thread_id=?)))",(other,tid,tid))
            else: raise s.Problem('Action de groupe inconnue.')
            event(c,participants(c,tid),'thread',tid)
            return {'ok':True}
        if path=='messages':
            tid=s.text(data,'thread_id');thread=member(c,user,tid)
            users=participants(c,tid)
            if thread['kind']=='direct' and any(blocked(c,user,u) for u in users): raise s.Problem('Contact bloqué.',403)
            client=s.text(data,'client_id',8,100)
            old=c.execute('SELECT id FROM congochat_messages WHERE sender_id=? AND client_id=?',(user,client)).fetchone()
            if old: return {'message':message(c,old[0])}
            body=s.text(data,'body',1,8000)
            reply=data.get('reply_to') or None
            if reply and not c.execute('SELECT 1 FROM congochat_messages WHERE id=? AND thread_id=?',(reply,tid)).fetchone(): raise s.Problem('Réponse invalide.')
            mid=s.uid()
            c.execute("INSERT INTO congochat_messages(id,thread_id,sender_id,kind,body,created_at,reply_to,client_id) VALUES (?,?,?,'text',?,?,?,?)",(mid,tid,user,body,s.now(),reply,client))
            finish_message(c,mid,tid,user,users)
            return {'message':message(c,mid)}
        if path in ('ack','edit','delete'):
            mid=s.text(data,'message_id');row=c.execute('SELECT * FROM congochat_messages WHERE id=?',(mid,)).fetchone()
            if not row: raise s.Problem('Message introuvable.',404)
            member(c,user,row['thread_id']);users=participants(c,row['thread_id'])
            if path=='ack':
                receipt=c.execute('SELECT * FROM congochat_receipts WHERE message_id=? AND user_id=?',(mid,user)).fetchone()
                if not receipt: return {'ok':True}
                if data.get('revision',0) != row['revision']:
                    return {'ok':True, 'stale':True}
                downloaded=bool(data.get('downloaded'))
                if downloaded and (not row['sha256'] or data.get('sha256')!=row['sha256']): raise s.Problem('Téléchargement non vérifié.')
                visible_receipts=bool(preferences(c,user)['read_receipts'] and preferences(c,row['sender_id'])['read_receipts'])
                played=bool(data.get('played')) and row['kind']=='audio' and (downloaded or receipt['downloaded_at'] is not None)
                c.execute('UPDATE congochat_receipts SET delivered_at=COALESCE(delivered_at,?),read_at=COALESCE(read_at,?),downloaded_at=COALESCE(downloaded_at,?),played_at=COALESCE(played_at,?) WHERE message_id=? AND user_id=?',(s.now(),s.now() if data.get('read') and visible_receipts else None,s.now() if downloaded else None,s.now() if played and visible_receipts else None,mid,user))
                if not c.execute('SELECT 1 FROM congochat_receipts WHERE message_id=? AND downloaded_at IS NULL',(mid,)).fetchone() and row['media_path']:
                    media_file(row['media_path']).unlink(missing_ok=True)
                    c.execute("UPDATE congochat_messages SET media_path='' WHERE id=?",(mid,))
                if not c.execute('SELECT 1 FROM congochat_receipts WHERE message_id=? AND delivered_at IS NULL',(mid,)).fetchone():
                    c.execute("UPDATE congochat_messages SET body='' WHERE id=?",(mid,))
            else:
                if row['sender_id']!=user: raise s.Problem('Ce message ne vous appartient pas.',403)
                if s.now()-row['created_at']>900 and path=='edit': raise s.Problem('Modification possible pendant 15 minutes.')
                if path=='edit':
                    if row['deleted_at'] or row['kind']!='text': raise s.Problem('Message non modifiable.')
                    c.execute('UPDATE congochat_messages SET body=?,edited_at=?,revision=revision+1 WHERE id=?',(s.text(data,'body',1,8000),s.now(),mid))
                    c.execute('UPDATE congochat_receipts SET delivered_at=NULL WHERE message_id=?',(mid,))
                else:
                    if row['media_path']: media_file(row['media_path']).unlink(missing_ok=True)
                    c.execute("UPDATE congochat_messages SET body='',media_path='',deleted_at=? WHERE id=?",(s.now(),mid))
            event(c,users,'message',mid)
            return {'ok':True}
        if path=='block':
            other=s.text(data,'user_id')
            if other==user or not profile(c,other): raise s.Problem('Contact invalide.')
            if data.get('blocked',True): c.execute('INSERT OR IGNORE INTO congochat_blocks VALUES (?,?)',(user,other))
            else: c.execute('DELETE FROM congochat_blocks WHERE user_id=? AND blocked_id=?',(user,other))
            return {'ok':True}
        if path=='status':
            sid=s.uid();body=s.text(data,'body',1,1000)
            c.execute('INSERT INTO congochat_statuses VALUES (?,?,?,?,?,?,?,?)',(sid,user,body,'#075E54','','',s.now(),s.now()+86400))
            return {'id':sid}
        if path in ('status-view','status-delete'):
            sid=s.text(data,'status_id')
            row=c.execute('SELECT * FROM congochat_statuses WHERE id=? AND expires_at>?',(sid,s.now())).fetchone()
            if not row: raise s.Problem('Statut expiré.',404)
            if path=='status-delete':
                if row['user_id']!=user: raise s.Problem('Statut inaccessible.',403)
                c.execute('DELETE FROM congochat_statuses WHERE id=?',(sid,))
            else:
                if blocked(c,user,row['user_id']) or (row['user_id']!=user and preferences(c,row['user_id'])['status_visibility']=='nobody'): raise s.Problem('Statut inaccessible.',403)
                if row['user_id']!=user and not c.execute('SELECT 1 FROM congochat_members a JOIN congochat_members b ON a.thread_id=b.thread_id WHERE a.user_id=? AND b.user_id=?',(user,row['user_id'])).fetchone(): raise s.Problem('Statut inaccessible.',403)
                c.execute('INSERT OR IGNORE INTO congochat_status_views VALUES (?,?,?)',(sid,user,s.now()))
            return {'ok':True}
        if path=='call':
            tid=s.text(data,'thread_id');thread=member(c,user,tid)
            peers=[u for u in participants(c,tid) if u!=user]
            if thread['kind']!='direct' or len(peers)!=1: raise s.Problem('Les appels sont individuels.')
            if blocked(c,user,peers[0]): raise s.Problem('Contact bloqué.',403)
            if c.execute("SELECT 1 FROM congochat_calls WHERE state IN ('ringing','accepted') AND (caller_id IN (?,?) OR callee_id IN (?,?))",(user,peers[0],user,peers[0])).fetchone(): raise s.Problem('Un participant est déjà en appel.',409)
            mode=data.get('mode','audio')
            if mode not in ('audio','video'): raise s.Problem('Type d’appel invalide.')
            cid=s.uid();c.execute("INSERT INTO congochat_calls(id,thread_id,caller_id,callee_id,state,created_at,updated_at,mode) VALUES (?,?,?,?,'ringing',?,?,?)",(cid,tid,user,peers[0],s.now(),s.now(),mode))
            return {'id':cid}
        if path=='call-state':
            cid=s.text(data,'call_id');call=call_for(c,user,cid);state=data.get('state')
            allowed=(call['state']=='ringing' and ((state in ('accepted','declined') and user==call['callee_id']) or state=='ended')) or (call['state']=='accepted' and state=='ended')
            if not allowed: raise s.Problem('Transition d’appel invalide.',409)
            c.execute('UPDATE congochat_calls SET state=?,updated_at=?,caller_seen=?,callee_seen=?,accepted_at=CASE WHEN ?=\'accepted\' THEN ? ELSE accepted_at END WHERE id=?',(state,s.now(),s.now(),s.now(),state,s.now(),cid))
            return {'ok':True}
    raise s.Problem('Action inconnue.',404)


def finish_message(c,mid,tid,user,users):
    c.executemany('INSERT INTO congochat_receipts(message_id,user_id) VALUES (?,?)',[(mid,u) for u in users if u!=user])
    c.execute('UPDATE congochat_threads SET updated_at=? WHERE id=?',(s.now(),tid))
    event(c,users,'message',mid)


def upload(user,tid,client,filename,mime,payload,caption=''):
    if not isinstance(caption,str) or len(caption)>1000: raise s.Problem('Légende trop longue.')
    if not 8<=len(client)<=100: raise s.Problem('Identifiant de transfert invalide.')
    if not payload or len(payload)>MAX_MEDIA: raise s.Problem('Fichier limité à 64 Mo.',413)
    if not re.fullmatch(r'[a-zA-Z0-9.+_-]+/[a-zA-Z0-9.+_-]+',mime): mime='application/octet-stream'
    mid=s.uid();path=media_root()/mid
    with s.db(True) as c:
        thread=member(c,user,tid);users=participants(c,tid)
        if thread['kind']=='direct' and any(blocked(c,user,u) for u in users): raise s.Problem('Contact bloqué.',403)
        old=c.execute('SELECT id FROM congochat_messages WHERE sender_id=? AND client_id=?',(user,client)).fetchone()
        if old: return {'message':message(c,old[0])}
        total=c.execute("SELECT COALESCE(SUM(media_size),0) FROM congochat_messages WHERE sender_id=? AND media_path<>''",(user,)).fetchone()[0]
        if total+len(payload)>512*1024*1024: raise s.Problem('Quota temporaire de 512 Mo atteint.',413)
        kind=mime.split('/')[0] if mime.split('/')[0] in ('image','video','audio') else 'file'
        try:
            with path.open('xb') as out: out.write(payload)
            path.chmod(0o600)
            c.execute('INSERT INTO congochat_messages(id,thread_id,sender_id,kind,mime,filename,media_path,media_size,created_at,client_id,sha256,body) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(mid,tid,user,kind,mime,Path(filename).name[:200],str(path),len(payload),s.now(),client,hashlib.sha256(payload).hexdigest(),caption))
            finish_message(c,mid,tid,user,users)
            return {'message':message(c,mid)}
        except BaseException:
            path.unlink(missing_ok=True)
            raise


def call_for(c,user,cid):
    row=c.execute('SELECT * FROM congochat_calls WHERE id=? AND (caller_id=? OR callee_id=?)',(cid,user,user)).fetchone()
    if not row: raise s.Problem('Appel inaccessible.',404)
    return row


def cleanup():
    global _last_cleanup
    if s.now()-_last_cleanup<30 or not _cleanup_lock.acquire(False): return
    try:
        with s.db(True) as c:
            c.execute("UPDATE congochat_calls SET state='ended',updated_at=? WHERE (state='ringing' AND created_at<?) OR (state='accepted' AND (COALESCE(caller_seen,updated_at)<? OR COALESCE(callee_seen,updated_at)<?))",(s.now(),s.now()-60,s.now()-45,s.now()-45))
            c.execute('DELETE FROM congochat_statuses WHERE expires_at<=?',(s.now(),))
            for row in c.execute("SELECT id,media_path FROM congochat_messages WHERE created_at<? AND (body<>'' OR media_path<>'')",(s.now()-RETENTION,)):
                if row['media_path']: media_file(row['media_path']).unlink(missing_ok=True)
                c.execute("UPDATE congochat_messages SET body='',media_path='' WHERE id=?",(row['id'],))
            c.execute('DELETE FROM congochat_events WHERE created_at<?',(s.now()-RETENTION,))
            c.execute('DELETE FROM congochat_tokens WHERE expires_at<?',(s.now(),))
            c.execute("DELETE FROM congochat_signals WHERE created_at<? OR call_id IN (SELECT id FROM congochat_calls WHERE state IN ('ended','declined'))",(s.now()-86400,))
        _last_cleanup=s.now()
    finally: _cleanup_lock.release()
