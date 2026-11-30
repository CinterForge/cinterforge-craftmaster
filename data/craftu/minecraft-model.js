/* CraftU Java resource-pack model reader. No renderer dependency except Babylon. */
(function (global) {
  'use strict';
  const sides = ['north','south','west','east','up','down'];
  const resource = (id) => {
    const parts = id.includes(':') ? id.split(':') : ['minecraft',id];
    if (parts.length !== 2 || !/^[a-z0-9_.-]+$/.test(parts[0]) ||
        !/^[a-z0-9_./-]+$/.test(parts[1]) || parts[1].split('/').some(p => !p || p === '.' || p === '..'))
      throw Error('Invalid resource identifier: ' + id);
    return parts;
  };
  const path = (id, type, ext) => {const [ns,name] = resource(id); return `assets/${ns}/${type}/${name}.${ext}`;};
  class JavaModels {
    constructor(packRoot) { this.root = new URL(packRoot, document.baseURI); this.local = new Map(); this.cache = new Map(); this.blobs = new Map(); }
    setLocal(files) {
      this.blobs.forEach(URL.revokeObjectURL); this.blobs.clear(); this.local.clear(); this.cache.clear();
      for (const f of files) {
        const name = f.webkitRelativePath || f.name;
        const match = name.match(/(?:^|\/)assets\/(minecraft\/(?:models|textures|items)\/.+)$/);
        const bare = name.match(/(?:^|\/)(minecraft\/(?:models|textures|items)\/.+)$/);
        if (match || bare) this.local.set('assets/' + (match || bare)[1], f);
      }
      return this.local.size;
    }
    async json(file) {
      if (!this.cache.has(file)) this.cache.set(file, (async () => {
        if (this.local.has(file)) return JSON.parse(await this.local.get(file).text());
        if (location.protocol === 'file:') {
          const data = global.CraftUOffline.models[file];
          if (!data) throw Error('Missing model asset: ' + file + ' — select local Java assets if needed.');
          return data;
        }
        const response = await fetch(new URL(file,this.root));
        if (!response.ok) throw Error('Missing model asset: ' + file + (file.startsWith('assets/minecraft/') ? ' — select your local Java assets below.' : ''));
        return response.json();
      })());
      try {return await this.cache.get(file);} catch(e) {this.cache.delete(file); throw e;}
    }
    texture(id) {
      const file = path(id,'textures','png');
      if (this.local.has(file)) {
        if (!this.blobs.has(file)) this.blobs.set(file,URL.createObjectURL(this.local.get(file)));
        return this.blobs.get(file);
      }
      return location.protocol === 'file:' && global.CraftUOffline.textures[file] ? global.CraftUOffline.textures[file] : new URL(file,this.root).href;
    }
    async resolveItem(id) {
      const item = await this.json(path(id,'items','json'));
      const definition = item.model;
      if (!definition || definition.type !== 'minecraft:model') throw Error('Unsupported item model selector: ' + id);
      return this.resolveModel(definition.model);
    }
    async resolveModel(id, stack = []) {
      if (stack.includes(id) || stack.length >= 64) throw Error('Cyclic or excessive model inheritance: ' + id);
      if (id === 'minecraft:item/generated' || id === 'minecraft:builtin/generated' || id === 'builtin/generated') return {generated:true,textures:{}};
      const child = await this.json(path(id,'models','json'));
      const parent = child.parent ? await this.resolveModel(child.parent.includes(':') ? child.parent : 'minecraft:'+child.parent,[...stack,id]) : {};
      return {...parent,...child,id,textures:{...parent.textures,...child.textures},display:{...parent.display,...child.display},
        generated:child.elements ? false : !!parent.generated};
    }
    textureId(model, value) {
      const seen = new Set();
      while (typeof value === 'string' && value.startsWith('#')) {
        if (seen.has(value)) throw Error('Cyclic texture reference: ' + value);
        seen.add(value); value = model.textures[value.slice(1)];
      }
      if (!value) throw Error('Unresolved model texture');
      resource(value); return value;
    }
    // Minecraft coordinates: +X east, +Y up, +Z south. Corners are TL,TR,BR,BL viewed from outside.
    static face(element, side, face) {
      const [x,y,z]=element.from, [X,Y,Z]=element.to;
      const vertices={north:[[X,Y,z],[x,Y,z],[x,y,z],[X,y,z]],south:[[x,Y,Z],[X,Y,Z],[X,y,Z],[x,y,Z]],
        west:[[x,Y,z],[x,Y,Z],[x,y,Z],[x,y,z]],east:[[X,Y,Z],[X,Y,z],[X,y,z],[X,y,Z]],
        up:[[x,Y,z],[X,Y,z],[X,Y,Z],[x,Y,Z]],down:[[x,y,Z],[X,y,Z],[X,y,z],[x,y,z]]}[side];
      const defaults={north:[16-X,16-Y,16-x,16-y],south:[x,16-Y,X,16-y],west:[z,16-Y,Z,16-y],east:[16-Z,16-Y,16-z,16-y],up:[x,z,X,Z],down:[x,16-Z,X,16-z]};
      const [u,v,U,V]=face.uv || defaults[side];
      const corners=[[u,v],[U,v],[U,V],[u,V]];
      const turns=(face.rotation || 0)/90;
      if (![0,1,2,3].includes(turns)) throw Error('Unsupported face rotation');
      const uv=vertices.flatMap((_,i)=>{const p=corners[(i+turns)%4];return [p[0]/16,1-p[1]/16];});
      const r=element.rotation;
      const transformed=vertices.map(p=>{
        if (!r) return p.map(n=>n/16);
        const axis=['x','y','z'].indexOf(r.axis); if (axis<0) throw Error('Invalid rotation axis');
        const a=(axis+1)%3,b=(axis+2)%3, rad=r.angle*Math.PI/180, c=Math.cos(rad), s=Math.sin(rad);
        const d=p.map((n,i)=>n-r.origin[i]); const q=d.slice();
        q[a]=c*d[a]-s*d[b]; q[b]=s*d[a]+c*d[b];
        if(r.rescale){const factor=1/Math.abs(c);q[a]*=factor;q[b]*=factor;}
        return q.map((n,i)=>(n+r.origin[i])/16);
      });
      const a=transformed[1].map((n,i)=>n-transformed[0][i]); const b=transformed[3].map((n,i)=>n-transformed[0][i]);
      const cross=[b[1]*a[2]-b[2]*a[1],b[2]*a[0]-b[0]*a[2],b[0]*a[1]-b[1]*a[0]];
      const length=Math.hypot(...cross)||1;const normal=cross.map(n=>n/length);
      return {positions:transformed.flat(),uv,normals:Array.from({length:4},()=>normal).flat(),indices:[0,2,1,0,3,2]};
    }
    async mesh(scene, model) {
      const B=global.BABYLON, root=new B.TransformNode('minecraft-model',scene);
      const materials=new Map(), pending=[];
      const material=(id)=>{
        if(materials.has(id))return materials.get(id);
        const mat=new B.StandardMaterial(id,scene); mat.specularColor=B.Color3.Black(); mat.backFaceCulling=false;
        // Decode once, then upload the decoded canvas to WebGL. Local-file
        // previews use embedded bytes from the canonical PNG, not file fetches.
        pending.push(new Promise((resolve,reject)=>{
          const image=new Image();
          image.onload=()=>{try {
            const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
            const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(image,0,0);
            const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
            let transparent=false,partial=false;for(let i=3;i<pixels.length;i+=4){if(pixels[i]!==255)transparent=true;if(pixels[i]>0&&pixels[i]<255)partial=true;}
            const t=new B.DynamicTexture(id,canvas,scene,false,B.Texture.NEAREST_SAMPLINGMODE);
            t.update(true);t.hasAlpha=transparent;t.wrapU=B.Texture.CLAMP_ADDRESSMODE;t.wrapV=B.Texture.CLAMP_ADDRESSMODE;
            mat.diffuseTexture=t;mat.useAlphaFromDiffuseTexture=transparent;mat.alphaCutOff=.1;
            mat.transparencyMode=partial?B.Material.MATERIAL_ALPHABLEND:transparent?B.Material.MATERIAL_ALPHATEST:B.Material.MATERIAL_OPAQUE;
            resolve();
          }catch(e){reject(e);}};
          image.onerror=()=>reject(Error('Missing texture: '+id)); image.src=this.texture(id);
        }));
        materials.set(id,mat); return mat;
      };
      const add=(id,geom,name)=>{const mesh=new B.Mesh(name,scene); const data=new B.VertexData();data.positions=geom.positions;data.indices=geom.indices;data.normals=geom.normals;data.uvs=geom.uv;data.applyToMesh(mesh);mesh.material=material(id);mesh.parent=root;return mesh;};
      try {
        if(model.generated && !model.elements) {
          // Flat two-sided inventory preview, not the game's pixel-edge extrusion.
          const layers=Object.keys(model.textures).filter(k=>/^layer\d+$/.test(k)).sort((a,b)=>Number(a.slice(5))-Number(b.slice(5)));
          if(!layers.length)throw Error('Generated item has no texture layers');
          layers.forEach((layer,i)=>{const z=8+i*.02;add(this.textureId(model,'#'+layer),JavaModels.face({from:[0,0,z],to:[16,16,z]},'south',{uv:[0,0,16,16]}),layer);});
        } else {
          if(!Array.isArray(model.elements)||!model.elements.length)throw Error('No static cuboid geometry: '+model.id);
          model.elements.forEach((element,i)=>{for(const side of sides){const face=element.faces?.[side];if(face)add(this.textureId(model,face.texture),JavaModels.face(element,side,face),`${i}-${side}`);}});
        }
        await Promise.all(pending);return root;
      } catch(e) {root.dispose(false,true);for(const mat of materials.values())mat.dispose(false,true);throw e;}
    }
  }
  global.CraftUJavaModels=JavaModels;
})(globalThis);
