// G646GBB341 문·서랍·노크온 컨트롤러. 전달받은 웹 핸드오프(integration/g646-controller.mjs, 2026-11-30) 그대로. 고치지 않는다
// 문 각도는 도(°). 위 냉장실 문 0~110°는 제품 공식 규격, 아래 냉동실 문 110°는 임시 상한(공식 최대각 미확인). 경첩 궤적은 재현용이라 설치 판정에 쓰지 않는다
// Dependency-free controller for a GLTFLoader scene or a scene.clone(true).
// Uses local node transforms: placement yaw/position/scale remain host-owned.
const clamp=(x,lo,hi)=>Math.min(hi,Math.max(lo,Number.isFinite(Number(x))?Number(x):0));
const bindings=new WeakMap();
export function createG646Controller(root,spec,{light=null}={}){
 if(bindings.has(root))throw new Error('G646 controller already bound to this instance');
 const nodes=new Map();root.traverse(o=>{if(o.name)nodes.set(o.name,o);});
 const requireNode=id=>{const n=nodes.get(id);if(!n)throw new Error('Missing G646 node: '+id);return n;};
 for(const id of [...Object.keys(spec.hinges),...Object.keys(spec.drawers)])requireNode(id);
 const current=new Map(),target=new Map(),pulls=new Map(),ownedMaterials=[];
 let disposed=false,knock=false,timer=null;
 // Clone transparent and dynamic materials per instance; leave opaque materials
 // and all mesh geometry shared. Host placement transforms stay untouched.
 const materialCopies=new Map();
 root.traverse(o=>{
  if(!o.isMesh)return;
  const dynamic=o.name===spec.knockon.pane||o.name===spec.knockon.light_mesh;
  const local=mat=>{if(!mat.transparent&&!dynamic&&!mat.transmission)return mat;if(!materialCopies.has(mat)){const copy=mat.clone();if(copy.transparent||copy.transmission)copy.depthWrite=false;copy.needsUpdate=true;materialCopies.set(mat,copy);ownedMaterials.push(copy);}return materialCopies.get(mat);};
  o.material=Array.isArray(o.material)?o.material.map(local):local(o.material);
  if((Array.isArray(o.material)?o.material:[o.material]).some(m=>m.transparent||m.transmission))o.castShadow=false;
 });
 const assertAlive=()=>{if(disposed)throw new Error('G646 controller disposed');};
 const drawerDoor=id=>'door_'+(id.includes('_upper_')?'upper':'lower')+'_'+(id.includes('_left_')?'left':'right');
 function applyDoor(id,degrees){
  const d=spec.hinges[id],n=requireNode(id);n.rotation.set(0,d.sign*degrees*Math.PI/180,0);current.set(id,degrees);
  if(id==='door_upper_left')requireNode(spec.mullion.node).rotation.y=Math.min(degrees/25,1)*spec.mullion.fold_deg*Math.PI/180;
  n.updateMatrixWorld(true);
 }
 function setDrawer(id,requested){
  assertAlive();if(!spec.drawers[id])throw new Error('Unknown drawer: '+id);
  const value=clamp(requested,0,1),minimum=spec.drawers[id].minimum_door_open_deg;
  if(value>0&&(current.get(drawerDoor(id))||0)<minimum)throw new Error('Open '+drawerDoor(id)+' before pulling '+id);
  requireNode(id).position.z=spec.drawers[id].travel_mm*.001*value;pulls.set(id,value);root.updateMatrixWorld(true);return value;
 }
 function setDoor(id,requested,{animate=false}={}){
  assertAlive();const d=spec.hinges[id];if(!d)throw new Error('Unknown door: '+id);
  const degrees=clamp(requested,d.min_deg,d.max_deg);
  // Retract associated drawers before closing a door through their envelope.
  for(const drawer of Object.keys(spec.drawers))if(drawerDoor(drawer)===id&&degrees<spec.drawers[drawer].minimum_door_open_deg)setDrawer(drawer,0);
  target.set(id,degrees);if(!animate)applyDoor(id,degrees);return degrees;
 }
 const lampNode=requireNode(spec.knockon.light_mesh),glassNode=requireNode(spec.knockon.pane);
 const paneOpacity=glassNode.material.opacity;
 function setKnockOn(value){
  assertAlive();knock=Boolean(value);clearTimeout(timer);
  lampNode.material.emissiveIntensity=knock?4:0;
  // Full-transmission glass keeps alpha=1, avoiding two overlapping opacity
  // models. The real cavity lamp changes visibility through that actual pane.
  if(paneOpacity<1)glassNode.material.opacity=knock?Math.min(paneOpacity,.48):paneOpacity;
  glassNode.material.needsUpdate=true;
  if(light)light.intensity=knock?1.8:0;
  if(knock)timer=setTimeout(()=>{if(!disposed)setKnockOn(false);},spec.knockon.auto_off_seconds*1000);
 }
 function update(seconds){
  assertAlive();const step=240*clamp(seconds,0,.05);
  for(const[id,end]of target){const start=current.get(id)||0;const value=start<end?Math.min(end,start+step):Math.max(end,start-step);applyDoor(id,value);}
 }
 function reset(){assertAlive();for(const id of Object.keys(spec.hinges))setDoor(id,0);for(const id of Object.keys(spec.drawers))setDrawer(id,0);setKnockOn(false);}
 const api={setDoor,setDrawer,setKnockOn,update,reset,openAll(options){for(const[id,d]of Object.entries(spec.hinges))setDoor(id,d.max_deg,options);},closeAll(options){for(const id of Object.keys(spec.hinges))setDoor(id,0,options);},snapshot(){return{doors:Object.fromEntries(current),drawers:Object.fromEntries(pulls),knockOn:knock,upperOfficialMaximum:110,lowerOfficialMaximum:null};},dispose(){if(disposed)return;clearTimeout(timer);if(light)light.intensity=0;for(const m of ownedMaterials)m.dispose();disposed=true;bindings.delete(root);}};
 bindings.set(root,api);reset();return api;
}
