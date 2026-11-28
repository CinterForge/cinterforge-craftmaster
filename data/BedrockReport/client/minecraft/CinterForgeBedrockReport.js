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
  const adminWorkspace=managed && !document.documentElement.hasAttribute('data-card-capture') && !!$('property-list');
  let workspace='worlds',propertyEdition='bedrock',workspaceWorld=null,workspaceChange=null;
  const editors={bedrock:null,java:null};
  const editorRequests={bedrock:0,java:0};
  const editorLoading={bedrock:false,java:false};
  const editorErrors={bedrock:'',java:''};
  const editorStatus={bedrock:null,java:null};
  let shownEditor=null;
  const consoleHistory={java:[],bedrock:[]},historyIndex={java:0,bedrock:0};
  let logPolling=false;
  const commandSending={java:false,bedrock:false};
  const currentId=()=>inventory?.selected || null;
  const selectedWorld=()=>[...(inventory?.java_worlds||[]),...(inventory?.worlds||[])].find(w=>w.id===currentId());
  const runningEdition=e=>['running','starting','external'].includes(inventory?.[e+'_status']);
  const hasDraft=e=>!!editors[e] && Object.keys(editors[e].changes).length>0;

  function switchWorkspace(name){
    workspace=name;
    for(const tab of document.querySelectorAll('[data-workspace]')){
      tab.setAttribute('aria-selected',String(tab.dataset.workspace===name));
      $(tab.dataset.workspace+'-workspace').hidden=tab.dataset.workspace!==name;
    }
    void pollConsole();
  }
  function switchProperties(edition){
    propertyEdition=edition;shownEditor=null;
    for(const tab of document.querySelectorAll('[data-properties]'))tab.setAttribute('aria-selected',String(tab.dataset.properties===edition));
    renderPropertyPanel();
    if(currentId()&&!editors[edition]&&!editorLoading[edition])void loadProperties(edition);
  }
  async function loadProperties(edition){
    const world=currentId();if(!world||!inventory?.authorized)return;
    if(edition==='java'&&selectedWorld()?.edition!=='java')return;
    const request=++editorRequests[edition];editorLoading[edition]=true;editorErrors[edition]='';renderPropertyPanel();
    try{
      const result=await management('properties-load',{edition});
      if(request!==editorRequests[edition]||world!==currentId())return;
      if(result.world!==world||result.edition!==edition||!Array.isArray(result.properties))throw new Error('Invalid server properties response');
      editors[edition]={...result,changes:Object.create(null)};
      editorStatus[edition]=inventory?.[edition+'_status'];
    }catch(error){if(request===editorRequests[edition])editorErrors[edition]=error.message;}
    finally{if(request===editorRequests[edition]){editorLoading[edition]=false;renderPropertyPanel();}}
  }
  function renderPropertyPanel(){
    if(!adminWorkspace)return;
    const edition=propertyEdition,state=editors[edition],list=$('property-list'),note=$('property-note');
    const allowed=!!inventory?.authorized,selected=!!currentId(),valid=selected&&(edition!=='java'||selectedWorld()?.edition==='java');
    const active=runningEdition(edition),loading=editorLoading[edition];
    const source=$(edition+'-server'),toggle=$('property-toggle');
    toggle.textContent=active?'Stop':'Start';toggle.title=(active?'Stop ':'Start ')+edition;
    toggle.className=active?'stop':'primary';toggle.disabled=!allowed||!source||source.disabled;
    $('property-load').disabled=!allowed||!valid||busy||loading;
    $('property-update').disabled=!allowed||!valid||busy||active||loading||!hasDraft(edition);
    if(shownEditor!==state || list.dataset.edition!==edition){
      shownEditor=state;list.dataset.edition=edition;list.replaceChildren();list.scrollTop=0;
      if(state){
        for(const [index,prop] of state.properties.entries()){
          const row=document.createElement('div');row.className='property-row';
          const label=document.createElement('label');label.textContent=prop.name;label.htmlFor='property-field-'+index;
          const field=document.createElement('input');field.id=label.htmlFor;field.type=prop.secret?'password':'text';field.autocomplete='off';field.spellcheck=false;field.maxLength=4096;
          const edited=Object.prototype.hasOwnProperty.call(state.changes,prop.name);
          field.value=edited?state.changes[prop.name]:prop.value;
          field.dataset.editable=String(prop.editable);field.setAttribute('aria-label',prop.name);
          if(prop.secret)field.placeholder=prop.secret_set?'Saved value hidden; type to replace':'Not set';
          if(prop.allowed)field.title=prop.allowed;
          row.classList.toggle('dirty',edited);row.dataset.name=prop.name;
          const help=[prop.description,prop.allowed].filter(Boolean).join(' ');
          if(help){label.title=help;field.title=help;}
          let clearSecret=null;
          field.addEventListener('input',()=>{
            if(clearSecret)clearSecret.checked=false;
            if(prop.secret ? !!field.value : field.value!==prop.value)state.changes[prop.name]=field.value;
            else delete state.changes[prop.name];
            row.classList.toggle('dirty',Object.prototype.hasOwnProperty.call(state.changes,prop.name));
            renderPropertyPanel();
          });
          row.append(label,field);
          if(prop.secret&&prop.secret_set&&prop.editable){
            const clearLabel=document.createElement('label');clearLabel.className='secret-clear';clearSecret=document.createElement('input');clearSecret.type='checkbox';clearSecret.dataset.editable='true';clearSecret.checked=edited&&state.changes[prop.name]==='';
            clearSecret.onchange=()=>{field.value='';if(clearSecret.checked)state.changes[prop.name]='';else delete state.changes[prop.name];row.classList.toggle('dirty',clearSecret.checked);renderPropertyPanel();};
            clearLabel.append(clearSecret,document.createTextNode('Clear saved value'));row.append(clearLabel);
          }
          if(!prop.editable&&prop.description){const desc=document.createElement('small');desc.textContent=prop.description;row.append(desc);}
          list.append(row);
        }
      }
    }
    const filter=$('property-filter').value.trim().toLowerCase();
    for(const row of list.querySelectorAll('.property-row'))row.hidden=!!filter&&!row.dataset.name.toLowerCase().includes(filter);
    for(const input of list.querySelectorAll('input'))input.disabled=!allowed||!valid||busy||loading||input.dataset.editable!=='true';
    const count=state?Object.keys(state.changes).length:0;
    note.textContent=editorErrors[edition]||(!selected?'Select a world first.':!valid?'Select a Java world to view Java settings.':!allowed?'Read-only.':loading?'Loading saved properties…':count?`${count} unsaved ${count===1?'change':'changes'}. ${active?'Stop '+edition+' before Update.':'Update saves; Load discards edits.'}`:!state?'Click Load to inspect saved properties.':!state.native_catalog?'Initial settings shown; the complete native catalog appears after the first successful start.':active?'Saved properties · stop '+edition+' before Update.':'Saved properties · edit and click Update.');
    note.classList.toggle('error',!!editorErrors[edition]);
  }
  function refreshWorkspace(){
    if(!adminWorkspace||!inventory)return;
    const world=selectedWorld(),thumb=$('current-world-thumb');
    const thumbnailWorld=world||inventory.java_worlds?.[0]||inventory.worlds?.[0];
    if(thumbnailWorld?.thumbnail){
      thumb.hidden=false;thumb.alt=thumbnailWorld.name+' map thumbnail';
      thumb.src='/api/bedrock/world/icon?id='+encodeURIComponent(thumbnailWorld.id);
    }else{thumb.hidden=true;thumb.removeAttribute('src');}
    for(const e of ['java','bedrock']){
      const enabled=inventory.authorized&&!busy&&!commandSending[e]&&inventory[e+'_status']==='running';
      $(e+'-command').disabled=!enabled;$(e+'-send').disabled=!enabled;
    }
    if(workspaceWorld!==currentId()){
      workspaceWorld=currentId();shownEditor=null;
      for(const e of ['java','bedrock']){editors[e]=null;editorRequests[e]++;editorLoading[e]=false;editorErrors[e]='';editorStatus[e]=null;}
    }
    renderPropertyPanel();
    const e=propertyEdition;
    if(!busy&&inventory.authorized&&currentId()&&(e!=='java'||world?.edition==='java')&&!editorLoading[e]&&!editorErrors[e]&&!hasDraft(e)&&(!editors[e]||editorStatus[e]!==inventory[e+'_status']))void loadProperties(e);
  }
  async function pollConsole(){
    const edition=workspace;
    if(!adminWorkspace||edition==='worlds'||logPolling)return;
    logPolling=true;
    const pre=$(edition+'-console-log'),status=$(edition+'-console-status');
    try{
      const log=await api('/api/craftmaster/logs?source='+edition);
      const text=log.available?(log.truncated?'[Showing latest log output]\n':'')+log.text:'No log output yet.';
      if(pre.textContent!==text){const scroll=pre.scrollTop;pre.textContent=text;pre.scrollTop=$(edition+'-follow').checked?pre.scrollHeight:scroll;}
      status.textContent=edition[0].toUpperCase()+edition.slice(1)+' · '+(inventory?.[edition+'_status']||'unknown')+' · '+(log.available?'Live log':'Waiting for log');
    }catch(error){status.textContent=error.message;}
    finally{logPolling=false;}
  }
  function setupWorkspace(change){
    if(!adminWorkspace)return;
    workspaceChange=change;
    for(const tab of document.querySelectorAll('[data-workspace]'))tab.onclick=()=>switchWorkspace(tab.dataset.workspace);
    for(const tab of document.querySelectorAll('[data-properties]'))tab.onclick=()=>switchProperties(tab.dataset.properties);
    $('property-toggle').onclick=()=>void workspaceChange(propertyEdition,runningEdition(propertyEdition));
    $('property-load').onclick=()=>void loadProperties(propertyEdition);
    $('property-filter').oninput=()=>renderPropertyPanel();
    $('property-update').onclick=()=>{
      const edition=propertyEdition,state=editors[edition];if(!state||!hasDraft(edition))return;
      void operation('Updating '+edition+' properties…',async()=>{
        const result=await management('properties-update',{edition,world:state.world,revision:state.revision,changes:state.changes});
        editors[edition]={...result,changes:Object.create(null)};editorStatus[edition]=inventory?.[edition+'_status'];editorErrors[edition]='';
        return edition[0].toUpperCase()+edition.slice(1)+' properties saved.';
      });
    };
    for(const e of ['java','bedrock']){
      const input=$(e+'-command');
      $(e+'-follow').onchange=()=>{if($(e+'-follow').checked){const log=$(e+'-console-log');log.scrollTop=log.scrollHeight;}};
      $(e+'-command-form').onsubmit=async event=>{
        event.preventDefault();const command=input.value.trim();if(!command||input.disabled)return;
        commandSending[e]=true;input.disabled=$(e+'-send').disabled=true;
        try{
          const result=await management('command',{edition:e,world:currentId(),command});
          consoleHistory[e].push(command);if(consoleHistory[e].length>100)consoleHistory[e].shift();historyIndex[e]=consoleHistory[e].length;
          input.value='';report(result.message);void pollConsole();
        }catch(error){report(error.message,true);}
        finally{commandSending[e]=false;refreshWorkspace();input.focus();}
      };
      input.onkeydown=event=>{
        if(!['ArrowUp','ArrowDown'].includes(event.key)||!consoleHistory[e].length)return;
        event.preventDefault();historyIndex[e]=Math.min(consoleHistory[e].length,Math.max(0,historyIndex[e]+(event.key==='ArrowUp'?-1:1)));
        input.value=consoleHistory[e][historyIndex[e]]||'';
      };
    }
    setInterval(()=>void pollConsole(),2000);
  }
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
    if (busy) { report('An operation is already running; see the status bar.');return; }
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
        if(type==='select') {if(adminWorkspace&&(hasDraft('java')||hasDraft('bedrock'))&&!confirm('Switch worlds and discard unsaved server property edits?'))return 'Cancelled';await management('select',{id:world.id});return 'Current World: '+world.command_name;}
        if(type==='update') {if(!confirm('Update this Java world for Bedrock? Running servers will save, stop, and restart after the update.'))return 'Cancelled';const replace_gameplay=confirm(inventory.direct_bedrock?'Deploy this Java conversion to the single playable Bedrock save? The previous save is moved to Backups, not merged or copied. Cancel keeps the existing playable save.':'Also replace the playable Bedrock save with the new Java conversion? This permanently replaces the old Bedrock gameplay after a successful update; it is not merged or archived. Cancel keeps the existing Bedrock gameplay.');return await managedConvert(world,replace_gameplay);}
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
    if(world.thumbnail){thumb.src='/api/bedrock/world/icon?id='+encodeURIComponent(world.id);thumb.alt=world.atlas_ready?'Latest Atlas map thumbnail':'Minecraft world thumbnail';thumb.className='thumb cf-card__media';}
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
    state.textContent=(world.edition==='java'?'Java':'Bedrock')+' · '+state.textContent;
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
      const map=document.createElement('button');map.type='button';map.className='map-action';map.textContent='Map';
      map.disabled=!world.atlas_ready;
      if(world.atlas_ready)map.addEventListener('click',()=>{location.assign(world.atlas_url);});
      if(managed && inventory.authorized){
        actions.append(button(world.current?'✓ Current World':'Set Current',['select',world],world.current||busy||inventory.running));
        if(world.edition==='java')actions.append(button('Update for Bedrock',['update',world],busy));
      }
      actions.append(map);
      if (managed && world.current) for (const edition of ['java','bedrock']) {
        const address=inventory.server_addresses?.[edition]; if(address)actions.append(serverCopyButton(edition,address));
      }
      card.append(actions);return card;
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
  function copyServerAddress(address, label) {
        const field = document.createElement('textarea');
        field.value = address; field.style.cssText = 'position:fixed;left:-9999px;top:0';
        document.body.append(field); field.select();
        let copied = false;
        try { copied = document.execCommand('copy'); } catch (_) {} finally { field.remove(); }
        if (!copied) window.prompt('Copy '+label+' server address', address);
        return copied;
    }
  function serverCopyButton(edition,address) {
    address=location.hostname+(edition==='java'?':25565':':19132');
    const node=document.createElement('button');node.type='button';
    const label=edition==='java'?'Java':'Bedrock';
    node.title='Copy '+label+' server address: '+address;node.setAttribute('aria-label',node.title);
    node.style.cssText='display:inline-flex;align-items:center;gap:2px;padding:4px 6px';
    node.innerHTML='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>' + (edition==='java'?'J':'B');
    node.addEventListener('click',()=>{if(copyServerAddress(address,label))report('Copied '+label+': '+address);});
    return node;
  }
  function render(){
    if (!inventory)return;
    $('current-world').textContent=inventory.current_world||'None';$('current-pack').textContent=inventory.current_pack||'None';
    if(managed){
      const allowed=inventory.authorized;
      $('manage-status').textContent='Java: '+inventory.java_status+' · Bedrock: '+inventory.bedrock_status+(allowed?'':' · Read-only');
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
      const server=$('server');server.textContent=inventory.running?'Stop Bedrock':'Start Bedrock';
      server.className=inventory.running?'stop':'primary';server.disabled=busy || (!inventory.current_world && !inventory.running);
      $('packs').disabled=busy;$('refresh').disabled=busy;
      $('manage-status').textContent='Bedrock: '+(inventory.running?'running':'stopped');
    }
    const worlds=[...inventory.java_worlds,...inventory.worlds];
    const root=$('worlds');root.replaceChildren(...worlds.map(worldCard));
    if(!worlds.length){const p=document.createElement('p');p.textContent='No worlds found';root.append(p);}
    const errors=[inventory.java_error,inventory.bedrock_error].filter(Boolean);
    $('inventory-status').textContent=errors.join(' · ');
    $('inventory-status').classList.toggle('error',errors.length>0);
    refreshWorkspace();
  }
  async function refresh(){
    const sequence=++refreshSequence;
    const next=await api('/api/bedrock/report');
    if(sequence!==refreshSequence)return;
    inventory=next;
    render();
  }
  if(managed){
    const serverControls=$('server-controls'), operatorControls=$('operator-controls');
    // The legacy Terminal-only report has one Bedrock control. Managed
    // CraftMaster uses the two independent controls exclusively.
    $('server')?.remove();
    operatorControls.hidden=false;
    for(const [id,label] of [['java-server','Start Java'],['bedrock-server','Start Bedrock']]){const b=document.createElement('button');b.id=id;b.type='button';b.textContent=label;b.disabled=true;serverControls.append(b);}
    for(const [id,label] of [['test-comms','Test Communications'],['op-player','Op Bedrock Player'],['op-java-player','Op Java Player']]){const b=document.createElement('button');b.id=id;b.type='button';b.textContent=label;b.disabled=true;operatorControls.append(b);}
    const testLabel=document.createElement('label');const testgrounds=document.createElement('input');testgrounds.id='java-testgrounds';testgrounds.type='checkbox';testgrounds.disabled=true;testLabel.append(testgrounds,document.createTextNode(' Java Test Grounds'));operatorControls.append(testLabel);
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
    for(const id of ['packs','refresh'])$(id).disabled=true;
    const change=(edition,stop)=>{
      if(!stop&&adminWorkspace&&hasDraft(edition)&&!confirm('Start using saved '+edition+' properties? Unsaved edits will not be applied.'))return;
      return operation('Changing '+edition+' server state…',async()=>{await management(stop?'stop':'start',{edition});return 'Server request completed.';});
    };
    setupWorkspace(change);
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
