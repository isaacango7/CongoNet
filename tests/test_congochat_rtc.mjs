// Real desktop Chromium WebRTC integration with synthetic camera/microphone.
// Android permissions, audio routing and device lifecycle still need phone tests.
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createServer} from 'node:http';
import assert from 'node:assert/strict';
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const html=await readFile(new URL('../mobile/congochat/app/src/main/assets/rtc.html',import.meta.url));
const server=createServer((req,res)=>{res.setHeader('Content-Type','text/html');res.end(html)});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=await mkdtemp(join(tmpdir(),'congochat-rtc-'));
const chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--no-proxy-server','--disable-background-networking','--disable-extensions','--disable-component-update','--no-first-run','--no-default-browser-check','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--autoplay-policy=no-user-gesture-required','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sockets=[];
async function until(fn,label,ms=20000){const end=Date.now()+ms;while(Date.now()<end){try{const v=await fn();if(v)return v}catch{}await delay(200)}throw Error('Timeout: '+label)}
class CDP{
 constructor(url){this.ws=new WebSocket(url);sockets.push(this.ws);this.seq=0;this.pending=new Map();this.listeners=[];this.ready=new Promise(r=>this.ws.addEventListener('open',r));this.ws.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.id){const p=this.pending.get(m.id);this.pending.delete(m.id);if(p)m.error?p.reject(Error(m.error.message)):p.resolve(m.result)}else this.listeners.forEach(f=>f(m))});}
 async call(method,params={}){await this.ready;return new Promise((resolve,reject)=>{const id=++this.seq;const timer=setTimeout(()=>{this.pending.delete(id);reject(Error('CDP timeout: '+method))},30000);this.pending.set(id,{resolve:v=>{clearTimeout(timer);resolve(v)},reject:e=>{clearTimeout(timer);reject(e)}});this.ws.send(JSON.stringify({id,method,params}))})}
 async eval(expression){const r=await this.call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value}
}
try{
 const raw=await until(()=>readFile(join(profile,'DevToolsActivePort'),'utf8'),'Chrome startup');const port=raw.split('\n')[0];
 const tabs=[];for(let i=0;i<2;i++){const info=await (await fetch('http://127.0.0.1:'+port+'/json/new?'+('http://127.0.0.1:'+server.address().port),{method:'PUT'})).json();const c=new CDP(info.webSocketDebuggerUrl);await c.call('Runtime.enable');await c.call('Page.enable');await c.call('Page.navigate',{url:new URL('../mobile/congochat/app/src/main/assets/rtc.html',import.meta.url).href});await until(()=>c.eval("typeof start==='function'"),'page loaded',45000).catch(async e=>{console.log(await c.eval('({url:location.href,state:document.readyState,body:document.body.innerText.slice(0,500)})'));throw e});await c.call('Runtime.addBinding',{name:'rtcSignal'});await c.eval("window.Native={signal:s=>rtcSignal(s),status:s=>window.lastStatus=s,failed:()=>window.captureFailed=true}");tabs.push(c);}
 const errors=[];
 tabs.forEach((c,i)=>c.listeners.push(m=>{if(m.method==='Runtime.bindingCalled'&&m.params.name==='rtcSignal')tabs[1-i].eval('receive('+m.params.payload+')').catch(e=>errors.push(e.message));}));
 // Callee signals readiness before caller has its media, exercising the queue.
 await tabs[1].eval('start({caller:false,iceServers:[]})');await tabs[0].eval('start({caller:true,iceServers:[]})');
 await until(async()=>{const states=await Promise.all(tabs.map(c=>c.eval("pc&&pc.connectionState")));return states.every(s=>s==='connected')},'duplex connected',30000);
 async function stats(c){return c.eval("pc.getStats().then(r=>{let video=0,audio=0;r.forEach(s=>{if(s.type==='inbound-rtp'){if(s.kind==='video')video+=s.framesDecoded||0;if(s.kind==='audio')audio+=s.packetsReceived||0}});return {video,audio}})")}
 await until(async()=>{const s=await Promise.all(tabs.map(stats));return s.every(x=>x.video>5&&x.audio>5)},'bidirectional audio/video frames');
 await tabs[0].eval('setCamera(false)');assert.equal(await tabs[0].eval('stream.getVideoTracks().length'),0);
 await tabs[0].eval('setCamera(true)');await tabs[0].eval('offer(true)');
 await until(async()=>await tabs[0].eval("pc.connectionState==='connected'"),'ICE restart');
 const before=await stats(tabs[1]);await delay(1800);const after=await stats(tabs[1]);assert(after.video>before.video,'camera resumed');
 await tabs[0].eval('toggleMic()');assert.equal(await tabs[0].eval('stream.getAudioTracks()[0].enabled'),false);
 await tabs[0].eval('visibility(true)');await until(async()=>await tabs[0].eval('stream.getVideoTracks().length===0'),'background camera stopped');
 await tabs[0].eval('visibility(false)');await until(async()=>await tabs[0].eval('stream.getVideoTracks().length===1'),'foreground camera restored');
 assert.deepEqual(errors,[]);console.log('PASS: real WebRTC duplex media, early signalling, camera off/on, ICE restart, microphone mute, background camera lifecycle');console.log(await Promise.all(tabs.map(stats)));
 for(const c of tabs)await c.eval('stop()');
}finally{for(const ws of sockets)ws.close();chrome.kill('SIGTERM');server.close();await delay(1000);await rm(profile,{recursive:true,force:true,maxRetries:3});}
