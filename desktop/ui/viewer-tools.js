(() => {
  const header=document.querySelector('.top-actions');
  if(!header||header.querySelector('.desktop-connection'))return;
  const key=__LOCALCINEMA_KEY__;
  const ask=async(action,fields={})=>{
    const result=await window.pywebview.api.request(action,{...fields,key});
    if(!result.ok)throw Error(result.error);
    return result;
  };
  const make=(tag,label,className)=>{
    const node=document.createElement(tag);
    node.textContent=label;node.className=className||'';
    if(tag==='button')node.type='button';
    return node;
  };
  const toggle=make('button','Change server','desktop-connection icon-button');
  toggle.setAttribute('aria-haspopup','dialog');
  const panel=make('dialog','','desktop-server-menu');
  const heading=make('strong','Change server');
  const message=make('p','');message.setAttribute('role','status');
  const rows=make('div','');
  const refresh=make('button','Search again','secondary-button');
  const manual=make('button','Enter address manually','secondary-button');
  const close=make('button','Close','secondary-button');
  const css=make('style',
    '#refresh,.card .more{display:none!important}.desktop-server-menu{position:fixed;inset:65px 16px auto auto;margin:0;width:min(325px,calc(100% - 32px));color:#fff;background:#201c21;border:1px solid #494048;border-radius:12px;padding:14px}.desktop-server-menu::backdrop{background:#0003}.desktop-server-menu p{color:#c5bbc2;font-size:13px}.desktop-server-menu .server-option{display:flex;justify-content:space-between;width:100%;margin:6px 0}.desktop-server-menu button{margin:2px}');
  document.head.append(css);
  async function find(){
    refresh.disabled=true;message.textContent='Looking for servers…';rows.replaceChildren();
    try{
      const {servers}=await ask('menu_servers');
      message.textContent=servers.length?'Choose another server.':'No other servers found.';
      for(const server of servers){
        const button=make('button','','server-option secondary-button');
        const icon=make('span',server.device==='computer'?'▣':'▤');icon.setAttribute('aria-hidden','true');
        button.append(icon,make('span',server.name),make('span','Connect'));
        button.onclick=async()=>{
          if(window.LocalCinemaImportActive?.()){message.textContent='Finish or cancel the import before switching servers.';return;}
          button.disabled=true;message.textContent='Checking the new server…';
          try{const target=await ask('menu_verify',{url:server.url,id:server.id});location.assign(target.url);}
          catch(error){message.textContent=error.message;button.disabled=false;}
        };
        rows.append(button);
      }
    }catch(error){message.textContent=error.message;}
    finally{refresh.disabled=false;}
  }
  refresh.onclick=find;
  close.onclick=()=>panel.close();
  manual.onclick=async()=>{
    if(window.LocalCinemaImportActive?.()){message.textContent='Finish or cancel the import before opening manual discovery.';return;}
    const target=await ask('home');location.assign(target.url);
  };
  panel.append(heading,message,rows,refresh,manual,close);document.body.append(panel);
  toggle.onclick=()=>{if(!panel.open){panel.showModal();find();}};
  header.append(toggle);
  addEventListener('keydown',event=>{
    if(event.ctrlKey&&event.shiftKey&&event.code==='KeyS'){event.preventDefault();toggle.click();}
  });
  const folder=document.getElementById('personal-folder-cancel');
  if(folder){
    const open=make('button','Open server folder settings','secondary-button');
    open.onclick=async()=>{
      try{await ask('open_local_folder');open.textContent='Continue in LocalCinema Server';}
      catch(error){open.textContent=error.message;}
    };
    folder.before(open);
  }
})();
