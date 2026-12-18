// Test composition ordering without an arm or camera.
const assert = require('node:assert/strict');
const {reviewedDetail} = require('./review_detail.js');
(async () => {
  const calls = [];
  const tools = {mcp__wetrobo__look: async p => {calls.push('look'); return p;}};
  const phase = async (t,a) => {assert.equal(t,tools); calls.push('phase');return a.phase;};
  const detail={camera:'test',upright:true};
  assert.deepEqual(await reviewedDetail(tools,phase,{phase:'state',detail}),{phase:'state',detail});
  assert.deepEqual(calls,['phase','look']);
  assert.deepEqual(await reviewedDetail(tools,phase,{phase:'state'}),{phase:'state',detail:null});
  console.log('reviewedDetail composition test passed');
})();
