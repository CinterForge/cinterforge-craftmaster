/* Bedrock Report: one world inventory served by CraftMaster Admin, no alternate state store. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const notice = $('notice');
  const hosted = document.documentElement.hasAttribute('data-hosted');
  const managed = document.documentElement.hasAttribute('data-management');
  const management = (action, data={}) => api('/api/craftmaster/manage/'+action,data);
  function requestBedrockConsent(terms) {
    return new Promise((resolve, reject) => {
      const dialog = document.createElement('dialog');
      dialog.style.cssText = 'max-width:min(90vw,520px);padding:24px;color:#e6eef8;background:#172639;border:1px solid #6687a9;border-radius:8px';
      dialog.setAttribute('aria-label','Minecraft Bedrock Dedicated Server license');
      const heading=document.createElement('h2');heading.textContent='Minecraft Bedrock Dedicated Server license';
      const note=document.createElement('p');note.textContent='Review the official EULA and Privacy Policy before accepting. Bedrock will start only after you explicitly accept both terms.';
      const links=document.createElement('div');links.style.cssText='display:grid;gap:12px;margin:16px 0;overflow-wrap:anywhere';
      for (const [label,url] of [['Minecraft EULA',terms.eula],['Microsoft Privacy Policy',terms.privacy]]) {
        const link=document.createElement('a');link.textContent=label+' — '+url;link.href=url;link.target='_blank';link.rel='noopener noreferrer';link.style.color='#a8d5ff';links.append(link);
      }
      const controls=document.createElement('div');controls.style.cssText='display:flex;justify-content:flex-end;gap:12px;margin-top:24px';
      const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.autofocus=true;
      const accept=document.createElement('button');accept.type='button';accept.textContent='Accept and start';
      cancel.onclick=()=>dialog.close('cancel');accept.onclick=()=>dialog.close('accept');
      dialog.addEventListener('close',()=>{const accepted=dialog.returnValue==='accept';dialog.remove();resolve(accepted);},{once:true});
      controls.append(cancel,accept);dialog.append(heading,note,links,controls);document.body.append(dialog);
      try {dialog.showModal();cancel.focus();} catch(error) {dialog.remove();reject(error);}
    });
  }

  // The Admin page is embedded in Terminal. Native browser confirm/prompt
  // dialogs can be suppressed in that context before any request is sent.
  // Keep confirmation explicit, inside the same document, as for Bedrock consent.
  function requestHostingConfirmation(title, message, action, targets=[]) {
    return new Promise((resolve, reject) => {
      const dialog=document.createElement('dialog');
      dialog.style.cssText='width:min(90vw,520px);max-height:90vh;overflow:auto;padding:24px;color:#e6eef8;background:#172639;border:1px solid #6687a9;border-radius:8px';
      dialog.setAttribute('aria-label',title);
      const heading=document.createElement('h2');heading.textContent=title;
      const note=document.createElement('p');note.textContent=message;note.style.whiteSpace='pre-line';
      dialog.append(heading,note);
      let select=null;
      if(targets.length){
        const label=document.createElement('label');label.textContent='Hosting profile';
        select=document.createElement('select');select.setAttribute('aria-label','Hosting profile');select.style.cssText='display:block;width:100%;margin-top:8px';
        select.replaceChildren(...targets.map(target=>new Option(target,target)));label.append(select);dialog.append(label);
      }
      const controls=document.createElement('div');controls.style.cssText='display:flex;justify-content:flex-end;gap:12px;margin-top:24px';
      const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.autofocus=true;
      const accept=document.createElement('button');accept.type='button';accept.textContent=action;
      cancel.onclick=()=>dialog.close('cancel');accept.onclick=()=>dialog.close('accept');
      dialog.addEventListener('close',()=>{const result=dialog.returnValue==='accept'?(select?select.value:true):null;dialog.remove();resolve(result);},{once:true});
      controls.append(cancel,accept);dialog.append(controls);document.body.append(dialog);
      try{dialog.showModal();cancel.focus();}catch(error){dialog.remove();reject(error);}
    });
  }
  function requestPublicationChoice(publication, canUpdate) {
    return new Promise((resolve,reject)=>{
      const dialog=document.createElement('dialog');
      dialog.style.cssText='width:min(90vw,540px);max-height:90vh;overflow:auto;padding:24px;color:#e6eef8;background:#172639;border:1px solid #6687a9;border-radius:8px';
      dialog.setAttribute('aria-label','Choose world revision');
      const heading=document.createElement('h2');heading.textContent='Choose world revision';
      const note=document.createElement('p');note.textContent=(publication.message||'Cloudflare revision differs from local.')+(canUpdate?' The previous local world will be backed up if you update.':'');
      const controls=document.createElement('div');controls.style.cssText='display:flex;flex-wrap:wrap;justify-content:flex-end;gap:12px;margin-top:24px';
      const choices=[['Cancel','cancel'],['Start local world','local']];
      if(canUpdate)choices.push(['Update and Start','update']);
      for(const [label,value] of choices){const button=document.createElement('button');button.type='button';button.textContent=label;button.onclick=()=>dialog.close(value);controls.append(button);}
      dialog.addEventListener('close',()=>{const choice=dialog.returnValue;dialog.remove();resolve(choice==='local'||(canUpdate&&choice==='update')?choice:null);},{once:true});
      dialog.append(heading,note,controls);document.body.append(dialog);
      try{dialog.showModal();controls.firstChild.focus();}catch(error){dialog.remove();reject(error);}
    });
  }
  function hostingStatus(message,error=false){
    const note=$('hosting-note');if(note){note.textContent=message;note.classList.toggle('error',error);}
    report(message,error);
  }
  async function confirmHosting(title,message,action,targets=[]){
    try{
      const result=await requestHostingConfirmation(title,message,action,targets);
      if(result===null)hostingStatus(action+' cancelled. No changes requested.');
      return result;
    }catch(error){hostingStatus('Cannot open '+title+' confirmation: '+String(error.message||error),true);return null;}
  }
  async function refreshHostingWorlds(target){
    const result=await management('hosting-list',{target});
    if(hostingConnected!==target)return;
    const selector=$('hosting-remote'),previous=selector.value;
    selector.replaceChildren(new Option('Select remote world',''),...result.worlds.map(w=>new Option(w,w)));
    if(result.worlds.includes(previous))selector.value=previous;
  }
  async function transferWorld(action,target,world,folder){
    await operation((action==='push'?'Pushing':'Pulling')+' complete world…',async()=>{
      const result=await management('hosting-'+action,{target,folder,world,replace:true});
      if(action==='push'&&hostingConnected===target){
        try{await refreshHostingWorlds(target);}
        catch(error){throw new Error(result.message+' Remote world list refresh failed: '+String(error.message||error));}
      }
      hostingStatus(result.message);return result.message;
    });
  }

  let inventory;
  let busy = false;
  let refreshSequence = 0;
  let lastNoticeAt = 0;
  const adminWorkspace=managed && !document.documentElement.hasAttribute('data-card-capture') && !!$('property-list');
  let workspace='worlds',propertyEdition='bedrock',workspaceWorld=null;
  // Binding is a contextual action in the existing Worlds workspace, not a
  // separate selection page. Only an explicitly opened local Terminal frame
  // can supply this context; the parent dispatches the existing Story command.
  const context = new URLSearchParams(location.hash.slice(1));
  const parentOrigin = context.get('parent') || '';
  const navigationParent=new URLSearchParams(location.search).get('navigation_parent')||'';
  function navigateWorld(url) {
    if(parent!==window&&/^http:\/\/(?:127\.0\.0\.1|localhost):[0-9]+$/.test(navigationParent)) {
      parent.postMessage({type:'cinterforge-admin-navigate',url},navigationParent);
    } else location.assign(url);
  }

  // Only the Publish workspace supplies its own full mode bar. Other
  // Admin surfaces, including direct browser visits, retain this one.
  const embeddedPublish = parent !== window && new URLSearchParams(location.search).get('publish_embed') === '1' && /^http:\/\/(?:127\.0\.0\.1|localhost):[0-9]+$/.test(navigationParent);
  let publishMode = 'admin';
  const publishBar = $('publish-modes'), publishContent = $('publish-content');
  if (embeddedPublish && publishBar) publishBar.hidden = true;
  function publishURL(mode) {
    const online=selectedOnlineWorld();
    if(online) return mode==='map' ? onlinePublicURL(online,mode) : '';
    const world = selectedWorld();
    const value = mode === 'map' ? world?.atlas_url : mode === 'site' ? world?.website_url : world?.game_url;
    if (!value) return '';
    const prefix = {map:'atlas',site:'story-site',game:'story-game'}[mode];
    try {
      const url = new URL(value, location.origin);
      return url.origin === location.origin && !url.username && !url.password && new RegExp('^/'+prefix+'/[a-f0-9]{24}/').test(url.pathname) ? url.href : '';
    } catch (_) { return ''; }
  }
  function updatePublishModes() {
    if (!adminWorkspace) return;
    const urls = Object.fromEntries(['map','site','game'].map(mode => [mode,publishURL(mode)]));
    if (embeddedPublish) {
      if (publishBar) publishBar.hidden = true;
      parent.postMessage({type:'cinterforge-admin-world',admin:selectedOnlineWorld()?onlineAdminURL(selectedOnlineWorld()):'',website:urls.site,map:urls.map,game:urls.game,story:selectedOnlineWorld()?'':selectedWorld()?.story_id || '',online_host:selectedOnlineWorld()?.server_ip||'',online_selected:!!selectedOnlineWorld()},navigationParent);
      return;
    }
    if (!publishBar || !publishContent) return;
    publishBar.hidden = false;
    for (const [mode, url] of Object.entries(urls)) {
      const control = publishBar.querySelector('[data-publish-mode="'+mode+'"]');
      control.disabled = !url;
      control.title = url ? 'Open built '+mode : 'No built '+mode+' for the current world';
    }
  }
  if (adminWorkspace && !embeddedPublish && publishBar && publishContent) {
    publishBar.addEventListener('click', event => {
      const mode = event.target.closest('[data-publish-mode]')?.dataset.publishMode;
      if (!mode || (mode !== 'admin' && !publishURL(mode))) return;
      const online=selectedOnlineWorld();
      if(mode==='admin' && online){
        const url=onlineAdminURL(online);
        if(url) location.assign(url);
        else report('Hosted Admin unavailable: no server IP.');
        return;
      }
      publishMode = mode;
      for (const control of publishBar.querySelectorAll('[data-publish-mode]')) control.setAttribute('aria-pressed',String(control.dataset.publishMode===mode));
      $('admin-layout').hidden = mode !== 'admin';
      publishContent.hidden = mode === 'admin';
      if (mode !== 'admin') {
        const url=publishURL(mode);
        if(selectedOnlineWorld()){publishContent.setAttribute('sandbox','allow-scripts allow-same-origin');publishContent.referrerPolicy='no-referrer';}
        else publishContent.removeAttribute('sandbox');
        publishContent.src=url;
      }else publishContent.removeAttribute('src');
    });
  }
  const binding = adminWorkspace && parent !== window &&
    /^http:\/\/(?:127\.0\.0\.1|localhost):[0-9]+$/.test(parentOrigin) &&
    /^STORY-[A-Za-z0-9_-]+$/.test(context.get('story') || '') &&
    /^[a-f0-9-]{36}$/.test(context.get('nonce') || '') ?
    {story:context.get('story'), nonce:context.get('nonce'), pending:false, complete:false} : null;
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
  const inspectedWorld=()=>selectedWorld();
  async function selectCard(world){
    if(busy||!inventory?.authorized)return;
    if(!world.current){
      if(inventory.running){report('Stop both servers before switching worlds.',true);return;}
      if((hasDraft('java')||hasDraft('bedrock'))&&!confirm('Discard unsaved server property edits?'))return;
      await operation('Selecting '+world.command_name+'…',async()=>{await management('select',{id:world.id});return 'Current World: '+world.command_name;});
    }
    if(selectedOnlineWorld() && (world.current||currentId()===world.id)) {setOnlineSelection('');render();updatePublishModes();}
    if(binding&&!binding.pending&&!binding.complete)binding.error=false;
  }
  function downloadSave(world){if(world?.last_save?.url){const link=document.createElement('a');link.href=world.last_save.url;link.download='';document.body.append(link);link.click();link.remove();report('Downloading the last complete save for '+world.command_name+'…');}}
  function renderWorldActions(){
    if(!adminWorkspace||!$('world-management'))return;
    const world=inspectedWorld(),allowed=!!inventory?.authorized,java=world?.edition==='java',local=hostingAllowed();
    $('selected-world-name').textContent=world?.command_name||'Select a world';
    if ($('bound-story-name')) { const description=world?.story_id ? 'Bound Story: '+world.story_id.slice(6).replaceAll('-',' ') : 'No Story bound'; $('bound-story-name').textContent=description; $('selected-world-name').title=description; }
    if (binding) {
      $('bind-story').hidden = false;
      $('bind-story-status').hidden = false;
      $('bind-story').disabled = !allowed || !inventory.owner_access || busy || !java || !!inventory.running || binding.pending || binding.complete;
      $('bind-story').textContent = 'Bind '+binding.story.slice(6).replaceAll('-',' ');
      if (!binding.pending && !binding.complete && !binding.error) {
        $('bind-story-status').textContent = !allowed || !inventory.owner_access ? 'Binding requires local owner access.' : !java ? 'Select a Java world to attach this Story.' : inventory.running ? 'Stop both Minecraft servers before binding '+world.command_name+'.' : busy ? 'Another world operation is in progress.' : 'Attach this Story to '+world.command_name+'.';
      }
    }
    $('world-update').disabled=!allowed||busy||!java;
    const update=inventory.bedrock_update;
    if($('auto-bedrock-update')){
      $('auto-map-update').checked=!!update?.map_enabled;
      $('auto-map-update').disabled=!allowed||busy||!update?.supported;
      $('auto-bedrock-update').checked=!!update?.enabled;
      $('auto-bedrock-update').disabled=!allowed||busy||!update?.supported;
      $('bedrock-update-status').textContent=!update?.supported?'Automatic load-aware conversion unavailable on this host.':
        ((update.enabled||update.map_enabled)?'Auto: '+(update.message||'Waiting for saved Java changes'):'Automatic updates disabled')+
        ((update.enabled||update.map_enabled)?' · Start below '+update.start_cpu_percent+'%, yield at '+update.pause_cpu_percent+'% CPU.':'');
    }
    $('save-world').disabled=!allowed||busy||!java;
    $('world-download').disabled=!allowed||!world?.last_save;
    for(const id of ['world-pull','world-push']){$(id).hidden=!local;$(id).disabled=!local||busy||!java||!!inventory.running||!inventory.sync_targets?.length;}
    const save=world?.last_save;$('world-save-status').textContent=save?'Last save: '+date(save.saved_at)+' · '+(save.bytes/1048576).toLocaleString(undefined,{maximumFractionDigits:1})+' MB':'No saved ZIP';
  }
  function setupWorldActions(){
    if(!adminWorkspace||!$('world-management'))return;
    if (binding) {
      $('bind-story').onclick = () => {
        const world = inspectedWorld();
        if (!world || world.edition !== 'java' || binding.pending || binding.complete) return;
        binding.error = false;
        binding.pending = true;
        $('bind-story-status').textContent = 'Attaching Story resources…';
        renderWorldActions();
        parent.postMessage({type:'cinterforge-bind-world', story:binding.story, nonce:binding.nonce, world:world.id}, parentOrigin);
      };
      window.addEventListener('message', event => {
        if (event.source !== parent || event.origin !== parentOrigin || event.data?.type !== 'cinterforge-bind-result' || event.data.nonce !== binding.nonce) return;
        binding.pending = false;
        binding.complete = !event.data.error;
        binding.error = !!event.data.error;
        $('bind-story-status').textContent = event.data.error || event.data.message;
        renderWorldActions();
        void refresh().catch(error => report(error.message,true));
      });
    }
    setupDiscordEditor();
    setupOnlineWorlds();
    $('world-update').onclick=()=>{const world=inspectedWorld();if(world)void act(['update',world]);};
    if($('auto-map-update'))$('auto-map-update').onchange=()=>{
      const enabled=$('auto-map-update').checked;
      void operation('Changing automatic Atlas updates…',async()=>{
        await management('auto-map-update',{enabled});
        return enabled?'Automatic Atlas updates enabled.':'Automatic Atlas updates disabled.';
      });
    };
    if($('auto-bedrock-update'))$('auto-bedrock-update').onchange=()=>{
      const enabled=$('auto-bedrock-update').checked;
      void operation(enabled?'Enabling automatic Bedrock updates…':'Disabling automatic Bedrock updates…',async()=>{
        await management('auto-bedrock-update',{enabled});
        return enabled?'Automatic Bedrock updates enabled.':'Automatic Bedrock updates disabled.';
      });
    };
    $('world-download').onclick=()=>downloadSave(inspectedWorld());
    $('save-world').onclick=()=>{const world=inspectedWorld();if(!world||!confirm('Save '+world.command_name+'? Both Minecraft servers will stop. Earlier timestamped saves will be retained.'))return;
      const publicDownload=!!inventory.hosted_deployment&&!!world.public_atlas_url&&confirm('Also share the complete saved world, including player data, through its published Atlas? Cancel keeps this save private.');
      void operation('Saving complete world…',async()=>{const result=await management('save-world',{world:world.id,public:publicDownload});return result.message;});};
    for(const direction of ['pull','push'])$('world-'+direction).onclick=async()=>{
      const world=inspectedWorld(),targets=inventory.sync_targets||[];
      if(!world||!world.folder||!targets.length){hostingStatus('Select a Java world and configured hosting profile.',true);return;}
      const title=direction==='push'?'Push '+world.folder:'Pull last save of '+world.folder;
      const description=direction==='pull'?'Retrieve the last saved ZIP from the selected hosting profile and replace the local world. Save on the remote server first to include its latest changes.':'Transfer the complete Java + Bedrock world to the selected hosting profile. Install a new world if missing, or replace the existing remote world of the same name.';
      const target=await confirmHosting(title,description+' Both local servers must be stopped. The destination must be stopped; its previous complete world will be retained in Backups.',direction==='push'?'Push world':'Pull last save',targets);
      if(target===null)return;
      if(!hostingAllowed()||inventory.running||!inventory.sync_targets?.includes(target)){hostingStatus('Hosting selection or local server state changed. Check the world and try again.',true);return;}
      await transferWorld(direction==='pull'?'pull-saved':'push',target,world.id,world.folder);
    };
  }
  let discordRequest = 0, discordWorld = null;
  function discordFields() {
    return Object.fromEntries(['server','text_channel','voice_channel','invite_url','server_id','text_channel_id','voice_channel_id'].map(name=>[name,$('discord-'+name.replaceAll('_','-'))]));
  }
  function discordLinks(record={}) {
    for (const kind of ['text','voice']) {
      const link=$('discord-open-'+kind), guild=record.server_id, channel=record[kind+'_channel_id'];
      const valid=id=>typeof id==='string'&&/^[1-9][0-9]{16,19}$/.test(id);
      link.hidden=!(valid(guild)&&valid(channel));
      if(link.hidden)link.removeAttribute('href');else link.href='https://discord.com/channels/'+guild+'/'+channel;
    }
  }
  async function loadDiscord() {
    const world=selectedWorld(), request=++discordRequest, fields=discordFields(), save=$('discord-save'), status=$('discord-status');
    discordWorld=null;discordLinks();save.disabled=true;
    for(const field of Object.values(fields)){field.value='';field.disabled=true;}
    $('discord-world').textContent=world?.command_name||'Select a world';
    $('publisher-discord-world').textContent=$('discord-world').textContent;
    $('discord-channel-summary').textContent='';
    if(!world){status.textContent='Select a world in Worlds.';return;}
    status.textContent='Loading…';
    try {
      const record=await api('/api/craftmaster/world/discord?id='+encodeURIComponent(world.id));
      if(request!==discordRequest||currentId()!==world.id)return;
      discordWorld=world.id;discordLinks(record);
      for(const [name,field] of Object.entries(fields)){field.value=record[name]||'';field.disabled=!hostingAllowed();}
      save.disabled=!hostingAllowed();
      $('discord-channel-summary').textContent=[record.server,record.text_channel&&'# '+record.text_channel,record.voice_channel&&'Voice: '+record.voice_channel].filter(Boolean).join(' · ');
      status.textContent='Channel access is enforced by Discord.';
    }catch(error){if(request===discordRequest){status.textContent=error.message;$('discord-channel-summary').textContent=error.message;}}
  }
  function setupDiscordEditor() {
    if(embeddedPublish){
      const state=$('discord-account'), connect=$('discord-connect-account');
      state.hidden=false;state.textContent='Checking Discord account…';
      connect.onclick=()=>parent.postMessage({type:'cinterforge-admin-discord-connect'},navigationParent);
      window.addEventListener('message',event=>{
        if(event.source!==parent||event.origin!==navigationParent||event.data?.type!=='cinterforge-admin-discord-state')return;
        const {linked,status}=event.data;
        if(typeof linked!=='boolean'||!['authenticated','anonymous','loading','offline','expired','error','unavailable'].includes(status))return;
        state.textContent=linked?'Discord account connected':status==='loading'?'Checking Discord account…':'Discord account not connected';
        connect.hidden=linked||status==='loading';
      });
      parent.postMessage({type:'cinterforge-admin-discord'},navigationParent);
    }
    $('discord-cancel').onclick=()=>void loadDiscord();
    $('discord-form').onsubmit=async event=>{
      event.preventDefault();
      const world=discordWorld,request=discordRequest,save=$('discord-save'),status=$('discord-status');
      if(!world||world!==currentId()||!hostingAllowed())return;
      const settings=Object.fromEntries(Object.entries(discordFields()).map(([name,field])=>[name,field.value]));
      save.disabled=true;status.textContent='Saving…';
      try{
        await management('discord-update',{world,settings});
        if(request===discordRequest){report('World Discord settings saved.');await loadDiscord();}
      }catch(error){if(request===discordRequest){status.textContent=error.message;save.disabled=false;}}
    };
  }
  const selectedWorld=()=>[...(inventory?.java_worlds||[]),...(inventory?.worlds||[])].find(w=>w.id===currentId());
  const runningEdition=e=>['running','starting','external'].includes(inventory?.[e+'_status']);
  const hasDraft=e=>!!editors[e] && Object.keys(editors[e].changes).length>0;

  function switchWorkspace(name){
    if(selectedOnlineWorld()&&name!=='worlds')return;
    workspace=name;
    for(const tab of document.querySelectorAll('[data-workspace]')){
      tab.setAttribute('aria-selected',String(tab.dataset.workspace===name));
      $(tab.dataset.workspace+'-workspace').hidden=tab.dataset.workspace!==name;
    }
    // Keep the console and its Start/Stop control on the same edition.
    if(name==='java'||name==='bedrock')switchProperties(name);
    if(name==='players')void loadPlayers(true);else if(name==='hosting'){void loadHosting();void loadDiscord();}else if(name==='discord')void loadDiscord();else void pollConsole();
    const properties=document.querySelector('.property-panel'),hideProperties=name==='discord'||name==='hosting';if(properties)properties.hidden=hideProperties;$('admin-layout').classList.toggle('no-properties',hideProperties);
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
    $('property-load').disabled=!allowed||!valid||busy||loading;
    $('property-update').disabled=!allowed||!valid||busy||active||loading||!hasDraft(edition);
    if(shownEditor!==state || list.dataset.edition!==edition){
      shownEditor=state;list.dataset.edition=edition;list.replaceChildren();list.scrollTop=0;
      if(state){
        let scope=null;
        for(const [index,prop] of state.properties.entries()){
          const group=prop.scope||'server.properties';
          if(group!==scope){scope=group;const heading=document.createElement('h4');heading.className='property-group';heading.textContent=group==='level.dat'?'World Properties':'Server Properties';list.append(heading);}
          const row=document.createElement('div');row.className='property-row';
          const label=document.createElement('label');label.textContent=prop.name;label.htmlFor='property-field-'+index;
          const choices=Array.isArray(prop.choices)&&prop.choices.length>0;
          const field=document.createElement(choices?'select':'input');field.id=label.htmlFor;
          if(choices){for(const choice of prop.choices){const option=document.createElement('option');option.value=choice;option.textContent=choice==='true'?'On':choice==='false'?'Off':choice==='inherit'?'Inherit'+(prop.effective_value==='true'?' (On)':prop.effective_value==='false'?' (Off)':''):choice;field.append(option);}}
          else{field.type=prop.secret?'password':'text';field.autocomplete='off';field.spellcheck=false;field.maxLength=4096;}
          const edited=Object.prototype.hasOwnProperty.call(state.changes,prop.name);
          field.value=edited?state.changes[prop.name]:prop.value;
          field.dataset.editable=String(prop.editable);field.setAttribute('aria-label',prop.name);
          if(prop.secret)field.placeholder=prop.secret_set?'Saved value hidden; type to replace':'Not set';
          if(prop.allowed)field.title=prop.allowed;
          row.classList.toggle('dirty',edited);row.dataset.name=prop.name;
          const help=[prop.description,prop.allowed].filter(Boolean).join(' ');
          if(help){label.title=help;field.title=help;}
          let clearSecret=null;
          field.addEventListener(choices?'change':'input',()=>{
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
          if((!prop.editable||prop.scope==='level.dat')&&prop.description){const desc=document.createElement('small');desc.textContent=(prop.scope==='level.dat'&&prop.value==='inherit'&&prop.effective_value&&prop.effective_value!=='inherit'?'Effective: '+prop.effective_value+'. ':'')+prop.description;row.append(desc);}
          list.append(row);
        }
      }
    }
    const filter=$('property-filter').value.trim().toLowerCase();
    for(const row of list.querySelectorAll('.property-row'))row.hidden=!!filter&&!row.dataset.name.toLowerCase().includes(filter);
    for(const input of list.querySelectorAll('input,select'))input.disabled=!allowed||!valid||busy||loading||input.dataset.editable!=='true';
    const count=state?Object.keys(state.changes).length:0;
    note.textContent=editorErrors[edition]||(!selected?'Select a world first.':!valid?'Select a Java world to view Java settings.':!allowed?'Read-only.':loading?'Loading saved properties…':count?`${count} unsaved ${count===1?'change':'changes'}. ${active?'Stop '+edition+' before Save.':'Save writes changes; Load reloads saved settings.'}`:!state?'Click Load to inspect saved properties.':!state.native_catalog?'Initial settings shown; the complete native catalog appears after the first successful start.':active?'Saved properties · stop '+edition+' before Save.':'Saved properties · edit and click Save.');
    note.classList.toggle('error',!!editorErrors[edition]);
  }
  function refreshWorkspace(){
    if(!adminWorkspace||!inventory)return;
    renderJoinPanel();
    const world=selectedWorld(),thumb=$('current-world-thumb');
    const thumbnailWorld=world;
    thumb.onclick=()=>{if(world?.atlas_ready)navigateWorld(world.atlas_url);};
    thumb.title=world?.atlas_ready?'Open Atlas':'';
    if(thumbnailWorld?.thumbnail){
      thumb.hidden=false;thumb.alt=thumbnailWorld.name+' map thumbnail';
      thumb.src='/api/bedrock/world/icon?id='+encodeURIComponent(thumbnailWorld.id);
    }else{thumb.hidden=true;thumb.removeAttribute('src');}
    for(const e of ['java','bedrock']){
      const enabled=inventory.authorized&&!busy&&!commandSending[e]&&inventory[e+'_status']==='running';
      $(e+'-command').disabled=!enabled;$(e+'-send').disabled=!enabled;
    }
    if(workspaceWorld!==currentId()){
      workspaceWorld=currentId();shownEditor=null;playerState=null;playerRendered='';playerRequest++;if(workspace==='players')void loadPlayers(true);if(workspace==='discord'||workspace==='hosting')void loadDiscord();
      for(const e of ['java','bedrock']){editors[e]=null;editorRequests[e]++;editorLoading[e]=false;editorErrors[e]='';editorStatus[e]=null;}
    }
    renderPropertyPanel();
    renderPlayers();
    renderHosting();
    renderWorldActions();
    const e=propertyEdition;
    if(!busy&&inventory.authorized&&currentId()&&(e!=='java'||world?.edition==='java')&&!editorLoading[e]&&!editorErrors[e]&&!hasDraft(e)&&(!editors[e]||editorStatus[e]!==inventory[e+'_status']))void loadProperties(e);
  }
  async function pollConsole(){
    const edition=workspace;
    if(!adminWorkspace||!['java','bedrock'].includes(edition)||logPolling)return;
    logPolling=true;
    const pre=$(edition+'-console-log'),status=$(edition+'-console-status');
    try{
      const log=await api('/api/craftmaster/logs?source='+edition,undefined,10000);
      const text=log.available?(log.truncated?'[Showing latest log output]\n':'')+log.text:'No log output yet.';
      if(pre.textContent!==text){const scroll=pre.scrollTop;pre.textContent=text;pre.scrollTop=$(edition+'-follow').checked?pre.scrollHeight:scroll;}
      const state=log.startup_stage?'starting':log.startup_error?'failed':(inventory?.[edition+'_status']||'unknown');
      status.textContent=edition[0].toUpperCase()+edition.slice(1)+' · '+state+' · '+(log.startup_error||log.startup_stage||(log.available?'Live log · '+new Date().toLocaleTimeString():'Waiting for log'));
    }catch(error){status.textContent='Log unavailable: '+error.message+' · retrying';}
    finally{logPolling=false;}
  }
  let playerState=null,playerLoading=false,playerRequest=0,playerRendered='',profileLoading=false,playerMutation=false;
  const playerProfiles=new Map();
  function steve(canvas){
    const ctx=canvas.getContext('2d');ctx.imageSmoothingEnabled=false;
    const pixels=['hhhhhhhh','hhhhhhhh','hssssssh','ssssssss','weesseew','ssssssss','ssbbbbss','ssbbbbss'];
    const colors={h:'#473022',s:'#b77f59',w:'#f2e6d8',e:'#43417e',b:'#694337'};
    for(let y=0;y<8;y++)for(let x=0;x<8;x++){ctx.fillStyle=colors[pixels[y][x]];ctx.fillRect(x*4,y*4,4,4);}
    canvas.title='Steve — skin unavailable';
  }
  function drawPlayer(canvas,profile){
    steve(canvas);if(!profile?.skin)return;
    const image=new Image();image.onload=()=>{
      if(!canvas.isConnected||!image.naturalWidth)return;
      const ctx=canvas.getContext('2d'),unit=image.naturalWidth/64;ctx.imageSmoothingEnabled=false;
      ctx.clearRect(0,0,32,32);ctx.drawImage(image,8*unit,8*unit,8*unit,8*unit,0,0,32,32);
      ctx.drawImage(image,40*unit,8*unit,8*unit,8*unit,0,0,32,32);canvas.title=profile.source||'Minecraft skin';
    };image.src=profile.skin;
  }
  async function loadProfile(key,refresh=false){
    if(profileLoading||busy||playerMutation||!inventory?.authorized||workspace!=='players')return;
    profileLoading=true;
    try{
      const result=await management('players-profile',{world:currentId(),key,refresh});
      playerProfiles.set(key,result);playerProfiles.set(result.key,result);playerRendered='';renderPlayers();
      if(refresh&&result.lookup_error)report(result.lookup_error,true);
      if(result.key!==key||refresh)void loadPlayers(true);
    }catch(error){playerProfiles.set(key,{skin:null});if(refresh)report(error.message,true);}
    finally{profileLoading=false;}
  }
  function playerRecordDialog(p, remove=false){
    const dialog=document.createElement('dialog');dialog.style.cssText='width:min(90vw,520px);box-sizing:border-box;padding:24px;color:#e6eef8;background:#172639;border:1px solid #6687a9;border-radius:8px';
    const form=document.createElement('form');form.method='dialog';form.style.cssText='display:grid;gap:12px';
    const heading=document.createElement('h2');heading.textContent=remove?'Remove from Players list?':'Enter verified Xbox XUID';
    const note=document.createElement('p');note.textContent=remove?'Remove '+(p.name||p.id)+' from the management inventory. Existing access permissions and saved gameplay are unchanged. The account will appear again when it reconnects or is explicitly added.':'Enter the verified XUID for '+p.name+'. You can also connect to the server to resolve the XUID automatically.';
    const xuid=document.createElement('input');xuid.type='text';xuid.inputMode='numeric';xuid.pattern='[1-9][0-9]{0,19}';xuid.required=true;xuid.placeholder='Xbox XUID';xuid.setAttribute('aria-label','Xbox XUID');
    const controls=document.createElement('div');controls.style.cssText='display:flex;justify-content:flex-end;gap:12px';
    const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.onclick=()=>dialog.close();
    const save=document.createElement('button');save.type='submit';save.textContent=remove?'Remove from list':'Save XUID';controls.append(cancel,save);
    form.append(heading,note);if(!remove)form.append(xuid);form.append(controls);
    form.onsubmit=event=>{event.preventDefault();dialog.close();void mutatePlayer(remove?'players-remove':'players-xuid',remove?{key:p.key}:{key:p.key,xuid:xuid.value.trim()});};
    dialog.append(form);dialog.addEventListener('close',()=>dialog.remove(),{once:true});document.body.append(dialog);dialog.showModal();(remove?cancel:xuid).focus();
  }
  function renderPlayers(){
    if(workspace!=='players'||!adminWorkspace)return;
    const data=playerState,allowed=!!inventory?.authorized&&!busy&&!playerMutation;
    $('player-add').disabled=!allowed;$('players-refresh').disabled=playerLoading||!allowed;
    for(const edition of ['java','bedrock']){
      const box=$(edition+'-allowlist');box.checked=!!data?.[edition+'_allowlist'];
      box.disabled=!allowed||!currentId()||!data||data.states[edition]!=='stopped'||(edition==='java'&&selectedWorld()?.edition!=='java');
    }
    if(!data||data.world!==currentId())return;
    $('players-note').textContent=(inventory.current_world||'No selected world')+' · '+data.players.length+' known accounts across hosted worlds';
    const search=$('player-search').value.trim().toLowerCase();
    const list=data.players.filter(p=>[p.name,p.id,p.edition,...(p.worlds||[])].some(s=>String(s||'').toLowerCase().includes(search)));
    const signature=JSON.stringify([data,search,allowed,[...playerProfiles.keys()]]);
    if(signature===playerRendered)return;
    playerRendered=signature;
    const root=$('players-list');root.replaceChildren();
    for(const p of list){
      const row=document.createElement('tr'),name=document.createElement('td'),wrap=document.createElement('div');wrap.className='player-name';
      const canvas=document.createElement('canvas');canvas.width=canvas.height=32;canvas.setAttribute('aria-label','Minecraft player head');wrap.append(canvas);
      const info=document.createElement('div'),label=document.createElement('strong'),meta=document.createElement('span'),visits=document.createElement('span');meta.className=visits.className='player-meta';
      const profile=playerProfiles.get(p.key);label.textContent=profile?.name||p.name||p.id||'Unknown account';meta.textContent=(p.online?'Online':'Offline')+' · '+p.edition+(p.id?'':' · '+(p.edition==='bedrock'?'XUID pending':'unresolved'))+(p.pending_permission==='OP'?' · OP pending':'');
      if(p.last_seen)meta.title='Last seen '+date(p.last_seen);visits.textContent=(p.worlds||[]).join(', ')||'No recorded visits';
      const refresh=document.createElement('button');refresh.type='button';refresh.className='player-profile';refresh.textContent=p.id?'Refresh skin':p.edition==='bedrock'?'Look up XUID (optional)':'Resolve identity';refresh.disabled=!allowed;refresh.onclick=()=>void loadProfile(p.key,true);
      const lookupError=profile?.lookup_error||p.lookup_error;
      if(p.edition==='bedrock'&&p.pending_permission==='OP')meta.title='OP will be applied when the native server reports an authenticated connection with an XUID, or when an administrator enters a verified XUID.';
      if(!p.id&&lookupError){const diagnostic=document.createElement('span');diagnostic.className='player-meta';diagnostic.textContent=(p.edition==='bedrock'?'Optional lookup: ':'')+lookupError;info.append(label,meta,visits,diagnostic,refresh);}else info.append(label,meta,visits,refresh);if(p.edition==='bedrock'&&(!p.id||p.pending_permission)){const manual=document.createElement('button');manual.type='button';manual.className='player-profile';manual.textContent='Enter XUID';manual.disabled=!allowed||!currentId();manual.onclick=()=>playerRecordDialog(p);info.append(manual);}if(!p.online){const remove=document.createElement('button');remove.type='button';remove.className='player-profile';remove.textContent='Remove from list';remove.disabled=!allowed||!currentId();remove.onclick=()=>playerRecordDialog(p,true);info.append(remove);}wrap.append(info);name.append(wrap);row.append(name);drawPlayer(canvas,profile);
      for(const edition of ['java','bedrock']){
        const cell=document.createElement('td');row.append(cell);if(edition!==p.edition){cell.textContent='—';continue;}
        const select=document.createElement('select');select.setAttribute('aria-label',(p.name||p.id||'Player')+' '+edition+' permission');
        const statuses=p.permission==='Unknown'?['Unknown','OP','Allow','Disallow']:['OP','Allow','Disallow'];
        for(const permission of statuses){const option=document.createElement('option');option.value=permission;option.textContent=permission+(permission==='OP'&&p.pending_permission==='OP'?' (pending)':'');option.disabled=permission==='Unknown';select.append(option);}
        select.value=p.permission;select.className='player-'+p.permission.toLowerCase();select.disabled=!allowed||!currentId()||(!p.id&&edition!=='bedrock')||!p.name||p.permission==='Unknown'||!['running','stopped'].includes(data.states[edition]);
        select.onchange=()=>{const value=select.value;select.value=p.permission;void mutatePlayer('players-change',{key:p.key,permission:value});};cell.append(select);
      }
      root.append(row);
    }
  }
  async function loadPlayers(force=false){
    if(!adminWorkspace||workspace!=='players'||!inventory?.authorized||busy||playerMutation||playerLoading)return;
    const world=currentId(),request=++playerRequest;playerLoading=true;
    try{const result=await management('players-list',{world});if(request!==playerRequest||world!==currentId())return;playerState=result;if(force)playerRendered='';renderPlayers();}
    catch(error){$('players-note').textContent=error.message;}
    finally{playerLoading=false;$('players-refresh').disabled=!inventory?.authorized;}
  }
  async function mutatePlayer(action,values){
    if(playerMutation||busy||!inventory?.authorized)return;
    playerMutation=true;playerRendered='';renderPlayers();
    try{const result=await management(action,{world:currentId(),...values});report(result.message||'Player access saved.',result.resolved===false&&values.edition!=='bedrock');}
    catch(error){report(error.message,true);}
    finally{playerMutation=false;playerRendered='';for(const e of ['java','bedrock']){if(!hasDraft(e)){editors[e]=null;editorStatus[e]=null;}}await loadPlayers(true);refreshWorkspace();}
  }
  function setupPlayers(){
    $('player-search').oninput=()=>renderPlayers();$('players-refresh').onclick=()=>void loadPlayers(true);
    for(const edition of ['java','bedrock'])$(edition+'-allowlist').onchange=event=>{const enabled=event.target.checked;if(enabled&&!confirm('Only listed '+edition+' players will be allowed to connect to this world. Continue?')){renderPlayers();return;}void mutatePlayer('players-access',{edition,enabled});};
    $('player-add').onclick=()=>{
      const dialog=document.createElement('dialog');dialog.style.cssText='color:inherit;background:#172639;border:1px solid #6687a9;max-width:90vw';
      const form=document.createElement('form');form.method='dialog';form.className='player-tools';const heading=document.createElement('h2');heading.textContent='Add Player';
      const edition=document.createElement('select');edition.setAttribute('aria-label','Edition');for(const e of ['java','bedrock']){const option=document.createElement('option');option.value=e;option.textContent=e==='java'?'Java':'Bedrock';edition.append(option);}
      const name=document.createElement('input');name.type='text';name.placeholder='Username or gamertag';name.required=true;name.maxLength=16;name.setAttribute('aria-label','Minecraft name');
      const add=document.createElement('button');add.textContent='Add';add.type='submit';const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.onclick=()=>dialog.close();
      form.onsubmit=event=>{event.preventDefault();const value=name.value.trim();if(!value)return;dialog.close();void mutatePlayer('players-add',{edition:edition.value,name:value});};
      form.append(heading,edition,name,add,cancel);dialog.append(form);dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();name.focus();
    };
    setInterval(()=>{if(workspace==='players'){void loadPlayers();if(!profileLoading&&!playerLoading&&!playerMutation&&!busy){const next=playerState?.players.find(p=>p.id&&!playerProfiles.has(p.key));if(next)void loadProfile(next.key);}}},5000);
    // Resolve one skin per tick rather than blocking management with an entire inventory.
    setInterval(()=>{if(workspace==='players'&&!profileLoading&&!playerLoading&&!playerMutation&&!busy){const next=playerState?.players.find(p=>p.id&&!playerProfiles.has(p.key));if(next)void loadProfile(next.key);}},1000);
  }
  let hostingProfiles=[],hostingLoaded=false,hostingLoading=false,hostingConnected='',hostingDirty=false;
  const hostingFields={'name':'hosting-name','host':'hosting-host','sshUser':'hosting-user','sshPort':'hosting-port','installRoot':'hosting-install','dataRoot':'hosting-data','publicHost':'hosting-public','sshKey':'hosting-key'};
  const hostingAllowed=()=>!!inventory?.authorized&&!!inventory?.owner_access&&inventory?.publisher_access===true&&!inventory?.hosted_deployment;
  const hostingProfile=()=>hostingProfiles.find(p=>p.name===$('hosting-profile').value);
  function renderHosting(){
    if(!adminWorkspace||!$('hosting-profile'))return;
    const allowed=hostingAllowed(), profile=hostingProfile(), remote=$('hosting-remote').value;
    if(!allowed){$('discord-save').disabled=true;for(const field of Object.values(discordFields()))field.disabled=true;}
    const tab=document.querySelector('[data-workspace="hosting"]');tab.hidden=!allowed;
    if(!allowed&&workspace==='hosting'){switchWorkspace('worlds');return;}
    $('hosting-profile').disabled=!allowed||busy||hostingLoading;
    for(const id of Object.values(hostingFields))$(id).disabled=!allowed||busy||hostingLoading||!!profile?.developer;
    $('hosting-save').disabled=!allowed||busy||hostingLoading||!!profile?.developer;
    $('hosting-delete').disabled=!allowed||busy||hostingLoading||!profile||!!profile.developer;
    $('hosting-delete').title=profile?.developer?'Imported developer profiles are read-only.':'Remove saved connection settings only';
    $('hosting-list').disabled=!allowed||busy||hostingLoading||!profile||hostingDirty;
    const connected=allowed&&!!profile&&!hostingDirty&&hostingConnected===profile.name;
    const localSelector=$('hosting-local'), localWorlds=inventory?.java_worlds||[];
    const previous=localSelector.value;
    const desired=localWorlds.some(w=>w.id===previous)?previous:(inspectedWorld()?.edition==='java'?inspectedWorld().id:'');
    const items=JSON.stringify(localWorlds.map(w=>[w.id,w.command_name||w.name]));
    if(localSelector.dataset.items!==items){localSelector.replaceChildren(new Option('Select local world',''),...localWorlds.map(w=>new Option(w.command_name||w.name,w.id)));localSelector.dataset.items=items;localSelector.value=desired;}
    const local=localWorlds.find(w=>w.id===localSelector.value);
    localSelector.disabled=!allowed||busy;
    const pw=$('hosting-admin-password'), confirmPw=$('hosting-admin-confirm');
    pw.disabled=confirmPw.disabled=!allowed||busy||!profile||hostingDirty;
    $('hosting-deploy').disabled=pw.disabled||!!inventory?.running||!pw.value||pw.value!==confirmPw.value;
    $('hosting-remote').disabled=!connected||busy;
    $('hosting-push').disabled=!connected||busy||!!inventory?.running||!local;
    $('hosting-pull').disabled=$('hosting-pull-saved').disabled=!connected||busy||!!inventory?.running||!remote;
    $('hosting-unpublish').disabled=!connected||busy||!remote;
  }
  function hostingSelect(name){
    hostingConnected='';hostingDirty=false;
    $('hosting-remote').replaceChildren(new Option('Connect to list worlds',''));
    $('hosting-profile').value=name||'';
    $('hosting-admin-password').value=$('hosting-admin-confirm').value='';
    const profile=hostingProfile();
    const defaults={name:'',host:'',sshUser:'root',sshPort:22,installRoot:'/opt/cinterforge',dataRoot:'/srv/cinterforge',publicHost:'',sshKey:''};
    for(const [key,id] of Object.entries(hostingFields))$(id).value=profile?.[key]??defaults[key];
    $('hosting-auth').textContent=profile?.developer?'Using existing developer configuration (read-only). '+(profile.password_configured?'Configured SSH password is not exposed.':'SSH key or agent.'):'Use a trusted SSH key or SSH agent. The host key must already be trusted by OpenSSH.';
    renderHosting();
  }
  function showHostingProfiles(profiles,preferred){
    hostingProfiles=profiles;const selector=$('hosting-profile');
    selector.replaceChildren(new Option('New profile',''),...profiles.map(p=>new Option(p.name,p.name)));
    hostingSelect(profiles.some(p=>p.name===preferred)?preferred:profiles[0]?.name||'');
  }
  async function loadHosting(){
    if(!hostingAllowed()||hostingLoading||hostingLoaded)return;
    hostingLoading=true;renderHosting();
    try{const result=await management('hosting-profiles');showHostingProfiles(result.profiles);hostingLoaded=true;}
    catch(error){$('hosting-note').textContent=error.message;}
    finally{hostingLoading=false;renderHosting();}
  }
  function setupHosting(){
    if(!$('hosting-profile'))return;
    $('hosting-profile').onchange=()=>hostingSelect($('hosting-profile').value);
    for(const id of Object.values(hostingFields))$(id).oninput=()=>{hostingDirty=true;hostingConnected='';renderHosting();};
    $('hosting-remote').onchange=$('hosting-local').onchange=renderHosting;
    $('hosting-unpublish').onclick=async()=>{
      const target=hostingProfile()?.name,folder=$('hosting-remote').value;
      if(!target||!folder){hostingStatus('Select a remote world to unpublish.',true);return;}
      if(!await confirmHosting('Unpublish '+folder,'Remove '+folder+' and all its saved ZIPs from '+target+'? Both remote Minecraft servers must be stopped. A private recovery copy remains; local saves are unchanged.','Unpublish world'))return;
      void operation('Unpublishing remote world…',async()=>{
        const result=await management('hosting-unpublish',{target,folder,confirm:true});
        try{await refreshHostingWorlds(target);}
        catch(error){throw new Error(result.message+' Remote world list refresh failed: '+String(error.message||error));}
        hostingStatus(result.message);return result.message;
      });
    };
    $('hosting-admin-password').oninput=$('hosting-admin-confirm').oninput=renderHosting;
    $('hosting-deploy').onclick=async()=>{
      const target=hostingProfile()?.name,password=$('hosting-admin-password').value,confirmation=$('hosting-admin-confirm').value;
      if(!target||!password||password!==confirmation)return;
      if(!await confirmHosting('Deploy CraftMaster','Deploy the local Linux Stage to '+target+' and reset administrator sessions?','Deploy CraftMaster'))return;
      $('hosting-admin-password').value=$('hosting-admin-confirm').value='';
      void operation('Publishing CraftMaster…',async()=>{const r=await management('hosting-deploy',{target,password,confirmation});$('hosting-note').textContent=r.message;return r.message;});
    };
    $('hosting-save').onclick=()=>{
      const settings={};for(const [key,id] of Object.entries(hostingFields))if(key!=='name')settings[key]=key==='sshPort'?Number($(id).value):$(id).value.trim();
      const target=$('hosting-name').value.trim();
      void operation('Saving hosting settings…',async()=>{const result=await management('hosting-save',{target,settings});showHostingProfiles(result.profiles,target);$('hosting-note').textContent='Settings saved. Connect to verify the server.';return 'Hosting settings saved.';});
    };
    $('hosting-delete').onclick=async()=>{
      const profile=hostingProfile();
      if(!profile||profile.developer||!await confirmHosting('Delete hosting profile '+profile.name,'Only local connection settings will be removed. No remote server, worlds or saves will be changed.','Delete profile'))return;
      void operation('Deleting hosting profile…',async()=>{const result=await management('hosting-delete',{target:profile.name,confirm:true});showHostingProfiles(result.profiles);hostingSelect('');$('hosting-note').textContent='Hosting profile deleted. No server data changed.';return 'Hosting profile deleted.';});
    };
    $('hosting-list').onclick=()=>{
      const target=hostingProfile()?.name;if(!target)return;
      hostingConnected='';renderHosting();
      void operation('Connecting to '+target+'…',async()=>{const result=await management('hosting-list',{target});$('hosting-remote').replaceChildren(new Option('Select remote world',''),...result.worlds.map(w=>new Option(w,w)));hostingConnected=target;$('hosting-note').textContent='Connected · '+result.worlds.length+' remote Java worlds.';return 'SSH connection verified.';});
    };
    for(const action of ['push','pull','pull-saved'])$('hosting-'+action).onclick=async()=>{
      const target=hostingProfile()?.name,folder=$('hosting-remote').value,world=$('hosting-local').value;
      if(!target||(action==='push'?!world:!folder)){hostingStatus('Select the world and hosting profile first.',true);return;}
      const label=action==='push'?((inventory.java_worlds||[]).find(w=>w.id===world)?.command_name||'local world')+' → '+target:target+' / '+folder+' → local saves';
      const description=(action==='pull-saved'?'Retrieve the last saved ZIP. Save on the remote server first to include its latest changes.':'Transfer the complete Java + Bedrock world.');
      if(!await confirmHosting(label,description+' A new world will be installed if missing. An existing destination of the same folder name will be backed up and replaced. Both local servers must be stopped. '+(action==='pull'?'Remote Minecraft servers must be stopped.':action==='push'?'The destination must be stopped.':''),action==='push'?'Push world':action==='pull'?'Pull world':'Pull last save'))return;
      if(!hostingAllowed()||inventory.running||hostingConnected!==target||hostingDirty){hostingStatus('Hosting connection or local server state changed. Check the world and try again.',true);return;}
      await transferWorld(action,target,world,folder);
    };
  }
  function setupWorkspace(){
    if(!adminWorkspace)return;
    setupPlayers();
    setupHosting();
    for(const id of ['hosting-log-link','server-log-link']){
      const link=$(id);if(link)link.addEventListener('click',event=>{event.preventDefault();navigateWorld('/server-log/');});
    }
    setupWorldActions();
    for(const tab of document.querySelectorAll('[data-workspace]'))tab.onclick=()=>switchWorkspace(tab.dataset.workspace);
    for(const tab of document.querySelectorAll('[data-properties]'))tab.onclick=()=>switchProperties(tab.dataset.properties);
    $('property-load').onclick=()=>{if(!hasDraft(propertyEdition)||confirm('Discard unsaved property edits and load saved settings?'))void loadProperties(propertyEdition);};
    $('property-filter').oninput=()=>renderPropertyPanel();
    $('property-update').onclick=()=>{
      const edition=propertyEdition,state=editors[edition];if(!state||!hasDraft(edition))return;
      void operation('Saving '+edition+' properties…',async()=>{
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
          const result=await management('command',{edition:e,world:currentId(),command,language:e==='bedrock'?$('bedrock-command-language').value:'java'});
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
  async function api(url, data, timeout=0) {
    const controller=timeout?new AbortController():null;
    const timer=controller?setTimeout(()=>controller.abort(),timeout):null;
    try {
    const response = await fetch(url, {method: data === undefined ? 'GET' : 'POST', credentials:'same-origin', cache:'no-store',
      headers: data === undefined ? {} : {'Content-Type':'application/json'},
      ...(controller?{signal:controller.signal}:{}),
      ...(data === undefined ? {} : {body:JSON.stringify(data)})});
    const result = await response.json().catch(() => null);
    if (!response.ok) throw new Error(result?.error || `HTTP ${response.status} from ${url}`);
    if (!result) throw new Error(`Invalid response from ${url} (HTTP ${response.status})`);
    return result;
    }finally{if(timer!==null)clearTimeout(timer);}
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
    const hostingNote=workspace==='hosting'||/^(Pushing|Pulling) complete world/.test(message)?$('hosting-note'):null;
    if(hostingNote){hostingNote.textContent=message;hostingNote.classList.remove('error');}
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
      if(hostingNote&&failure){hostingNote.textContent=String(failure.message||failure);hostingNote.classList.add('error');}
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
  async function managedConvert(world) {
    // Submit directly from the existing Admin page. Opening a browser popup
    // is optional navigation, never part of starting a conversion.
    report('Updating Atlas and Bedrock for '+world.command_name+'…');
    const result=await management('convert',{id:world.id});
    if(!result.message)throw new Error('CraftMaster did not report a conversion result.');
    return result.message;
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
        if(type==='update') return await managedConvert(world);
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
  let onlineWorldData=null,onlineWorldPending=false,onlineWorldLast=0;
  // Registry entries discover servers; their authenticated report enumerates
  // the actual worlds. This projection is held only in the current UI session,
  // never persisted as publication records or copied into another account store.
  let hostedInventories=new Map();
  function onlineWorldRows(){
    const catalog=onlineWorldData?.worlds||[], result=[];
    const seen=new Set();
    for(const entry of catalog){
      const host=entry.server_ip, remote=hostedInventories.get(host);
      if(!remote){result.push(entry);continue;}
      if(seen.has(host))continue;seen.add(host);
      const published=catalog.filter(w=>w.server_ip===host), used=new Set();
      for(const row of remote){
        const matches=published.filter(w=>w.name===row.name&&!used.has(w.id));
        const match=matches.length===1&&row.edition==='java'?matches[0]:null;
        if(match)used.add(match.id);
        result.push({...match,id:match?.id||'remote:'+host+':'+row.id,name:row.name,
          hostname:match?.hostname||host,server_ip:host,hosted_inventory:true,remote_world_id:row.id,
          published:match?.published===true,configured_hosting:!!entry.configured_hosting,
          bookmarked:!!(match?.bookmarked||entry.bookmarked),server_bookmark_id:match?.server_bookmark_id||entry.server_bookmark_id,edition:row.edition,remote_current:row.current,
          status:row.java||row.bedrock?'live':row.current?'stopped':'inactive',java:row.java,bedrock:row.bedrock,
          java_address:host+':25565',bedrock_address:host+':19132'});
      }
      // A stale publication may no longer correspond to any installed world.
      // Do not present it as another live hosted world.
    }
    return result;
  }
  if(embeddedPublish) window.addEventListener('message',event=>{
    if(event.source!==parent||event.origin!==navigationParent||event.data?.type!=='cinterforge-admin-hosted-inventory'||!Array.isArray(event.data.servers))return;
    const allowed=new Set((onlineWorldData?.worlds||[]).map(w=>w.server_ip));
    const next=new Map();
    for(const server of event.data.servers){
      if(!server||!allowed.has(server.host)||!Array.isArray(server.worlds))continue;
      const ids=new Set(), rows=[];
      for(const row of server.worlds){
        if(!row||typeof row.id!=='string'||!/^[a-f0-9]{24}$/.test(row.id)||ids.has(row.id)||typeof row.name!=='string'||!row.name||row.name.length>255||!['java','bedrock'].includes(row.edition))continue;
        ids.add(row.id);rows.push({id:row.id,name:row.name,edition:row.edition,current:row.current===true,java:row.java===true,bedrock:row.bedrock===true});
      }
      next.set(server.host,rows);
    }
    const previous=selectedOnlineWorld();
    hostedInventories=next;
    if(onlineSelection&&!selectedOnlineWorld()){
      const replacement=onlineWorldRows().find(w=>w.server_ip===previous?.server_ip&&w.name===previous?.name)||onlineWorldRows().find(w=>w.server_ip===previous?.server_ip);
      setOnlineSelection(replacement?.id||'');
    }
    if(inventory){render();updatePublishModes();}
  });
  // Client viewing context is independent of the world served by local Minecraft.
  // This is navigation state, not a persisted world grant or server selection.
  let onlineSelection='';
  if(adminWorkspace)try{onlineSelection=sessionStorage.getItem('craftmaster.onlineSelection')||'';}catch(_){}
  function selectedOnlineWorld(){return onlineWorldRows().find(w=>w.id===onlineSelection)||null;}
  function setOnlineSelection(id){
    onlineSelection=id;
    try{if(id)sessionStorage.setItem('craftmaster.onlineSelection',id);else sessionStorage.removeItem('craftmaster.onlineSelection');}catch(_){}
  }
  function onlinePublicURL(world,mode){
    // Use the validated registry server IP, never a domain fallback or private admin URL.
    const ip=world.server_ip;
    if(world.published!==true||typeof ip!=='string'||!/^(?:[0-9]{1,3}\.){3}[0-9]{1,3}$/.test(ip))return '';
    const value=mode==='site'?world.site_url:mode==='map'?world.map_url:'';
    if(!value)return '';
    try{
      const url=new URL(value),path=decodeURIComponent(url.pathname);
      if(url.origin!=='http://'+ip+':20330'||url.username||url.password||url.search||url.hash||path.includes('\\')||path.split('/').some(part=>part==='.'||part==='..'))return '';
      return (mode==='site'?path==='/':/^\/(?:published\/[^/]+\/Output\/[^/]+\.htm|atlas\/[a-f0-9]{24}\/(?:live\/|Worlds\/[^/]+\/[^/]+\.htm))$/.test(path))?url.href:'';
    }catch(_){return '';}
  }
  function onlineAdminURL(world){
    const ip=world.server_ip;
    if((world.published!==true&&!world.hosted_inventory)||typeof ip!=='string'||!/^(?:0|[1-9][0-9]{0,2})(?:\.(?:0|[1-9][0-9]{0,2})){3}$/.test(ip))return '';
    try{const url=new URL('https://'+ip+'/admin/');return url.hostname===ip?url.href:'';}catch(_){return '';}
  }
  function selectOnlineWorld(world,openAdmin=true){
    if(busy||!onlineWorldAllowed())return;
    setOnlineSelection(world.id);switchWorkspace('worlds');render();updatePublishModes();
    report('Viewing '+world.name+' (online). Local Minecraft servers are unchanged.');
    const url=onlineAdminURL(world);
    if(openAdmin&&embeddedPublish&&url)parent.postMessage({type:'cinterforge-admin-open-server',url},navigationParent);
  }
  function renderOnlineSelection(){
    const world=selectedOnlineWorld(), layout=$('admin-layout'), note=$('online-world-selection');
    layout.classList.toggle('online-selection',!!world);
    note.hidden=!world;
    if(world){
      $('current-world').textContent=world.name+' (online)';
      note.textContent='Current world: '+world.name+' (online) · '+(world.server_ip||'Server IP unavailable')+' · '+(world.status==='live'?'Live':world.status==='stopped'?'Not live':'Status unverified')+'. '+(onlinePublicURL(world,'map')?'Select Map to open its public Atlas.':'No public Atlas link found for this world. Refresh to check the hosted World Card again.')+ (onlineAdminURL(world)?' Select Admin to open the full hosted console here. The server requires its own administrator sign-in.':' Hosted Admin unavailable: no server IP.')+' Site, Game and embedded communications are unavailable for this online world.';
      layout.classList.add('no-properties');
    }else if(workspace!=='discord'&&workspace!=='hosting'){layout.classList.remove('no-properties');}
  }
  const onlineWorldAllowed=()=>adminWorkspace&&!!inventory?.authorized&&!!inventory?.owner_access&&!inventory?.hosted_deployment;
  function renderOnlineWorlds(){
    const section=$('online-world-section');if(!section)return;
    section.hidden=!onlineWorldAllowed();if(section.hidden){if(onlineSelection)setOnlineSelection('');renderOnlineSelection();return;}
    const selector=$('online-world-available'),add=$('online-world-add');
    $('online-world-refresh').disabled=onlineWorldPending;
    if(!onlineWorldData){selector.disabled=true;add.disabled=onlineWorldPending;return;}
    const serverKey=w=>w.server_ip||w.id;
    const saved=new Set(onlineWorldData.worlds.map(serverKey));
    const available=[];
    for(const candidate of onlineWorldData.available){
      const key=serverKey(candidate);
      if(saved.has(key))continue;
      saved.add(key); available.push(candidate);
    }
    const options=JSON.stringify(available.map(w=>[w.id,w.name,w.hostname]));
    if(selector.dataset.options!==options){const previous=selector.value;selector.replaceChildren(new Option('Select a published server',''),...available.map(w=>new Option(w.name+' — '+w.hostname,w.id)));selector.value=available.some(w=>w.id===previous)?previous:'';selector.dataset.options=options;}
    selector.disabled=onlineWorldPending||!onlineWorldData.catalog_available;
    add.disabled=onlineWorldPending;
    add.title=selector.value?'Add the selected published server':'Choose a published server to add';
    if(!onlineWorldPending){const note=$('online-world-status');if(onlineWorldData.catalog_available&&!available.length)note.textContent='All discovered servers are added. Open hosted Admin to see the complete server inventory.';}
    const root=$('online-worlds'), rows=onlineWorldRows(), signature=JSON.stringify([onlineWorldPending,onlineSelection,rows]);
    if(root.dataset.signature!==signature){root.replaceChildren(...rows.map(onlineWorldCard));root.dataset.signature=signature;}
    renderOnlineSelection();
  }
  function onlineWorldCard(world){
    const card=document.createElement('article');card.className='cf-card cf-card--world world-slot-card';card.dataset.worldId=world.id;
    card.classList.toggle('selected',world.id===onlineSelection);card.classList.toggle('current-world',world.id===onlineSelection);
    card.addEventListener('click',event=>{if(!event.target.closest('button'))selectOnlineWorld(world);});
    const slot=(tag,name)=>{const node=document.createElement(tag);node.className='slot slot-'+name;if(tag==='button')node.type='button';card.append(node);return node;};
    const state=slot('div','current');state.textContent=world.status==='live'?'● Live':world.status==='stopped'?'Not live':world.status==='inactive'?'Not active':'Status unknown';
    const remove=slot('button','top');remove.classList.add('slot-action');
    const inventoryOnly=world.hosted_inventory&&!world.bookmarked;
    remove.textContent=inventoryOnly?(world.published?'Published':'Hosted'):world.configured_hosting&&!world.bookmarked?'Published':'Remove';
    remove.disabled=onlineWorldPending||inventoryOnly||world.configured_hosting&&!world.bookmarked;
    remove.title=inventoryOnly?'World reported by the authenticated server':world.configured_hosting&&!world.bookmarked?'Listed by your configured hosting profile':'Remove this server bookmark';
    remove.onclick=()=>void changeOnlineWorld('remove',world.server_bookmark_id||world.id);
    const map=slot('button','map');map.classList.add('slot-action');map.title=onlinePublicURL(world,'map')?'Open public Atlas':'Select this world and show Atlas availability';
    if(world.thumbnail_url){const img=document.createElement('img');img.src=world.thumbnail_url;img.alt='';map.append(img);}
    const label=document.createElement('span');label.textContent='Map';map.append(label);
    map.onclick=()=>{if(busy)return;const url=onlinePublicURL(world,'map');selectOnlineWorld(world,false);if(!url){report('No public Atlas link found for '+world.name+'. Open the hosted Admin console for its available maps.');return;}if(embeddedPublish)parent.postMessage({type:'cinterforge-admin-online-map',url,hostname:world.server_ip},navigationParent);else if(publishBar)publishBar.querySelector('[data-publish-mode=map]')?.click();else location.assign(url);};
    const details=slot('button','details'),title=document.createElement('strong'),meta=document.createElement('small');
    details.classList.add('world-selection');details.setAttribute('aria-label','Select '+world.name+' (online)');details.setAttribute('aria-pressed',String(world.id===onlineSelection));details.onclick=()=>selectOnlineWorld(world);title.textContent=world.name+' (online)';meta.textContent=(world.published===true?'Published':world.hosted_inventory?'Hosted':world.published===false?'No longer listed':'Publication unverified')+' · '+(world.configured_hosting?'Configured hosting · ':'')+world.hostname;details.append(title,meta);
    for(const edition of ['java','bedrock']){const node=slot('button',edition);node.classList.add('slot-action');node.textContent=edition==='java'?'Java':'Bedrock';const status=document.createElement('small');status.className='slot-edition-state';status.textContent=(world[edition]?'Live':'Copy address');node.classList.toggle('online',!!world[edition]);node.append(status);node.disabled=(!world.hosted_inventory&&world.published!==true)||!world[edition+'_address']||(world.hosted_inventory&&!world[edition]);node.onclick=()=>copyServerAddress(world[edition+'_address'],edition);}
    slot('div','brand').textContent='CRAFTMASTER · ONLINE';return card;
  }
  async function changeOnlineWorld(action,id){
    if(onlineWorldPending||!onlineWorldAllowed())return;
    onlineWorldPending=true;renderOnlineWorlds();const note=$('online-world-status');note.textContent='Checking published servers…';
    try{
      if(action==='remove')await management('online-world-remove',{id});
      const result=await management(action==='add'?'online-world-add':'online-world-list',action==='add'?{id}:{});
      if(!Array.isArray(result.worlds)||!Array.isArray(result.available)||typeof result.catalog_available!=='boolean')throw new Error('Invalid online world catalog response');
      onlineWorldData=result;
      const hosts=new Set(result.worlds.map(w=>w.server_ip));
      for(const host of hostedInventories.keys())if(!hosts.has(host))hostedInventories.delete(host);
      if(onlineSelection&&!selectedOnlineWorld())setOnlineSelection('');
      if(embeddedPublish)parent.postMessage({type:'cinterforge-admin-hosted-inventory-request'},navigationParent);
      note.textContent=onlineWorldData.catalog_available?'Known servers · sign in to hosted Admin to discover all installed worlds.':'Catalog unavailable · publication and live status unverified.';
    }catch(error){note.textContent=error.message;if(onlineWorldData){onlineWorldData={worlds:onlineWorldData.worlds.map(w=>({...w,published:null,status:'unknown',java:false,bedrock:false})),available:[],catalog_available:false};}}
    finally{onlineWorldPending=false;onlineWorldLast=Date.now();if(inventory)render();updatePublishModes();}
  }
  function setupOnlineWorlds(){
    if(!$('online-world-section'))return;
    $('online-world-refresh').onclick=()=>void changeOnlineWorld('list');
    $('online-world-available').onchange=()=>renderOnlineWorlds();
    $('online-world-add').onclick=()=>{
      const selector=$('online-world-available');
      if(selector.value){void changeOnlineWorld('add',selector.value);return;}
      if(!onlineWorldData?.catalog_available){void changeOnlineWorld('list');return;}
      if(selector.options.length>1){selector.focus();if(typeof selector.showPicker==='function')try{selector.showPicker();}catch(_){}$('online-world-status').textContent='Choose a published server, then select Add Server.';}
      else $('online-world-status').textContent='All published servers are already added. Refresh to discover new ones.';
    };
  }
  function managedWorldCard(world){
    const card=document.createElement('article');card.className='cf-card cf-card--world world-slot-card';card.dataset.worldId=world.id;
    if(world.current&&!selectedOnlineWorld())card.classList.add('current-world');
    if(world.current&&!selectedOnlineWorld())card.classList.add('selected');
    const canSelect=!busy&&!!inventory.authorized&&(world.current||!inventory.running);
    card.addEventListener('click',()=>{if(canSelect)void selectCard(world);});
    const slot=(tag,name,action=false)=>{const node=document.createElement(tag);node.className='slot slot-'+name+(action?' slot-action':'');card.append(node);if(tag==='button')node.type='button';if(action)node.addEventListener('click',e=>e.stopPropagation());return node;};
    const current=slot('div','current');if(world.current){current.textContent=selectedOnlineWorld()?'Local server':'✓ Current';current.title='Current world';}
    const top=slot('button','top',true),bedrock=connection('bedrock');
    const online=e=>inventory[e+'_status']==='running'&&inventory[e+'_world_id']===world.id;
    const play=mobileClient&&online('bedrock')&&bedrock;
    top.textContent=play?'Play':'Download';top.disabled=!play&&!world.last_save;top.title=play?'Play Minecraft Bedrock':'Download last complete saved world';
    top.onclick=()=>{if(play)location.assign('minecraft://connect?serverUrl='+encodeURIComponent(bedrock.host)+'&serverPort='+bedrock.port);else downloadSave(world);};
    const map=slot('button','map',true);map.disabled=!world.atlas_ready;map.setAttribute('aria-label','Open Atlas of '+world.command_name);
    if(world.thumbnail){const img=document.createElement('img');img.src='/api/bedrock/world/icon?id='+encodeURIComponent(world.id);img.alt='';map.append(img);}
    const label=document.createElement('span');label.textContent=world.atlas_updating?'Live Map':'Map';map.append(label);map.onclick=()=>{if(world.atlas_url)navigateWorld(world.atlas_url);};
    const details=slot('button','details'),title=document.createElement('strong'),state=document.createElement('small');title.textContent=world.command_name;
    details.classList.add('world-selection');details.dataset.worldId=world.id;details.setAttribute('aria-pressed',String(!!world.current&&!selectedOnlineWorld()));details.setAttribute('aria-label','Select '+world.command_name);details.disabled=!canSelect;
    details.addEventListener('click',event=>{event.stopPropagation();if(canSelect)void selectCard(world);});
    state.textContent=(world.edition==='java'?'Java':'Bedrock')+' · '+(world.atlas_updating?'Atlas updating':world.atlas_ready?'Atlas available':'No Atlas')+(world.public_atlas_url?' · Shared Atlas':'');details.append(title,state);details.title=!canSelect&&inventory.running?'Stop both servers to switch worlds':state.textContent;
    for(const edition of ['java','bedrock']){const node=slot('button',edition,true),conn=connection(edition),status=document.createElement('small'),name=edition==='java'?'Java':'Bedrock';node.textContent=name;status.className='slot-edition-state';status.textContent=(online(edition)?'Online':'Offline')+' · Copy';node.classList.toggle('online',online(edition));node.append(status);node.disabled=!conn||!world.current||(edition==='java'&&world.edition!=='java');node.title=node.disabled?'Set this world current to connect':'Copy '+name+' server address';node.onclick=()=>{if(!conn)return;if(copyServerAddress(conn.address,name))report(edition==='java'?'Copied '+conn.address+'. Open Minecraft Java → Multiplayer → Add Server and paste the address.':'Copied '+conn.address+'. Open Minecraft Bedrock → Play → Servers → Add Server; enter '+conn.host+' and port '+conn.port+'.');};}
    slot('div','brand').textContent='CRAFTMASTER · CINTERFORGE';
    return card;
  }
  function worldCard(world) {
    if(managed&&adminWorkspace)return managedWorldCard(world);
    const card=document.createElement('article');card.className='cf-card cf-card--world';if(world.current)card.classList.add('current-world');
    const thumb = world.thumbnail ? document.createElement('img') : document.createElement('div');
    if(world.thumbnail){thumb.src='/api/bedrock/world/icon?id='+encodeURIComponent(world.id);thumb.alt=world.atlas_ready?'Latest Atlas map thumbnail':'Minecraft world thumbnail';thumb.className='thumb cf-card__media';}
    else{thumb.className='fallback cf-card__media';thumb.textContent='🌍';thumb.setAttribute('aria-label','No Minecraft world thumbnail');}
    card.append(thumb);
    const info=document.createElement('div');info.className='cf-card__details';
    const title=document.createElement('h3');title.textContent=world.command_name;info.append(title);
    const state=document.createElement('div');state.className='state';
    if(hosted){
      state.textContent=world.atlas_updating?'Atlas updating':world.atlas_ready?'Atlas available':'No completed Atlas';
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
      if(world.atlas_ready)map.addEventListener('click',()=>{navigateWorld(world.atlas_url);});
      if(managed && inventory.authorized){
        actions.append(button(world.current?'✓ Current World':'Set Current',['select',world],world.current||busy||inventory.running));
        if(world.edition==='java')actions.append(button('Update for Bedrock',['update',world],busy));
      }
      actions.append(map);
      if(world.last_save){
        const link=document.createElement('a');link.className='last-save-action';link.href=world.last_save.url;actions.classList.add('has-last-save');
        link.textContent='Last Save ZIP';link.setAttribute('aria-label','Download Last Save');link.download=world.command_name+'.zip';
        const when=world.last_save.saved_at?new Date(world.last_save.saved_at*1000).toLocaleString():'Previous save';
        link.title=when+' · '+(world.last_save.bytes/1048576).toLocaleString(undefined,{maximumFractionDigits:1})+' MB · Java + Bedrock';
        actions.append(link);
      }
      if (managed && world.current) for (const edition of ['java','bedrock']) {
        const address=inventory.server_addresses?.[edition]; if(address)actions.append(serverCopyButton(edition,address));
      }
      card.append(actions);return card;
    }
    actions.append(button(world.current?'✓ Current World':'Set Current',['select',world],world.current));
    if(world.edition==='java'){
      actions.append(button('Update for Bedrock',['update',world],busy || (!managed && !world.conversion?.needs_update)));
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
  const mobileClient=/Android|iPhone|iPad|iPod/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  const bedrockClient=mobileClient||/Windows/i.test(navigator.userAgent)&&!/Xbox/i.test(navigator.userAgent);
  if(mobileClient)document.documentElement.setAttribute('data-mobile-client','');
  function connection(edition){
    const saved=inventory?.server_addresses?.[edition]||'';
    const match=saved.match(/^(.*):(\d+)$/);
    const port=match?Number(match[2]):Number(inventory?.server_ports?.[edition]||(edition==='java'?25565:19132));
    const host=location.hostname||match?.[1]||'';
    if(!host||!Number.isInteger(port)||port<1||port>65535)return null;
    return {host,port,address:host+':'+port};
  }
  function renderJoinPanel(){
    const panel=$('join-panel');if(!panel)return;
    panel.hidden=false;
    const world=selectedWorld(),fallback=world||inventory.java_worlds?.[0]||inventory.worlds?.[0];
    const bedrock=connection('bedrock'),java=connection('java');
    const online=!!world&&inventory.bedrock_status==='running'&&(!inventory.bedrock_world_id||inventory.bedrock_world_id===world.id);
    const status=$('join-bedrock-status');status.textContent='Bedrock '+(online?'Online':inventory.bedrock_status==='starting'?'Starting':'Offline');status.classList.toggle('online',online);
    $('join-bedrock-address').textContent=world&&bedrock?'Bedrock: '+bedrock.address:'';
    $('join-java-address').textContent=world?.edition==='java'&&java?'Java: '+java.address:'';
    const play=$('join-play'),add=$('join-add');play.hidden=add.hidden=!bedrockClient||!world||!bedrock;
    for(const link of [play,add]){link.removeAttribute('href');link.setAttribute('aria-disabled','true');}
    if(world&&bedrock&&bedrockClient){
      if(online){play.href='minecraft://connect?serverUrl='+encodeURIComponent(bedrock.host)+'&serverPort='+bedrock.port;play.setAttribute('aria-disabled','false');}
      add.href='minecraft://?addExternalServer='+encodeURIComponent((world.name||world.command_name).replace(/\|/g,' '))+'|'+encodeURIComponent(bedrock.host)+':'+bedrock.port;add.setAttribute('aria-disabled','false');
    }
    $('join-copy-bedrock').title=bedrock?'Copy Bedrock address: '+bedrock.address:'Bedrock address unavailable';$('join-copy-bedrock').disabled=!world||!bedrock;$('join-copy-bedrock').onclick=()=>{if(bedrock&&copyServerAddress(bedrock.address,'Bedrock'))report('Copied Bedrock: '+bedrock.address);};
    $('join-copy-java').title=java?'Copy Java address: '+java.address:'Java address unavailable';$('join-copy-java').hidden=world?.edition!=='java';$('join-copy-java').disabled=!java;$('join-copy-java').onclick=()=>{if(java&&copyServerAddress(java.address,'Java'))report('Copied Java: '+java.address);};
    $('join-map').disabled=!fallback?.atlas_ready;$('join-map').onclick=()=>{if(fallback?.atlas_ready)navigateWorld(fallback.atlas_url);};
    const website=$('join-website');
    if(website){
      website.disabled=!fallback?.website_url;
      website.title=fallback?.website_url?'Open the bound Story website':fallback?.website_status||'Select a world with a built Story website';
      website.onclick=()=>{if(fallback?.website_url)navigateWorld(fallback.website_url);};
    }
  }
  function serverCopyButton(edition,address) {
    address=connection(edition)?.address||address;
    const node=document.createElement('button');node.type='button';
    const label=edition==='java'?'Java':'Bedrock';node.className=edition+'-copy';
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
      // The server's selected world is the only selection authority.
      $('test-comms').disabled=!allowed||busy||inventory.bedrock_status!=='running';
      $('op-player').disabled=!allowed||busy||inventory.bedrock_status!=='running';
      $('op-java-player').disabled=!allowed||busy||inventory.java_status!=='running';
      const status=inventory.comms_ready?'Essentials communications: loaded':'Essentials communications: '+(inventory.bedrock_status==='running'?'not verified':'offline');
      const last=inventory.comms_last;
      $('comms-status').textContent=status+(inventory.native_commands_ready?' · Native commands registered':'')+(last?' · '+last.sender+': '+last.message:'');
      $('refresh').disabled=!allowed||busy;
      const javaSelected=inventory.java_worlds.some(w=>w.current);
      if(!adminWorkspace){$('save-world').hidden=!inventory.hosted_deployment;$('save-world').disabled=!allowed||busy||!javaSelected;}
      $('pull-publish').hidden=!hostingAllowed()||!inventory.sync_targets?.length||!inventory.publication_channels?.length;
      $('pull-publish').disabled=!allowed||busy||inventory.running||!javaSelected;
      for(const edition of ['java','bedrock']){const status=inventory[edition+'_status'], node=$(edition+'-server');const active=['running','starting','external'].includes(status);node.textContent=(active?'Stop ':'Start ')+(edition==='java'?'Java':'Bedrock');node.className=active?'stop':'primary';node.disabled=!allowed||busy||(!active&&!inventory.current_world)||(edition==='java'&&!active&&!inventory.java_worlds.some(w=>w.current))||status==='external';}
    }else if(!hosted){
      const server=$('server');server.textContent=inventory.running?'Stop Bedrock':'Start Bedrock';
      server.className=inventory.running?'stop':'primary';server.disabled=busy || (!inventory.current_world && !inventory.running);
      $('packs').disabled=busy;$('refresh').disabled=busy;
      $('manage-status').textContent='Bedrock: '+(inventory.running?'running':'stopped');
    }
    const worlds=[...inventory.java_worlds,...inventory.worlds];
    const root=$('worlds'),focusedWorld=root.contains(document.activeElement)?document.activeElement.dataset.worldId:null;
    root.replaceChildren(...worlds.map(worldCard));
    if(focusedWorld){const choice=[...root.querySelectorAll('.world-selection')].find(node=>node.dataset.worldId===focusedWorld);if(choice&&!choice.disabled)choice.focus({preventScroll:true});}
    if(!worlds.length){const p=document.createElement('p');p.textContent='No worlds found';root.append(p);}
    const errors=[inventory.java_error,inventory.bedrock_error].filter(Boolean);
    $('inventory-status').textContent=errors.join(' · ');
    $('inventory-status').classList.toggle('error',errors.length>0);
    refreshWorkspace();
    renderOnlineWorlds();
    if(onlineWorldAllowed()&&workspace==='worlds'&&!onlineWorldPending&&Date.now()-onlineWorldLast>=30000)void changeOnlineWorld('list');
  }
  async function refresh(){
    const sequence=++refreshSequence;
    const next=await api('/api/bedrock/report');
    if(sequence!==refreshSequence)return;
    inventory=next;
    render();
    updatePublishModes();
  }
  if(managed){
    const serverControls=$('server-controls'), operatorControls=$('operator-controls');
    // The legacy Terminal-only report has one Bedrock control. Managed
    // CraftMaster uses the two independent controls exclusively.
    $('server')?.remove();
    operatorControls.hidden=false;
    // Recover the current server-control row when a WebView retained older
    // Admin markup. Do not let one missing optional container abort startup.
    let serverActions = $('server-actions');
    if(adminWorkspace && !serverActions){
      serverActions=document.createElement('div');
      serverActions.id='server-actions';serverActions.className='server-actions';
      serverActions.setAttribute('role','group');
      serverActions.setAttribute('aria-label','Server start and stop');
      serverControls.append(serverActions);
    }
    for(const [id,label] of [['java-server','Start Java'],['bedrock-server','Start Bedrock'],...(!adminWorkspace?[['save-world','Save World']]:[]),['pull-publish','Pull and Publish']]){const b=document.createElement('button');b.id=id;b.type='button';b.textContent=label;b.disabled=true;(adminWorkspace&&['java-server','bedrock-server'].includes(id)?serverActions:(adminWorkspace?operatorControls:serverControls)).append(b);}
    for(const [id,label] of [['test-comms','Test Communications'],['op-player','Op Bedrock Player'],['op-java-player','Op Java Player']]){const b=document.createElement('button');b.id=id;b.type='button';b.textContent=label;b.disabled=true;operatorControls.append(b);}
    $('test-comms').onclick=()=>void operation('Testing Essentials communications…',async()=>{const result=await management('comms');return result.message;});
    $('op-player').onclick=()=>{const player=window.prompt('Bedrock gamertag (join the server first):');if(player?.trim())void operation('Granting Bedrock operator permission…',async()=>{const result=await management('op',{player:player.trim()});return result.message;});};
    $('op-java-player').onclick=()=>{const player=window.prompt('Java player name (join the server first):');if(player?.trim())void operation('Granting Java operator permission…',async()=>{const result=await management('java-op',{player:player.trim()});return result.message;});};
    for(const id of ['packs','refresh'])$(id).disabled=true;
    if(!adminWorkspace)$('save-world').onclick=()=>{
      if(!confirm('Save the selected Java world? Both Minecraft servers will stop and the complete world snapshot will be prepared for local retrieval.'))return;
      const world=currentId();const publicDownload=confirm('Also allow anyone with the published Atlas link to download this complete save, including world and player data? Cancel keeps the save private.');void operation('Saving complete world…',async()=>{const r=await management('save-world',{world,public:publicDownload});return r.message;});
    };
    $('pull-publish').onclick=()=>{
      const targets=inventory.sync_targets||[], channels=inventory.publication_channels||[];
      const target=targets.length===1?targets[0]:prompt('Deployment: '+targets.join(', '),targets[0]);
      if(!targets.includes(target))return;
      const channel=channels.length===1?channels[0]:prompt('Cloudflare channel: '+channels.join(', '),channels.includes('beta')?'beta':channels[0]);
      if(!channels.includes(channel))return;
      if(!confirm('Retrieve the saved world from '+target+' and publish its contents to Cloudflare '+channel+'? Both local servers must be stopped. Approved published worlds may be publicly downloadable.'))return;
      const world=currentId();void operation('Pulling and publishing complete world…',async()=>{const r=await management('pull-publish',{world,target,channel});return r.message;});
    };
    const change=(edition,stop)=>{
      return operation('Changing '+edition+' server state…',async()=>{
        if(!stop&&adminWorkspace&&hasDraft(edition)&&!await requestHostingConfirmation('Start server','Start using saved '+edition+' properties? Unsaved edits will not be applied.','Start server'))return 'Start cancelled; unsaved properties retained.';
        const world=currentId();let request={edition,world};let r=await management(stop?'stop':'start',request);
        if(!stop&&r.bedrock_eula){
          const terms=r.bedrock_eula;
          if(!await requestBedrockConsent(terms))return 'Start cancelled; Bedrock EULA not accepted.';
          request={...request,accept_bedrock_eula:true};r=await management('start',request);
        }
        if(r.bedrock_eula)throw new Error('Bedrock consent was not recorded; retry Start.');
        for(let attempt=0;r.publication&&attempt<3;attempt++){
          const p=r.publication;
          const choice=await requestPublicationChoice(p,p.status==='update'&&!inventory.running);
          if(!choice)return 'Start cancelled.';
          r=await management('start',{...request,publication_choice:choice,revision:p.revision});
        }
        if(r.publication)throw new Error('Cloudflare revision changed during confirmation; retry Start.');
        return 'Server request completed.';
      });
    };
    setupWorkspace();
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
