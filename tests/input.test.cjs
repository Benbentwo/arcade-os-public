const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const p={id:'GameCube',connected:true,buttons:[{pressed:false},{pressed:true}],axes:[-.8,0]};
const ctx={window:{},navigator:{getGamepads:()=>[p]}};
vm.runInNewContext(fs.readFileSync('launcher/input.js','utf8'),ctx);
const i=ctx.window.ArcadeInput;
assert.equal(i.pad(),p);
assert.equal(i.read(p,null).confirm,false);assert.equal(i.read(p,{confirm:{b:1},back:{b:0}}).confirm,true);
assert.equal(i.read(p,{left:{a:0,s:-1}}).left,true);
assert.equal(i.capture(p).b,1);p.buttons[1].pressed=false;assert.equal(i.capture(p).a,0);
assert.equal(i.read(null,null).confirm,false);
console.log('Controller mapping and hot unplug fallback checks passed');

assert.equal(i.read(p,{confirm:{a:0,s:-1}}).primary,true);
const gesture=i.gesture();
assert.equal(gesture(true,0).exit,false);
assert.equal(gesture(false,200).pause,true);
gesture(true,300);assert.equal(gesture(true,1700).exit,true);
assert.equal(gesture(false,1800).pause,false);
