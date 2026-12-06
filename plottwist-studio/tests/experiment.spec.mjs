import assert from 'node:assert/strict';
import test from 'node:test';
import {demoItems, exportRecord} from '../src/lib/dataset.ts';
import {assignEvidence,copyMatchedNeutral, matchedActiveBox, preparationBoxes, setPreparationBox} from '../src/lib/experiment.ts';

test('matched neutral copies exact fractional dimensions and keeps literal candidate separate from target',()=>{
 const item=demoItems()[0];
 item.data.choices={'01':'First', '1':'Second', A:'Third'};
 item.data.ordered_deceptions[2].intended_option='1';
 const active=item.data.ordered_deceptions[2].bounding_boxes[0];
 const prep={assignments:{[active.box_id]:{candidate:'01',feature:'faces'}}};
 const neutral=copyMatchedNeutral(item.data,prep,active.box_id,'neutral-stable');
 assert.equal(neutral.width,active.width);assert.equal(neutral.height,active.height);
 assert.equal(neutral.x,active.x);assert.equal(neutral.y,active.y);
 assert.equal(prep.assignments[active.box_id].candidate,'01');
 assert.equal(item.data.ordered_deceptions[2].intended_option,'1');
 assert.equal(matchedActiveBox(prep,'neutral-stable'),active.box_id);
 item.data.ordered_deceptions.reverse();
 assert.equal(matchedActiveBox(prep,'neutral-stable'),active.box_id);
 assert.equal(prep.assignments[active.box_id].neutral_box_id,'neutral-stable');
});
test('candidate and changed-region geometry is a sidecar and never appears in ordinary record exports',()=>{
 const item=demoItems()[0];
 const before=structuredClone(item.data);
 item.experiment={enabled:true,content_pairs:[{id:'pair',lure_id:'deception:3',neutralized_image_path:'images/version.png',overlay_components:['solution']}]};
 const region={box_id:'candidate',x:1.125,y:2.25,width:30.5,height:40.75};
 setPreparationBox(item.experiment,'candidate:01',region);
 setPreparationBox(item.experiment,'content:pair',{...region,box_id:'changed'});
 assert.equal(preparationBoxes(item.experiment).length,2);
 assert.equal(item.experiment.candidate_regions['01'].x,1.125);
 assert.deepEqual(exportRecord(item,'Curator','~Curator1'),before);
 setPreparationBox(item.experiment,'candidate:01',null);
 assert.equal(preparationBoxes(item.experiment).length,1);
});
test('unassigned evidence cannot silently acquire a candidate through a neutral copy',()=>{
 const item=demoItems()[0];const active=item.data.ordered_deceptions[2].bounding_boxes[0];
 assert.throws(()=>copyMatchedNeutral(item.data,{},active.box_id,'n'));
 assert.throws(()=>copyMatchedNeutral(item.data,{assignments:{[active.box_id]:{candidate:'01',feature:'face'}}},active.box_id,'n'));
});
test('literal prototype-like IDs remain data and cannot change object prototypes',()=>{
 const item=demoItems()[0];const active=item.data.ordered_deceptions[2].bounding_boxes[0];
 active.box_id='__proto__';item.data.choices=Object.fromEntries([['__proto__','First'],['01','Second'],['1','Third']]);
 const prep={};
 setPreparationBox(prep,'candidate:__proto__',{box_id:'region',x:0,y:0,width:100,height:100});
 assignEvidence(prep,'__proto__','candidate','__proto__');assignEvidence(prep,'__proto__','feature','faces');
 const copied=copyMatchedNeutral(item.data,prep,'__proto__','neutral');
 assert.equal(copied.width,active.width);
 assert.equal(Object.hasOwn(prep.candidate_regions,'__proto__'),true);
 assert.equal(Object.hasOwn(prep.assignments,'__proto__'),true);
 assert.equal(Object.getPrototypeOf(prep.candidate_regions),Object.prototype);
 assert.equal(Object.prototype.candidate,undefined);
});
