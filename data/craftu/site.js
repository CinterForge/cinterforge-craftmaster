document.querySelectorAll('[data-filter]').forEach(input=>{const items=[...document.querySelectorAll('.filterable')];const status=document.querySelector('.filter-status');function update(){const q=input.value.trim().toLowerCase();let n=0;for(const item of items){const match=(item.dataset.search||item.textContent).toLowerCase().includes(q);item.hidden=!match;if(match)n++}if(status)status.textContent=q?`${n} of ${items.length} matches`:`${items.length} entries`;}input.addEventListener('input',update);update();});
// The model inspector uses the same authored resource-pack paths as Minecraft.
(async function () {
  const viewer=document.getElementById('model-viewer');if(!viewer)return;
  const el=id=>document.getElementById(id), status=el('model-status'), select=el('model-select');
  let engine, scene, root, camera, generation=0, spin=false;
  const loader=new CraftUJavaModels('../java_object_resources/');
  const fail=e=>{status.textContent=e.message||String(e);status.dataset.error='true';};
  const clear=()=>{if(scene){scene.dispose();scene=null;}root=null;camera=null;el('model-fallback').hidden=true;el('model-canvas').hidden=false;};
  try {
    if(!globalThis.BABYLON || BABYLON.Engine.Version!=='9.26.1') throw Error('Required Babylon.js 9.26.1 bundle unavailable.');
    const catalog=location.protocol==='file:' ? CraftUOffline.catalog.records : (await (await fetch('item-artwork.json')).json()).records;
    const objectIds={card:'card',binder:'binder',collection:'collection',graphic_novel:'graphic_novel',magazine_rack:'magazine_rack',arcade:'cinterforge'};
    const terminals={'1x1':'1','2x1':'sm','2x2':'2','3x2':'med','3x3':'3','4x3':'lg','4x4':'4','5x4':'xl'};
    const entries=Object.entries(catalog).flatMap(([key,row])=>{
      if(row.java_standin)return [[key,row.name,row.java_standin.placed_model,'Placed stand-in']];
      if(row.workstation_model)return [[key,row.name,row.workstation_model,'Faculty lectern']];
      const id=(row.minecraft_id||'').replace(/^cinter:/,'');
      if(objectIds[id])return [[key,row.name,'cinterforge:'+objectIds[id],'Existing object']];
      if(id.startsWith('terminal_')&&terminals[id.slice(9)])return [[key,row.name,'cinterforge:terminal_'+terminals[id.slice(9)]+'_display','Display tile']];
      if(row.java_model)return [[key,row.name,row.java_model,'Inventory sprite']];
      return [[key,row.name,row.minecraft_id?.startsWith('minecraft:')?row.minecraft_id:null,'Inventory illustration']];
    }).sort((a,b)=>a[1].localeCompare(b[1]));
    const byKey=new Map(entries.map(e=>[e[0],e]));
    const chosen=new URLSearchParams(location.search).get('item');
    function options(keep){const q=el('model-search').value.toLowerCase().trim();select.replaceChildren();for(const e of entries){if(!e.join(' ').toLowerCase().includes(q))continue;const o=new Option(`${e[1]} — ${e[3]}`,e[0]);select.add(o);}if([...select.options].some(o=>o.value===keep))select.value=keep;}
    options(byKey.has(chosen)?chosen:entries.find(e=>e[0]==='element-constructor')?.[0]||entries.find(e=>e[3]==='Placed stand-in')?.[0]);
    const canvas=el('model-canvas');engine=new BABYLON.Engine(canvas,true,{preserveDrawingBuffer:true,stencil:true});
    engine.runRenderLoop(()=>{if(scene&&camera){if(spin)camera.alpha+=engine.getDeltaTime()*0.00045;scene.render();}});
    window.addEventListener('resize',()=>engine.resize());window.addEventListener('pagehide',()=>{generation++;clear();engine.dispose();});
    function reset(){if(!camera||!root)return;const bounds=root.getHierarchyBoundingVectors(true),center=bounds.min.add(bounds.max).scale(.5),size=bounds.max.subtract(bounds.min).length();camera.setTarget(center);camera.alpha=-Math.PI/3;camera.beta=Math.PI/2.7;camera.radius=Math.max(size*1.7,1);camera.lowerRadiusLimit=Math.max(size*.3,.1);camera.upperRadiusLimit=Math.max(size*8,4);}
    async function load(){const token=++generation;clear();delete status.dataset.error;const entry=byKey.get(select.value);if(!entry){status.textContent='No matching models.';el('model-identity').textContent='';return;}
      el('model-identity').textContent=(catalog[entry[0]].public_name||catalog[entry[0]].minecraft_id||entry[0])+' · '+entry[3]+(catalog[entry[0]].public_deferred?' · Deferred':'');status.textContent='Loading '+entry[1]+'…';
      let next;
      const illustration=(reason)=>{const img=el('model-fallback');img.src='../'+catalog[entry[0]].texture;img.alt=entry[1];img.hidden=false;canvas.hidden=true;status.textContent=entry[1]+' · '+reason;};
      if(!entry[2] || (entry[3]==='Inventory illustration' && !loader.local.size)){illustration('Inventory illustration (native model not supplied)');return;}
      try {const model=await loader.resolveItem(entry[2]);if(token!==generation)return;next=new BABYLON.Scene(engine);next.useRightHandedSystem=true;next.clearColor=new BABYLON.Color4(.09,.13,.18,1);
        const cam=new BABYLON.ArcRotateCamera('orbit',-Math.PI/3,Math.PI/2.7,4,BABYLON.Vector3.Zero(),next);cam.minZ=.01;cam.wheelDeltaPercentage=.025;cam.attachControl(canvas,true);
        const light=new BABYLON.HemisphericLight('sky',new BABYLON.Vector3(.5,1,-.4),next);light.intensity=1.15;
        const shape=await loader.mesh(next,model);if(token!==generation){next.dispose();return;}scene=next;root=shape;camera=cam;reset();engine.resize();status.textContent=`${entry[1]} · ${shape.getChildMeshes().length} faces · ${model.generated?'flat inventory preview':'resource-pack geometry'}`;
      }catch(e){if(next)next.dispose();if(token===generation){if(entry[3]==='Faculty lectern'||entry[3]==='Inventory illustration')illustration('Texture preview — '+(e.message||String(e)));else fail(e);}}}
    select.addEventListener('change',load);el('model-search').addEventListener('input',()=>{const before=select.value;options(before);if(before!==select.value)load();});
    el('model-reset').addEventListener('click',reset);el('model-spin').addEventListener('click',e=>{spin=!spin;e.currentTarget.setAttribute('aria-pressed',String(spin));});
    el('model-local').addEventListener('change',e=>{const count=loader.setLocal(e.target.files);el('model-local-status').textContent=`${count} local vanilla assets indexed.`;load();});
    await load();
  }catch(e){fail(e);}
})();
