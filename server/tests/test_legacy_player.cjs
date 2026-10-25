// Focused lifecycle regression using the real ES5 client and a small DOM/XHR fixture.
const fs = require('fs');
const vm = require('vm');
const assert = require('assert/strict');
const source = fs.readFileSync(require('path').join(__dirname,'../legacy.js'),'utf8');

async function scenario(kind) {
  const elements = {}, listeners = {}, timers = new Map(); let nextTimer=0;
  function element(tag='div') {
    return {tagName:tag.toUpperCase(),style:{objectFit:''},children:[],value:'',_text:'',get textContent(){return this._text;},set textContent(value){this._text=value;this.children=[];},attributes:{},
      appendChild(child){this.children.push(child);return child;},setAttribute(k,v){this.attributes[k]=v;},
      removeAttribute(k){delete this.attributes[k];if(k==='src')this.src='';},
      addEventListener(k,fn){this['on'+k]=fn;},focus(){document.activeElement=this;},
      querySelector(){return null;},getBoundingClientRect(){return {left:0,top:0,width:100,height:50};}};
  }
  const document={body:element(),activeElement:null,getElementById(id){return elements[id]||(elements[id]=element());},
    createElement:element,createTextNode(text){return {textContent:text};},
    addEventListener(name,fn){listeners[name]=fn;},querySelectorAll(){return [];}};
  const video=document.getElementById('media');let loads=0,plays=0;
  Object.assign(video,{currentTime:0,duration:120,volume:.5,ended:false,paused:true,
    load(){loads++;},play(){plays++;this.paused=false;return Promise.resolve();},pause(){this.paused=true;}});
  const watch=document.getElementById('watch');
  if(kind==='standard'||kind==='reject')watch.requestFullscreen=()=>{
    if(kind==='reject')return Promise.reject(new Error('restricted'));
    document.fullscreenElement=watch;listeners.fullscreenchange();return Promise.resolve();};
  if(kind==='webkit')watch.webkitRequestFullScreen=()=>{document.webkitCurrentFullScreenElement=watch;listeners.webkitfullscreenchange();};
  if(kind==='native')video.webkitEnterFullscreen=()=>{video.webkitDisplayingFullscreen=true;video.onwebkitbeginfullscreen();};
  document.exitFullscreen=()=>{document.fullscreenElement=null;document.webkitCurrentFullScreenElement=null;listeners.fullscreenchange();return Promise.resolve();};
  video.webkitExitFullscreen=()=>{video.webkitDisplayingFullscreen=false;video.onwebkitendfullscreen();};
  function XHR(){this.open=(method,path)=>{this.path=path;};this.setRequestHeader=()=>{};this.send=()=>{
    const data=this.path==='/api/profiles'?{profiles:[{id:'p',name:'QA',avatar:'fox'}],currentId:'p'}:
      this.path==='/api/library'?{videos:Array.from({length:27},(_,index)=>({id:index?'movie'+index:'movie',name:'Test '+index,hasPreview:false}))}:
      {progress:{movie:35},settings:{volume:.4,fitMode:'fit'}};
    this.status=200;this.responseText=JSON.stringify(data);this.onload();};}
  vm.runInNewContext(source,{document,window:{addEventListener(){}},XMLHttpRequest:XHR,
    setTimeout(fn){timers.set(++nextTimer,fn);return nextTimer;},clearTimeout(id){timers.delete(id);},Date,JSON,Number,isFinite,Error});
  assert.equal(elements.library.children.length,24);
  elements.library.children[0].children[0].onclick();video.onloadedmetadata();
  assert.equal(video.currentTime,35);assert.equal(video.volume,.4);
  const before={source:video.src,loads,plays};
  elements.full.onclick();await Promise.resolve();await Promise.resolve();
  assert.equal(video.src,before.source);assert.equal(video.currentTime,35);assert.equal(loads,before.loads);assert.equal(plays,before.plays);
  assert.equal(video.paused,false);
  if(kind==='missing'||kind==='reject')assert.match(elements.error.textContent,/Theater view/);
  else {assert.equal(elements.full.textContent,'Return to theater view');elements.full.onclick();assert.equal(video.src,before.source);assert.equal(loads,before.loads);}
  elements['close-basic'].onclick();assert.equal(elements.watch.style.display,'none');assert.equal(video.paused,true);
  elements.next.onclick();assert.equal(elements.library.children.length,3);
  elements.previous.onclick();assert.equal(elements.library.children.length,24);
}
(async()=>{for(const kind of ['standard','webkit','native','missing','reject'])await scenario(kind);console.log('PASS: standard, prefixed, native, absent and rejected fullscreen; source/time retained; exit cleanup.');})().catch(error=>{console.error(error);process.exitCode=1;});
