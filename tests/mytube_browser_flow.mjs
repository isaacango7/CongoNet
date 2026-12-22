// No npm dependency: Chrome DevTools Protocol via Node's built-in WebSocket.
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {X509Certificate,createHash} from 'node:crypto';
const root=resolve(import.meta.dirname,'..');
const folder=await mkdtemp(join(tmpdir(),'wanet-browser-'));
const services=spawn(join(root,'.venv/bin/python'),['-u',join(root,'tests/browser_server.py')],{cwd:root,env:{...process.env,MYTUBE_BROWSER_TEST:'1'},stdio:['ignore','pipe','pipe']});
let chrome, ws;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,label,timeout=15000){const end=Date.now()+timeout;let last;while(Date.now()<end){try{const result=await fn();if(result)return result;}catch(e){last=e;}await sleep(150);}throw new Error('Timeout: '+label+(last?' '+last.message:''));}
try{
 let stdout='';services.stdout.on('data',chunk=>stdout+=chunk.toString());services.stderr.on('data',chunk=>process.stderr.write(chunk));
 const config=await until(()=>{const first=stdout.split('\n')[0];if(first.startsWith('{')&&first.endsWith('}'))return JSON.parse(first);},'test server');
 const cert=new X509Certificate(await readFile(join(process.env.WANET_PKI||join(process.env.HOME,'WanetLinkPKI'),'wanet-platform.crt')));
 const spki=createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64');
 chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--no-proxy-server','--remote-debugging-port=0','--user-data-dir='+folder,'--host-resolver-rules=MAP *.wanet.com 127.0.0.1, MAP wanetlink.com 127.0.0.1, MAP *.wanetlink.com 127.0.0.1','--ignore-certificate-errors-spki-list='+spki,'about:blank'],{stdio:['ignore','ignore','pipe']});
 let stderr='';chrome.stderr.on('data',chunk=>stderr+=chunk.toString());
 const browserURL=await until(()=>stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/)?.[1],'Chrome');
 const port=new URL(browserURL).port;
 const targets=await (await fetch('http://127.0.0.1:'+port+'/json')).json();
 ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise((res,rej)=>{ws.onopen=res;ws.onerror=rej;});
 let next=0;const pending=new Map();const exceptions=[];
 ws.onmessage=event=>{const m=JSON.parse(event.data);if(m.id){const p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p.reject(new Error(m.error.message)):p.resolve(m.result);}}else if(m.method==='Runtime.exceptionThrown')exceptions.push(m.params.exceptionDetails.text);};
 function call(method,params={}){const id=++next;return new Promise((resolve,reject)=>{pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});}
 async function evaluate(expression){const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
 const click=selector=>evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
 const text=()=>evaluate('document.body.innerText');
 const waitText=value=>until(async()=>String(await text()).includes(value),value);
 const fill=(name,value)=>evaluate(`document.querySelector('[name="${name}"]').value=${JSON.stringify(value)}`);
 await call('Runtime.enable');await call('Page.enable');
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
 await call('Page.navigate',{url:`https://compte.wanet.com:${config.port}/`});
 await waitText('Créer un compte');await click('[data-action="register-mode"]');
 await fill('first_name','Isaac');await fill('last_name','Créateur');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Votre adresse Wanet');
 await fill('username','mytubecreator');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Sécurisez votre compte');
 await fill('password','Ma phrase privée MyTube 2026!');await fill('confirm_password','Ma phrase privée MyTube 2026!');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Bonjour, Isaac.');
 await call('Page.navigate',{url:`https://mytube.wanet.com:${config.port}/`});
 await waitText('Les premières vidéos commencent avec vous.');await waitText('Continuer avec Wanet Compte');
 await evaluate('window.open=(url,name,features)=>{window.__wanetPopup={url,name,features};return {}};document.querySelector("[data-action=popup-login]").click()');
 if((await evaluate('window.__wanetPopup?.url'))!=='/login')throw new Error('MyTube login popup missing');
 await call('Page.navigate',{url:`https://mytube.wanet.com:${config.port}/login`});await waitText('Continuer vers MyTube');await click('[data-action="authorize"]');
 await waitText('Les premières vidéos commencent avec vous.');await click('[data-action="create"]');await waitText('Créez votre chaîne');
 await fill('name','Atelier Wanet');await fill('handle','atelierwanet');await fill('description','Créations et découvertes sur notre réseau local.');await evaluate('document.querySelector("form[data-form=channel]").requestSubmit()');await waitText('Publier une vidéo');await click('a[href="/upload"]');await waitText('Mettre en ligne une vidéo');
 const doc=await call('DOM.getDocument');const input=await call('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'#video-file'});
 await call('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[config.sample_path]});
 await fill('title','Premiers pas en programmation');await evaluate('document.querySelector("form[data-form=upload]").requestSubmit()');
 await waitText('Envoi terminé.');await click('a[href="/studio"]');await waitText('Privée');await click('[data-action="edit"]');
 await evaluate('document.querySelector("form[data-form=video-edit] [name=description]").value="Un cours de découverte publié sur MyTube, disponible sans Internet extérieur."');
 await evaluate('document.querySelector("form[data-form=video-edit] [name=category]").value="Éducation"');
 await evaluate('document.querySelector("form[data-form=video-edit] [name=visibility]").value="public"');
 await evaluate('document.querySelector("form[data-form=video-edit]").requestSubmit()');await waitText('Votre vidéo est publiée.');
 await click('#studio-list a[data-nav]');await until(()=>evaluate('location.pathname==="/watch"'),'watch route');await waitText('Premiers pas en programmation');await waitText('Un cours de découverte publié sur MyTube');
 await until(()=>evaluate('document.getElementById("player")?.duration > 0'),'video metadata',30000);
 await call('Runtime.evaluate',{expression:'document.getElementById("player").play()',awaitPromise:true,userGesture:true});
 await until(()=>evaluate('document.getElementById("player").currentTime > .2'),'video playback');
 await evaluate('document.getElementById("player").pause(); document.getElementById("player").currentTime=2');
 await until(()=>evaluate('Math.abs(document.getElementById("player").currentTime-2)<.2'),'video seeking');
 await click('[data-action="like"]');await until(()=>evaluate('document.querySelector("[data-action=like]").getAttribute("aria-pressed")==="true"'),'like');
 await click('[data-action="save"]');await waitText('Enregistrée');
 await fill('body','Ça fonctionne hors ligne !');await evaluate('document.querySelector("form[data-form=comment]").requestSubmit()');await waitText('Ça fonctionne hors ligne !');
 let shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/mytube-watch-desktop.png',Buffer.from(shot.data,'base64'));
 await click('a[href="/?scope=saved"]');await waitText('À regarder plus tard');await waitText('Premiers pas en programmation');
 await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
 shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/mytube-mobile.png',Buffer.from(shot.data,'base64'));
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
 await click('a[href^="/channel?id="]');await waitText('Playlists');await waitText('À propos');
 shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/mytube-channel.png',Buffer.from(shot.data,'base64'));
 await call('Page.navigate',{url:`https://wanetlink.com:${config.port}/`});await waitText('Un réseau numérique qui vous appartient.');
 shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/wanetlink-home.png',Buffer.from(shot.data,'base64'));
 for(const path of ['/ecosysteme.html','/fonctionnement.html','/developpeurs.html']){await call('Page.navigate',{url:`https://wanetlink.com:${config.port}${path}`});await waitText('Continuez sur le réseau.');}
 if(exceptions.length)throw new Error('Browser exceptions: '+exceptions.join('; '));
 console.log('PASS: Wanet SSO, channel creation, actual file upload, conversion, public publication, playback, seeking, likes, comments and saved videos.');
 console.log('Screenshots: /tmp/mytube-watch-desktop.png, /tmp/mytube-mobile.png, /tmp/mytube-channel.png, /tmp/wanetlink-home.png');
}finally{
 if(ws)ws.close();
 if(chrome){chrome.kill('SIGTERM');await sleep(600);}
 services.kill('SIGINT');await sleep(600);
 await rm(folder,{recursive:true,force:true});
}
