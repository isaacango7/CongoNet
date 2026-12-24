// No npm dependency: Chrome DevTools Protocol via Node's built-in WebSocket.
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {X509Certificate,createHash} from 'node:crypto';
const root=resolve(import.meta.dirname,'..');
const folder=await mkdtemp(join(tmpdir(),'congo-browser-'));
const services=spawn(join(root,'.venv/bin/python'),['-u',join(root,'tests/browser_server.py')],{cwd:root,stdio:['ignore','pipe','pipe']});
let chrome, ws, popupWs;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,label,timeout=15000){const end=Date.now()+timeout;let last;while(Date.now()<end){try{const result=await fn();if(result)return result;}catch(e){last=e;}await sleep(150);}throw new Error('Timeout: '+label+(last?' '+last.message:''));}
try{
 let stdout='';services.stdout.on('data',chunk=>stdout+=chunk.toString());services.stderr.on('data',chunk=>process.stderr.write(chunk));
 const config=await until(()=>{const first=stdout.split('\n')[0];if(first.startsWith('{')&&first.endsWith('}'))return JSON.parse(first);},'test server');
 const cert=new X509Certificate(await readFile(join(process.env.CONGO_PKI||join(process.env.HOME,'CongoNetPKI'),'congo-platform.crt')));
 const spki=createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64');
 chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--no-proxy-server','--remote-debugging-port=0','--user-data-dir='+folder,'--host-resolver-rules=MAP *.congo.cd 127.0.0.1','--ignore-certificate-errors-spki-list='+spki,'about:blank'],{stdio:['ignore','ignore','pipe']});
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
 await call('Page.navigate',{url:`https://compte.congo.cd:${config.port}/`});
 await waitText('Créer un compte');await click('[data-action="register-mode"]');
 await fill('first_name','Isaac');await fill('last_name','Développeur');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Votre adresse congo.cd');
 await fill('username','isaacbrowser');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Sécurisez votre compte');
 await fill('password','Ma phrase privée CongoNet 2026!');await fill('confirm_password','Ma phrase privée CongoNet 2026!');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Bonjour, Isaac.');
 await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
 let shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/congo-account-mobile.png',Buffer.from(shot.data,'base64'));
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
 await call('Page.navigate',{url:`https://console.congo.cd:${config.port}/`});await waitText('Continuer avec Compte Congolais');await call('Runtime.evaluate',{expression:'document.querySelector("[data-action=popup-login]").click()',userGesture:true});
 const popup=await until(async()=>{const pages=await(await fetch('http://127.0.0.1:'+port+'/json')).json();return pages.find(t=>t.type==='page'&&t.id!==targets.find(x=>x.type==='page').id);},'account popup');
 popupWs=new WebSocket(popup.webSocketDebuggerUrl);await new Promise((res,rej)=>{popupWs.onopen=res;popupWs.onerror=rej;});
 let popId=0;const popPending=new Map();popupWs.onmessage=event=>{const m=JSON.parse(event.data);if(m.id&&popPending.has(m.id)){const p=popPending.get(m.id);popPending.delete(m.id);m.error?p.reject(new Error(m.error.message)):p.resolve(m.result);}};
 function popCall(method,params={}){const id=++popId;return new Promise((resolve,reject)=>{popPending.set(id,{resolve,reject});popupWs.send(JSON.stringify({id,method,params}));});}
 async function popEval(expression){const r=await popCall('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.text);return r.result.value;}
 await popCall('Runtime.enable');await until(async()=>String(await popEval('document.body?.innerText')).includes('Continuer vers CongoNet Console'),'popup account choice');
 await popEval('document.querySelector("[data-action=authorize]").click()');await waitText('Votre espace de création.');
 await click('[data-action="new-project"]');await waitText('Nouveau projet');await fill('name','Atelier CongoNet');await fill('description','Apprendre et partager sur le réseau local.');await evaluate('document.querySelector("form").requestSubmit()');await waitText('Domaine CongoNet');
 await fill('domain','atelier-browser');await evaluate('document.querySelector("form[data-form=reserve]").requestSubmit()');await waitText('Réservé à ce projet');
 await fill('endpoint',`http://127.0.0.1:${config.backend_port}`);await evaluate('document.querySelector("form[data-form=project-update]").requestSubmit()');await until(()=>evaluate('document.querySelector("#endpoint").value==='+JSON.stringify(`http://127.0.0.1:${config.backend_port}`)),'saved endpoint');
 // Wait until the POST refresh has replaced the form before publishing.
 await sleep(500);await click('[data-action="publish"]');await waitText('Projet publié. Indexation en attente.');
 shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/congo-console-desktop.png',Buffer.from(shot.data,'base64'));
 await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:'light'}]});shot=await call('Page.captureScreenshot',{format:'png'});await writeFile('/tmp/congo-console-light.png',Buffer.from(shot.data,'base64'));
 await call('Page.navigate',{url:`https://atelier-browser.congo.cd:${config.port}/`});await waitText('Application publiée avec succès');
 if(exceptions.length)throw new Error('Browser exceptions: '+exceptions.join('; '));
 console.log('PASS: registration, mobile account UI, SSO, project creation, domain reservation, publication, real HTTPS application.');
 console.log('Screenshots: /tmp/congo-account-mobile.png, /tmp/congo-console-desktop.png, /tmp/congo-console-light.png');
}finally{
 if(ws)ws.close();if(popupWs&&popupWs.readyState===WebSocket.OPEN)popupWs.close();
 if(chrome){chrome.kill('SIGTERM');await sleep(600);}
 services.kill('SIGINT');await sleep(600);
 await rm(folder,{recursive:true,force:true});
}
