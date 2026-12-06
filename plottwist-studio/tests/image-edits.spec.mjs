import assert from 'node:assert/strict';
import test from 'node:test';
import {normalizeEditBounds,validImageEdit} from '../src/lib/image-edits.ts';

test('image edit drags normalize and clamp to native image pixels',()=>{
 assert.deepEqual(
  normalizeEditBounds({x:90,y:70},{x:-5,y:120},100,80),
  {id:'',x:0,y:70,width:90,height:10},
 );
});

test('image edit validation rejects out-of-bounds and malformed operations',()=>{
 const erase={id:'one',kind:'erase',x:10,y:12,width:30,height:20,fill:'#aabbcc'};
 assert.equal(validImageEdit(erase,100,80),true);
 assert.equal(validImageEdit({...erase,x:90},100,80),false);
 assert.equal(validImageEdit({...erase,fill:'white'},100,80),false);
 assert.equal(validImageEdit({id:'two',kind:'circle',x:0,y:0,width:20,height:20,stroke:'#ff0000',strokeWidth:3},100,80),true);
 assert.equal(validImageEdit({id:'three',kind:'text',x:0,y:0,width:40,height:20,text:'Note',color:'#000000',background:'#ffffffcc',fontSize:12},100,80),true);
});
