const assert = require("node:assert/strict");
const source = require("node:fs").readFileSync(__dirname + "/index.html","utf8").split("<script>")[1].split("const el=")[0];
const {fight,simulate} = Function(source+";return {fight,simulate}")();
const u=(atk,hp,taunt=false,shield=false)=>({atk,hp,taunt,shield});
for(const [a,b,r] of [[u(1,1),u(1,1),0],[u(1,1,false,true),u(1,1),1],[u(0,5),u(0,2),0],[u(0,3,true,true),u(1,1),-1],[u(100,2),u(1,1),1]]){
 assert.equal(fight([[a],[b]],1),r);
}
const t=[[u(4,1),u(5,1),u(1,1)],[u(1,2),u(6,1,true)]];
const log=[],original=JSON.stringify(t);
fight(t,11,log);
assert.match(log[0],/己方1号 → 对方2号/);
assert.match(log[1],/对方1号/);
assert.deepEqual(simulate(t,500,4),simulate(t,500,4));
assert.equal(JSON.stringify(t),original);
assert.equal(simulate(t,500,4).reduce((a,b)=>a+b),100);
console.log("PASS");
