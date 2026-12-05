// Native rendering of the existing shared Story menu. Gameplay belongs to the
// caller's live dispatcher; the explicit admin preview never changes state.
import { ActionFormData, ModalFormData } from '@minecraft/server-ui';
import { world, system } from '@minecraft/server';

const ID = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$/;
function validID(value) { return typeof value === 'string' && ID.test(value); }
function label(value, max) {
  if (typeof value !== 'string' || value.length > max || /[\x00-\x1f\x7f]/.test(value)) throw new Error('Invalid NPC menu label');
  return value;
}
export async function showNpcMenu(player, menu, dispatch, preview=false, reply='') {
  if (typeof dispatch !== 'function') throw new Error('NPC menu requires an action dispatcher');
  if (!menu || menu.schema !== 'cinterforge.npc-menu.v1' || !validID(menu.story) || !validID(menu.person) ||
      !Array.isArray(menu.items) || menu.items.length > 5 || !Number.isSafeInteger(menu.page) ||
      !Number.isSafeInteger(menu.pages) || menu.page < 1 || menu.pages < menu.page) throw new Error('Invalid NPC menu');
  const form = new ActionFormData().title(label(menu.name,80));
  const body = [label(menu.description,200), String(reply).slice(0,800)];
  if (menu.pages > 1) body.push(`Page ${menu.page} of ${menu.pages}`);
  if (preview) body.push('UI preview - no purchases, dialogue or achievements are changed.');
  form.body(body.filter(Boolean).join('\n'));
  const actions = [];
  const add = (title,intent) => { form.button(title); actions.push(intent); };
  for (const item of menu.items) {
    if (!item || !validID(item.id) || (item.price !== null && (!Number.isSafeInteger(item.price) || item.price < 0))) throw new Error('Invalid NPC menu item');
    const name=label(item.name,72), currency=label(item.currency,48);
    add(item.price === null ? `${name} - price not configured` : `Buy ${name} - ${item.price} ${currency}`, {kind:item.price===null?'unavailable':'buy',item:item.id});
  }
  add('Talk',{kind:'talk'});
  if (menu.page > 1) add('Previous',{kind:'page',page:menu.page-1});
  if (menu.page < menu.pages) add('Next',{kind:'page',page:menu.page+1});
  add('Close',null);
  const response=await form.show(player);
  if (response.canceled) return;
  const action=actions[response.selection];
  if (action?.kind === 'talk' && !preview) {
    const conversation = await new ModalFormData().title(menu.name).textField('Say something', 'Your message').show(player);
    if (conversation.canceled) return;
    const message = String(conversation.formValues?.[0] ?? '').trim().slice(0,160);
    if (message) await dispatch({story:menu.story,person:menu.person,kind:'talk',message});
  } else if (action) await dispatch({story:menu.story,person:menu.person,...action});
}
export function previewNpcMenu(player, menu) {
  return showNpcMenu(player,menu,async ()=>{player.sendMessage('Preview only. No live gameplay handler is connected.');},true);
}

// Only the native host may configure this world or submit a transaction. The
// player can choose a menu action but cannot supply an item identifier or price.
let configuration = null;
const places = new Map();
const busy = new Set();
function report(value) { console.warn('CINTERFORGE_NPC_REQUEST:'+JSON.stringify({...value,nonce:configuration.nonce})); }
function personID(entity) {
  const tag = entity.getTags().find(t => t.startsWith('cinterforge.story_person.'));
  return tag?.slice('cinterforge.story_person.'.length);
}
function nearby(player, person) {
  return player.dimension.getEntities({location:player.location,maxDistance:6})
    .some(entity => personID(entity)===person);
}
function request(player, payload) {
  const {x,y,z} = player.location;
  report({player:player.name,position:[x,y,z],dimension:player.dimension.id,...payload});
}
world.beforeEvents.playerInteractWithEntity.subscribe(event => {
  const person = personID(event.target);
  if (!person) return;
  event.cancel = true; // Prevent bypassing Story transactions through vanilla trades.
  const player = event.player;
  if (!configuration?.ready || !configuration.people.includes(person)) {
    system.run(() => player.sendMessage('Story conversation is not ready.'));
    return;
  }
  system.run(() => {
    if (!busy.has(player.id) && nearby(player,person)) request(player,{kind:'open',person});
  });
});
// Native callbacks and local volume transitions. Never send player position
// samples to the external Story host just because someone moved a block.
function eventSignal(type, player, fields={}) {
  if(!configuration?.ready)return;
  report({kind:'event',type,player:player?.name??null,...fields});
}
function placeAt(player) {
  if(!['overworld','minecraft:overworld'].includes(player.dimension.id))return null;
  const p=player.location,point=[Math.floor(p.x),Math.floor(p.y),Math.floor(p.z)];
  const matches=configuration.volumes.filter(row=>point.every((n,i)=>row.min[i]<=n&&n<=row.max[i]));
  return matches.length===1?matches[0].id:matches.length===0?configuration.fallback:null;
}
function observePlace(player) {
  if(!configuration?.ready)return;
  const old=places.get(player.id);
  if(!places.has(player.id))eventSignal('player_join',player);
  const next=placeAt(player);
  if(old!==next) {
    if(old)eventSignal('place_exit',player,{place:old});
    if(next)eventSignal('place_enter',player,{place:next});
  }
  places.set(player.id,next);
}
system.runInterval(()=> {
  if(!configuration?.ready)return;
  for(const player of world.getAllPlayers()) {
    try {observePlace(player);} catch(error) {console.warn('Story volume sensor failed: '+String(error));}
  }
},10);
world.afterEvents.playerSpawn.subscribe(event=>{if(event.initialSpawn&&configuration?.ready)observePlace(event.player);});
world.afterEvents.playerLeave.subscribe(event=>{
  if(configuration?.ready) {
    const old=places.get(event.playerId);
    if(old)eventSignal('place_exit',{name:event.playerName},{place:old});
    eventSignal('player_leave',{name:event.playerName});
  }
  places.delete(event.playerId);busy.delete(event.playerId);
});
world.afterEvents.playerInteractWithEntity.subscribe(event=>{
  if(!personID(event.target))eventSignal('entity_interact',event.player,{entity:event.target.typeId});
});
world.afterEvents.playerInteractWithBlock.subscribe(event=>{
  eventSignal('block_interact',event.player,{block:event.block.typeId,position:[event.block.location.x,event.block.location.y,event.block.location.z],dimension:event.block.dimension.id});
});
world.afterEvents.playerInventoryItemChange.subscribe(event=>{
  const stack=event.itemStack;
  eventSignal('inventory_change',event.player,{item:stack?.typeId??null,count:stack?.amount??0,slot:event.slot??null});
});
world.afterEvents.playerDimensionChange.subscribe(event=>{
  eventSignal('dimension_change',event.player,{from:event.fromDimension?.id??null,to:event.toDimension?.id??null});
  if(configuration)observePlace(event.player);
});
export function customStoryEvent(event) {
  if(!configuration?.ready)return;
  const payload=JSON.parse(event.message);
  if(!payload||!validID(payload.name))throw new Error('Custom Story event requires a valid name');
  const source=event.sourceEntity;
  const player=source?.typeId==='minecraft:player'?source:null;
  eventSignal('custom',player,{name:payload.name,data:payload.data??null});
}

function inventoryCount(player, type) {
  const container = player.getComponent('minecraft:inventory')?.container;
  if (!container) throw new Error('Native player inventory unavailable');
  let count=0;
  for(let i=0;i<container.size;i++) {
    const item=container.getItem(i);
    if(item?.typeId===type) count+=item.amount;
  }
  return count;
}
function receipt(token, status, error='') {
  console.warn('CINTERFORGE_NPC_RECEIPT:'+JSON.stringify({token,status,error:String(error).slice(0,200),nonce:configuration.nonce}));
}
export function liveNpcEvent(event) {
  const payload = JSON.parse(event.message);
  if (event.id==='cinter:npc_ui_config') {
    if (!/^[a-f0-9]{48}$/.test(payload.nonce)||!validID(payload.story)||!Array.isArray(payload.people)||!payload.people.every(validID)) throw new Error('Invalid bound NPC catalog');
    configuration={...payload,volumes:[],fallback:payload.fallback??null,ready:false};places.clear();return;
  }
  if(event.id==='cinter:npc_ui_people') {
    if(!configuration||payload.nonce!==configuration.nonce||!Array.isArray(payload.people)||!payload.people.every(validID))throw new Error('Invalid Story people');
    configuration.people.push(...payload.people);return;
  }
  if (event.id==='cinter:npc_ui_volumes') {
    if(!configuration||payload.nonce!==configuration.nonce||!Array.isArray(payload.volumes))throw new Error('Invalid Story volumes');
    for(const row of payload.volumes) {
      if(!validID(row.id)||!Array.isArray(row.min)||!Array.isArray(row.max)||row.min.length!==3||row.max.length!==3||!row.min.every(Number.isSafeInteger)||!row.max.every(Number.isSafeInteger)||!row.min.every((n,i)=>n<=row.max[i]))throw new Error('Invalid Story volume');
    }
    configuration.volumes.push(...payload.volumes);return;
  }
  if(event.id==='cinter:npc_ui_ready') {
    if(!configuration||payload.nonce!==configuration.nonce)throw new Error('Invalid Story readiness');
    configuration.ready=true;return;
  }
  const player=world.getAllPlayers().find(p=>p.name===payload.player);
  if (!player) throw new Error('NPC player is not online');
  if (!configuration||payload.nonce!==configuration.nonce) throw new Error('Live NPC host is not configured');
  if (event.id==='cinter:npc_ui_show') {
    if(payload.menu.story!==configuration.story||!configuration.people.includes(payload.menu.person)||!nearby(player,payload.menu.person)||!/^[a-f0-9]{32}$/.test(payload.ticket)) throw new Error('Invalid live NPC dialog');
    if(busy.has(player.id)) return;
    busy.add(player.id);
    system.run(async()=>{
      try {
        await showNpcMenu(player,payload.menu,async action=>{
          if(nearby(player,payload.menu.person)) request(player,{kind:'action',person:payload.menu.person,ticket:payload.ticket,action});
        },false,payload.reply);
      } catch(error) {player.sendMessage(String(error));}
      finally {busy.delete(player.id);}
    });
  } else if(event.id==='cinter:npc_ui_inventory') {
    const token=payload.token;
    if(!/^[a-f0-9]{32}$/.test(token)||!Array.isArray(payload.changes)||payload.changes.length>16) throw new Error('Invalid inventory request');
    system.run(()=>{
      let mutated=false;
      try {
        for(const row of payload.changes) {
          if(!/^[a-z0-9_]+:[a-z0-9_]+$/.test(row.item)||![row.before,row.after].every(v=>Number.isSafeInteger(v)&&v>=0&&v<=4096)) throw new Error('Invalid native inventory binding');
          if(inventoryCount(player,row.item)!==row.before) throw new Error('Native inventory differs from Story');
        }
        // All writes are native commands. Script API reads only verify the
        // physical counts; it never inserts items directly into containers.
        for(const row of [...payload.changes].sort((a,b)=>Number(a.after>=a.before)-Number(b.after>=b.before))) {
          const delta=row.after-row.before;
          if(!delta) continue;
          mutated=true;
          player.runCommand(delta>0?`give @s ${row.item} ${delta}`:`clear @s ${row.item} 0 ${-delta}`);
        }
        for(const row of payload.changes) if(inventoryCount(player,row.item)!==row.after) throw new Error('Native item count not confirmed');
        receipt(token,'ok');
      } catch(error) {receipt(token,mutated?'uncertain':'rejected',error);}
    });
  } else if(event.id==='cinter:npc_ui_score') {
    if(!Number.isSafeInteger(payload.score)) throw new Error('Invalid native score');
    system.run(()=>{
      player.runCommand(`scoreboard players set @s cf_story ${payload.score}`);
      player.runCommand('scoreboard objectives setdisplay sidebar cf_story');
    });
  } else if(event.id==='cinter:npc_ui_error') {
    system.run(()=>player.sendMessage(String(payload.message).slice(0,300)));
  }
}
