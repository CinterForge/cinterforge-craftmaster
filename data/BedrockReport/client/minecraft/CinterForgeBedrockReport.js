/* Bedrock Report: one world inventory served by Terminal, no alternate state store. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const notice = $('notice');
  const hosted = document.documentElement.hasAttribute('data-hosted');
  const managed = document.documentElement.hasAttribute('data-management');
  const management = (action, data={}) => api('/api/craftmaster/manage/'+action,data);
  let inventory;
  let busy = false;
  let refreshSequence = 0;
  let lastNoticeAt = 0;
  const report = (text, error = false) => {
    notice.textContent = String(text || '');notice.classList.toggle('error', error);
    lastNoticeAt = Date.now();
  };
  async function api(url, data) {
    const response = await fetch(url, {method: data === undefined ? 'GET' : 'POST', credentials:'same-origin', cache:'no-store',
      headers: data === undefined ? {} : {'Content-Type':'application/json'},
      ...(data === undefined ? {} : {body:JSON.stringify(data)})});
    const result = await response.json().catch(() => null);
    if (!response.ok) throw new Error(result?.error || `HTTP ${response.status} from ${url}`);
    if (!result) throw new Error(`Invalid response from ${url} (HTTP ${response.status})`);
    return result;
  }
  const send = (action, payload = {}) => parent.postMessage({type:'cinter-bedrock-report', action, ...payload}, location.origin);
  function date(value) {return value ? new Date(value * 1000).toLocaleString() : 'Unknown';}
  function shortDate(value) {return value ? new Date(value * 1000).toLocaleDateString(undefined,{month:'numeric',day:'numeric',year:'2-digit'}) : 'Unknown';}
  function button(text, action, disabled = false) {
    const node = document.createElement('button');node.type='button';node.textContent=text;node.title=text;node.disabled=disabled;
    node.addEventListener('click', () => void act(action));return node;
  }
  async function operation(message, task) {
    if (busy) { report('An operation is already running; see the progress above.');return; }
    busy=true;report(message);
    if (inventory) render();
    const started=Date.now();
    const heartbeat=setInterval(() => {
      if (Date.now()-lastNoticeAt >= 12000) {
        report(message+' · '+Math.floor((Date.now()-started)/1000)+'s elapsed; see the Server log for details');
      }
    },12000);
    let outcome = 'Completed';
    let failure = null;
    try {outcome=(await task()) || outcome;} catch (error) {failure=error;}
    finally {
      clearInterval(heartbeat);
      // Keep operations serialized through refresh, then render once more with
      // busy cleared. Otherwise a refresh during busy permanently disables
      // Update for Bedrock until the user manually refreshes the entire page.
      try {await refresh();} catch (error) {
        failure= failure || new Error('Could not refresh Bedrock state: '+error.message);
      }
      busy=false;
      if (inventory) render();
      report(failure ? failure.message : outcome,!!failure);
    }
  }
  async function convert(world) {
    report('Updating '+world.command_name+' for Bedrock…');
    const job = await api('/api/craftmaster/map/run', {name:world.id});
    if (!job?.map?.id) throw new Error('CraftMaster did not create a conversion tab');
    let previous = '';
    while (true) {
      await new Promise(resolve => setTimeout(resolve,1500));
      const progress=await api('/api/craftmaster/map/status?id='+encodeURIComponent(job.map.id));
      if (progress.message && progress.message !== previous){
        previous=progress.message;report('CraftMaster: '+previous);
      }
      if(progress.phase==='failed')throw new Error(progress.message || 'CraftMaster conversion failed');
      if(progress.phase==='ready')return;
    }
  }
  async function managedConvert(world, replace_gameplay) {
    // The same live Atlas preview used by native Test, on the existing 20330 service.
    const prefix='/atlas/'+encodeURIComponent(world.id)+'/live/';
    const tab=window.open('about:blank','_blank');
    if(tab){tab.document.title='CraftMaster Live Map';tab.document.body.textContent='Preparing live map…';}
    let pending=true, opened=false;
    const poll=async()=>{
      while(pending && !opened){
        try{
          const state=await api(prefix+'test-state');
          if(pending && state.phase==='live'){
            if(tab && !tab.closed){tab.location.replace(prefix);opened=true;}
            else report('Live map available. Open Map from the report after conversion.');
          }
        }catch(_){}
        if(pending&&!opened)await new Promise(resolve=>setTimeout(resolve,1000));
      }
    };
    const request=management('convert',{id:world.id,replace_gameplay});
    void poll();
    try{
      const result=await request;
      if(tab && !tab.closed && !opened)tab.location.replace(prefix);
      return result.message;
    }catch(e){if(tab && !tab.closed && !opened)tab.close();throw e;}
    finally{pending=false;}
  }
  async function runServer() {
    const current = [...inventory.worlds, ...inventory.java_worlds].find(w=>w.current);
    if(!current)throw new Error('Select a Current World first');
    report('Preparing '+current.command_name+' and its selected pack; opening Bedrock console…');
    try {
      const result = await api('/api/bedrock/run',{});
      if (!result.terminal_session)throw new Error('Server did not create a Bedrock console tab');
      send('server-started');
      return 'Bedrock console opened for '+current.command_name+'.';
    } catch(e) {
      if (/EULA|Install the official Bedrock server|Bedrock is not installed/i.test(e.message)){
        send('eula');throw new Error('Accept the official Minecraft EULA in the Terminal window, then press Start again');
      }
      throw e;
    }
  }
  async function download(world) {
    if (world.edition==='java' && world.conversion?.needs_update) {
      if(!world.conversion?.has_conversion || confirm('Update this Java world for Bedrock before downloading?'))await convert(world);
      else if(!confirm('Download the previous, out-of-date conversion instead?'))return;
    }
    // Genuine browser download: no alternate archive store in the report.
    const link=document.createElement('a');link.href='/api/bedrock/world/download?id='+encodeURIComponent(world.id);
    link.download=world.command_name+'.mcworld';document.body.append(link);link.click();link.remove();
    report('Download requested: '+world.command_name+'.mcworld');
  }
  async function act(action) {
    const [type,world] = action;
    await operation(type === 'update' ? 'Updating '+world.command_name+'…' : 'Working…', async () => {
      if(managed){
        if(type==='select') {await management('select',{id:world.id});return 'Current World: '+world.command_name;}
        if(type==='update') {if(!confirm('Update this Java world for Bedrock? Both servers must be stopped.'))return 'Cancelled';const replace_gameplay=confirm('Also replace the playable Bedrock save with the new Java conversion? This permanently replaces the old Bedrock gameplay after a successful update; it is not merged or archived. Cancel keeps the existing Bedrock gameplay.');return await managedConvert(world,replace_gameplay);}
      }
      if(type==='select'){
        await api('/api/bedrock/world/select',{name:world.id});
        return 'Current World: '+world.command_name;
      }
      if(type==='update'){
        await convert(world);
        return world.command_name+' updated for Bedrock.';
      }
      if(type==='map'){
        await api('/api/craftmaster/map/open',{name:world.id});
        return 'Opened latest map for '+world.command_name+'.';
      }
      if(type==='download'){
        await download(world);
        return 'Download requested: '+world.command_name+'.mcworld';
      }
    });
  }
  function worldCard(world) {
    const card=document.createElement('article');card.className='cf-card cf-card--world';if(world.current)card.classList.add('current-world');
    const thumb = world.thumbnail ? document.createElement('img') : document.createElement('div');
    if(world.thumbnail){thumb.src='/api/bedrock/world/icon?id='+encodeURIComponent(world.id);thumb.alt='Minecraft world thumbnail';thumb.className='thumb cf-card__media';}
    else{thumb.className='fallback cf-card__media';thumb.textContent='🌍';thumb.setAttribute('aria-label','No Minecraft world thumbnail');}
    card.append(thumb);
    const info=document.createElement('div');info.className='cf-card__details';
    const title=document.createElement('h3');title.textContent=world.command_name;info.append(title);
    const state=document.createElement('div');state.className='state';
    if(hosted){
      state.textContent=world.atlas_ready?'Atlas available':'No completed Atlas';
    }else if(world.edition==='java'){
      state.textContent=world.conversion?.ready?'Bedrock up to date':
        !world.conversion?.has_conversion?'Not converted to Bedrock':
        world.conversion?.needs_update?'Bedrock update available':
        'Bedrock conversion present · freshness unverified';
      if(world.conversion?.needs_update)state.classList.add('stale');
    }else state.textContent='Bedrock save ready';
    info.append(state);
    if(!hosted && world.edition==='java'){
      const meta=document.createElement('div');meta.className='meta';
      meta.textContent='Played: '+shortDate(world.conversion?.last_played)+' · Updated: '+shortDate(world.conversion?.last_updated);
      meta.title='Last Played: '+date(world.conversion?.last_played)+' · Last Updated: '+date(world.conversion?.last_updated);
      info.append(meta);
    }
    if(world.storage_error){const error=document.createElement('div');error.className='error';error.textContent=world.storage_error;info.append(error);}
    info.title=[world.command_name,state.textContent,world.edition==='java'?info.querySelector('.meta')?.title:''].filter(Boolean).join(' · ');
    card.append(info);
    const actions=document.createElement('div');actions.className='actions cf-card__actions';
    if(hosted){
      const map=document.createElement('button');map.type='button';map.textContent='Map';
      map.disabled=!world.atlas_ready;
      if(world.atlas_ready)map.addEventListener('click',()=>{location.assign(world.atlas_url);});
      if(managed && inventory.authorized){
        actions.append(button(world.current?'✓ Current World':'Set Current',['select',world],world.current||busy||inventory.running));
        if(world.edition==='java')actions.append(button('Update for Bedrock',['update',world],busy||inventory.running));
      }
      actions.append(map);card.append(actions);return card;
    }
    actions.append(button(world.current?'✓ Current World':'Set Current',['select',world],world.current));
    if(world.edition==='java'){
      actions.append(button('Update for Bedrock',['update',world],!world.conversion?.needs_update || busy));
      actions.append(button('Map',['map',world],!world.conversion?.has_conversion && !world.conversion?.ready));
    }
    if(world.downloadable)actions.append(button('Download',['download',world]));
    card.append(actions);
    return card;
  }
  function render(){
    if (!inventory)return;
    $('current-world').textContent=inventory.current_world||'None';$('current-pack').textContent=inventory.current_pack||'None';
    if(managed){
      const allowed=inventory.authorized;
      $('manage-status').textContent='Java: '+inventory.java_status+' · Bedrock: '+inventory.bedrock_status+(allowed?'':' · Read-only');
      $('server').textContent=inventory.running?'Stop Server':'Start Server';
      $('server').disabled=!allowed||busy||(!inventory.running&&!inventory.current_world);
      $('packs').disabled=!allowed||busy||!inventory.current_world;
      // Do not revert a user selection during the operation's initial redraw.
      if(!busy)$('java-testgrounds').checked=!!inventory.testgrounds_enabled;
      $('java-testgrounds').disabled=!allowed||busy||inventory.running||!inventory.testgrounds_available;
      $('test-comms').disabled=!allowed||busy||inventory.bedrock_status!=='running';
      $('op-player').disabled=!allowed||busy||inventory.bedrock_status!=='running';
      $('op-java-player').disabled=!allowed||busy||inventory.java_status!=='running';
      const status=inventory.comms_ready?'Essentials communications: loaded':'Essentials communications: '+(inventory.bedrock_status==='running'?'not verified':'offline');
      const last=inventory.comms_last;
      $('comms-status').textContent=status+(inventory.native_commands_ready?' · Native commands registered':'')+(last?' · '+last.sender+': '+last.message:'');
      $('testgrounds-status').textContent=inventory.testgrounds_ready?'Java Test Grounds ready':inventory.testgrounds_enabled?'Java Test Grounds enabled · resets on every Java start':inventory.testgrounds_available?'Java Test Grounds not enabled':'Only disposable Test Grounds saves can reset';
      $('refresh').disabled=!allowed||busy;
      for(const edition of ['java','bedrock']){const status=inventory[edition+'_status'], node=$(edition+'-server');const active=['running','starting','external'].includes(status);node.textContent=(active?'Stop ':'Start ')+(edition==='java'?'Java':'Bedrock');node.disabled=!allowed||busy||(!active&&!inventory.current_world)||(edition==='java'&&!active&&!inventory.java_worlds.some(w=>w.current))||status==='external';}
    }else if(!hosted){
      const server=$('server');server.textContent=inventory.running?'Stop Server':'Start Server';
      server.className=inventory.running?'stop':'primary';server.disabled=busy || (!inventory.current_world && !inventory.running);
      $('packs').disabled=busy;$('refresh').disabled=busy;
    }
    for(const [id,worlds] of [['java',inventory.java_worlds],['bedrock',inventory.worlds]]){
      const root=$(id);root.replaceChildren(...worlds.map(worldCard));
      if(!worlds.length){const p=document.createElement('p');p.textContent=(id==='java'?inventory.java_error:inventory.bedrock_error)||'No worlds found';root.append(p);}
    }
  }
  async function refresh(){
    const sequence=++refreshSequence;
    const next=await api('/api/bedrock/report');
    if(sequence!==refreshSequence)return;
    inventory=next;
    render();
  }
  if(managed){
    const toolbar=document.querySelector('.toolbar');
    for(const [id,label] of [['java-server','Start Java'],['bedrock-server','Start Bedrock']]){const b=document.createElement('button');b.id=id;b.type='button';b.textContent=label;b.disabled=true;toolbar.append(b);}
    const status=document.createElement('span');status.id='manage-status';toolbar.append(status);
    for(const [id,label] of [['test-comms','Test Communications'],['op-player','Op Bedrock Player'],['op-java-player','Op Java Player']]){const b=document.createElement('button');b.id=id;b.type='button';b.textContent=label;b.disabled=true;toolbar.append(b);}
    const details=document.createElement('div');details.style.cssText='display:flex;flex-wrap:wrap;gap:8px 20px;font-size:.85rem;margin-top:8px';
    for(const id of ['comms-status','testgrounds-status']){const n=document.createElement('span');n.id=id;details.append(n);}
    document.querySelector('header').append(details);
    const testLabel=document.createElement('label');const testgrounds=document.createElement('input');testgrounds.id='java-testgrounds';testgrounds.type='checkbox';testgrounds.disabled=true;testLabel.append(testgrounds,document.createTextNode(' Java Test Grounds'));toolbar.append(testLabel);
    testgrounds.onchange=()=>{
      // Capture the click before operation() renders or refreshes inventory.
      const enabled=testgrounds.checked;
      void operation('Changing Java Test Grounds…',async()=>{
        const result=await management('testgrounds',{enabled});
        if(result.testgrounds_enabled!==enabled)throw new Error('Java Test Grounds selection was not saved');
        return 'Java Test Grounds selection saved.';
      });
    };
    $('test-comms').onclick=()=>void operation('Testing Essentials communications…',async()=>{const result=await management('comms');return result.message;});
    $('op-player').onclick=()=>{const player=window.prompt('Bedrock gamertag (join the server first):');if(player?.trim())void operation('Granting Bedrock operator permission…',async()=>{const result=await management('op',{player:player.trim()});return result.message;});};
    $('op-java-player').onclick=()=>{const player=window.prompt('Java player name (join the server first):');if(player?.trim())void operation('Granting Java operator permission…',async()=>{const result=await management('java-op',{player:player.trim()});return result.message;});};
    for(const id of ['server','packs','refresh'])$(id).disabled=true;
    const change=(edition,stop)=>operation('Changing '+edition+' server state…',async()=>{await management(stop?'stop':'start',{edition});return 'Server request completed.';});
    $('server').onclick=()=>void change('both',inventory.running);
    for(const edition of ['java','bedrock'])$(edition+'-server').onclick=()=>void change(edition,['running','starting','external'].includes(inventory[edition+'_status']));
    $('refresh').onclick=()=>void operation('Refreshing worlds…',async()=>{await management('refresh');return 'World inventory refreshed.';});
    $('packs').onclick=()=>void operation('Loading packs…',async()=>{
      const dialog=document.createElement('dialog');dialog.style.cssText='width:min(96vw,1050px);color:inherit;background:#172639;border:1px solid #6687a9';
      const title=document.createElement('h2');title.textContent='Bedrock Packs — '+inventory.current_world;
      const builtins=document.createElement('fieldset');const legend=document.createElement('legend');legend.textContent='Built-in packs';
      const essentials=document.createElement('p');essentials.textContent='CinterForge Essentials — included with Bedrock';
      builtins.append(legend,essentials);
      const frame=document.createElement('iframe');frame.setAttribute('sandbox','allow-scripts');frame.src='/packs/index.html';frame.title='Existing content pack gallery';frame.style.cssText='width:100%;height:55vh;border:0';
      const select=document.createElement('select');select.setAttribute('aria-label','Content pack');
      const set=document.createElement('button');set.textContent='Set as Current Pack';const remove=document.createElement('button');remove.textContent='Remove as Current Pack';const close=document.createElement('button');close.textContent='Close';const more=document.createElement('button');more.textContent='Browse published packs';const note=document.createElement('p');
      const updateButtons=()=>{set.disabled=inventory.running||!select.options.length;remove.disabled=inventory.running||!inventory.current_pack;};
      const load=async(remote=false)=>{const result=await management('packs',{remote});select.replaceChildren(...result.packs.map(p=>{const o=document.createElement('option');o.value=p.name;o.textContent=p.name+' ('+p.source+')';o.selected=p.name===inventory.current_pack;return o;}));updateButtons();};
      if(inventory.running)note.textContent='Browse packs while running. Stop both servers to change the selected pack.';
      updateButtons();
      const choose=async(name)=>{set.disabled=remove.disabled=close.disabled=more.disabled=true;try{await management('pack',{name});dialog.close();await refresh();report(name?'Pack selected: '+name:'Pack removed');}catch(e){note.textContent=e.message;}finally{updateButtons();close.disabled=more.disabled=false;}};
      set.onclick=()=>void choose(select.value);remove.onclick=()=>void choose(null);close.onclick=()=>dialog.close();more.onclick=()=>void load(true).catch(e=>{note.textContent=e.message;});dialog.append(title,builtins,frame,select,set,remove,more,close,note);dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();void load().catch(e=>{note.textContent=e.message;updateButtons();});return 'Browse content packs.';
    });
    void refresh().catch(e=>report(e.message,true));setInterval(()=>{if(!busy&&!document.querySelector('dialog[open]'))void refresh().catch(e=>report(e.message,true));},3000);return;
  }
  if(hosted){
    document.querySelector('.toolbar').remove();
    void refresh().catch(e=>report(e.message,true));
    return;
  }
  $('refresh').addEventListener('click',()=>void operation('Refreshing worlds…',async()=>{await refresh();return 'World inventory refreshed.';}));
  $('packs').addEventListener('click',()=>void operation('Opening packs…',async()=>{
    await api('/api/assets/packs/open',{});return 'Opened Minecraft packs gallery.';
  }));
  $('server').addEventListener('click',()=>void operation('Changing server state…',async()=>{
    if(inventory.running){await api('/api/bedrock/stop',{});return 'Bedrock server stopped.';}
    return runServer();
  }));
  window.addEventListener('message',event=>{
    if(event.origin===location.origin && event.source===parent &&
       event.data?.type==='cinter-bedrock-pack-changed') {
      void refresh().catch(e=>report(e.message,true));
    }
  });
  void refresh().catch(e=>report(e.message,true));
})();
