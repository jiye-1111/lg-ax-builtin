import test from 'node:test';
import assert from 'node:assert/strict';
Object.defineProperty(globalThis, 'localStorage', {value:{getItem:()=>null,setItem(){}},configurable:true});
globalThis.document={getElementById:()=>null}; globalThis.window={};
const {openRunEditor}=await import('../../apps/web/js/wallrun.js');

test('Hauni manual editing receives every cabinet, its position and the specific owned unit', async()=>{
  const requests=[];
  const mount={hidden:false,dataset:{},classList:{toggle(){}},innerHTML:'',querySelector:()=>null,querySelectorAll:()=>[]};
  const presets=[{id:'bay_fridge',kind:'fridge',label:'냉장고장'},{id:'wall_door',kind:'upper',label:'상부장'}];
  const ctx={pid:'qa',room:{walls:[{wall_id:'w1',start:[0,0],end:[7,0]}]},presets:{presets,sources:{}},
    kinds:{fridge:{},upper:{}},finishes:{panel:[]},placed:()=>[],runs:()=>[],doors:()=>[],
    restore(){},preview(){},toast(){},wallPick(){},nameOf:s=>s,
    api:(path,opt)=>{requests.push(JSON.parse(opt.body));return new Promise(()=>{});}};
  const rows={base:[{preset:'bay_fridge',app:{sku:'A',owned_id:'own1'}},{preset:'bay_fridge',app:{sku:'A'}}],wall:[{preset:'wall_door'}]};
  const positions=[{tier:'base',idx:0,s0:150},{tier:'base',idx:1,s0:1200},{tier:'wall',idx:0,s0:3500}];
  const editor=openRunEditor(mount,ctx,{wall_id:'w1',rows,proposal_positions:positions});
  await new Promise(resolve=>setTimeout(resolve,180));
  try{
    const sent=requests[0];
    assert.deepEqual(sent.rows.base.map(m=>m.s_mm),[150,1200]);
    assert.deepEqual(sent.rows.wall.map(m=>m.s_mm),[3500]);
    assert.equal(sent.rows.base[0].app.owned_id,'own1');
    assert.equal(sent.rows.base[1].app.owned_id,undefined);
    assert.equal(sent.absolute,true);
  }finally{editor.cancel();}
});
