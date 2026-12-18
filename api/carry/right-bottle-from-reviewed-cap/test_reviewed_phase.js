// Offline regression cases from the 2026-12-02 left-table run. No robot tools.
const test = require('node:test');
const assert = require('node:assert/strict');
const {reviewedPhase, continueTransferReview} = require('./reviewed_phase.js');
const receipt = data => ({content: [{type: 'text', text: JSON.stringify(data)}]});

test('interactive transfer waits for review prompt before capturing outcome', async () => {
  const {tools, calls} = fakeTools();
  const chunks = ['motion underway', 'Supply JSON ', 'update path after current MCP image review:'];
  tools.write_stdin = async args => {
    calls.push(['stdin', args]);
    return {session_id: 7, output: chunks.shift()};
  };
  const result = await continueTransferReview(tools, {sessionId: 7,
    reviewPath: '/run/review.json', arm: 'different-arm'});
  assert.deepEqual(calls.map(x => x[0]), ['stdin', 'stdin', 'stdin', 'snapshot']);
  assert.equal(calls[0][1].chars, '/run/review.json\n');
  assert.equal(calls[1][1].chars, '');
  assert.match(result.execution.output, /motion underwaySupply JSON update path/);
});

test('interactive transfer retains process failure and captures without replay', async () => {
  const {tools, calls} = fakeTools();
  tools.write_stdin = async () => ({exit_code: 1, output: 'motion failed'});
  const result = await continueTransferReview(tools, {sessionId: 7,
    reviewPath: '/run/review.json', arm: 'different-arm'});
  assert.equal(result.execution.exit_code, 1);
  assert.deepEqual(calls.map(x => x[0]), ['snapshot']);
});

function fakeTools({snapshotFails = false, failedCamera = null} = {}) {
  const calls = [];
  const tools = {
    mcp__wetrobo__snapshot_all: async args => {
      calls.push(['snapshot', args]);
      if (snapshotFails) throw new Error('Stale module frame');
      return receipt({frames: [{camera: 'table-camera'}]});
    },
    mcp__wetrobo__robot_facts: async () => {
      calls.push(['facts']);
      return receipt({cameras: ['table-camera', 'auxiliary', 'broken'].map(name => ({name}))});
    },
    mcp__wetrobo__capture: async args => {
      calls.push(['capture', args]);
      if (args.camera === failedCamera) throw new Error('camera unavailable');
      return receipt({camera: args.camera});
    },
    exec_command: async args => { calls.push(['execute', args]); return {exit_code: 0, output: 'receipt'}; },
  };
  return {tools, calls};
}

test('first call only observes configured table cameras, without leasing or running a phase', async () => {
  const {tools, calls} = fakeTools();
  const result = await reviewedPhase(tools, {arm: 'different-arm'});
  assert.equal(result.hardware_motion, false);
  assert.match(result.readinessNote, /native defaults active/);
  assert.match(result.readinessNote, /not itself a prerequisite/);
  assert.deepEqual(calls, [['snapshot', {arm: 'different-arm', include_image: true}]]);
});

test('named target defaults to table coverage without unrelated cameras or leasing', async () => {
  const {tools, calls} = fakeTools({failedCamera: 'broken'});
  const result = await reviewedPhase(tools, {arm: 'different-arm', target: 'nearest capped tube'});
  assert.equal(result.hardware_motion, false);
  assert.equal(result.target, 'nearest capped tube');
  assert.deepEqual(calls.map(x => x[0]), ['snapshot']);
  assert.deepEqual(result.observation.additional, []);
  assert.match(result.nextReview, /phase: search/);
  assert.match(result.nextReview, /before leasing/);
});

test('named target search recovers a stale composite but does not change explicit phases', async () => {
  const {tools, calls} = fakeTools({snapshotFails: true, failedCamera: 'broken'});
  const result = await reviewedPhase(tools, {arm: 'different-arm', target: 'edge-clipped tube'});
  assert.match(result.observation.snapshotError, /Stale/);
  assert.equal(result.observation.additional.filter(x => x.capture).length, 2);
  assert.equal(calls.some(x => x[0] === 'execute'), false);
  const normal = fakeTools();
  await reviewedPhase(normal.tools, {arm: 'different-arm', target: 'tube', phase: 'close',
    script: '/unit/script.py', config: '/run/config.json', output: '/run/result'});
  assert.deepEqual(normal.calls.map(x => x[0]), ['execute', 'snapshot']);
});

test('all-camera search keeps usable views when an auxiliary capture fails', async () => {
  const {tools, calls} = fakeTools({failedCamera: 'broken'});
  const result = await reviewedPhase(tools, {arm: 'different-arm', phase: 'search'});
  assert.ok(result.observation.snapshot);
  assert.deepEqual(result.observation.additional.map(x => x.camera), ['auxiliary', 'broken']);
  assert.ok(result.observation.additional[0].capture);
  assert.match(result.observation.additional[1].error, /unavailable/);
  assert.equal(calls.filter(x => x[0] === 'execute').length, 0);
});

test('stale composite falls back per camera and returns every successful capture', async () => {
  const {tools, calls} = fakeTools({snapshotFails: true, failedCamera: 'broken'});
  const result = await reviewedPhase(tools, {arm: 'different-arm', phase: 'search'});
  assert.match(result.observation.snapshotError, /Stale/);
  assert.equal(result.observation.additional.filter(x => x.capture).length, 2);
  assert.equal(result.observation.additional.filter(x => x.error).length, 1);
  assert.equal(calls.filter(x => x[0] === 'execute').length, 0);
});

test('registry failure retains the table snapshot and reports incomplete search', async () => {
  const {tools} = fakeTools();
  tools.mcp__wetrobo__robot_facts = async () => { throw new Error('registry unavailable'); };
  const result = await reviewedPhase(tools, {arm: 'different-arm', phase: 'search'});
  assert.ok(result.observation.snapshot);
  assert.match(result.observation.registryError, /registry unavailable/);
  assert.deepEqual(result.observation.additional, []);
});

test('approach captures its result once and recommends close without a lift', async () => {
  const {tools, calls} = fakeTools();
  const result = await reviewedPhase(tools, {
    arm: 'different-arm', phase: 'approach', script: '/unit/script.py', config: '/run/config.json', output: '/run/result'
  });
  assert.deepEqual(calls.map(x => x[0]), ['execute', 'snapshot']);
  assert.match(result.nextReview, /close \(no automatic lift\)/);
  assert.equal(result.before, null);
  assert.ok(result.after);
});

test('dry-run runs the planner without redundant camera captures', async () => {
  const {tools, calls} = fakeTools();
  const result = await reviewedPhase(tools, {
    arm: 'different-arm', phase: 'approach', script: '/unit/script.py', config: '/run/config.json',
    output: '/run/result', dryRun: true, captureBefore: true
  });
  assert.deepEqual(calls.map(x => x[0]), ['execute']);
  assert.match(calls[0][1].cmd, /--dry-run/);
  assert.equal(result.after, null);
});

test('camera selection and close-up regions survive before and after review', async () => {
  const {tools, calls} = fakeTools();
  const regions = {chosen: [0.2, 0.3, 0.4, 0.5]};
  await reviewedPhase(tools, {
    arm: 'different-arm', phase: 'close', script: '/unit/script.py', config: '/run/config.json',
    output: '/run/result', captureBefore: true, cameras: ['chosen'], regions
  });
  assert.deepEqual(calls.map(x => x[0]), ['snapshot', 'execute', 'snapshot']);
  assert.deepEqual(calls[0][1].cameras, ['chosen']);
  assert.deepEqual(calls[2][1].cameras, ['chosen']);
  assert.deepEqual(calls[0][1].regions, regions);
  assert.deepEqual(calls[2][1].regions, regions);
  await reviewedPhase(tools, {arm: 'different-arm', regions});
  assert.deepEqual(calls[3][1].regions, regions);
});

test('insertion and parking guidance exposes the reviews missed in the right-table run', async () => {
  const {tools}=fakeTools();
  const args={arm:'different-arm',script:'/unit/script.py',config:'/run/config.json',output:'/run/result'};
  const placed=await reviewedPhase(tools,{...args,phase:'place_tip'});
  assert.match(placed.nextReview,/check_insertion/);
  const parked=await reviewedPhase(tools,{...args,phase:'park'});
  assert.match(parked.nextReview,/native_receipts/);
});

test('lift defaults to attachment and same-place return review without a rack operation', async () => {
  for (const phase of ['lift', 'close_lift']) {
    const {tools, calls} = fakeTools();
    const result = await reviewedPhase(tools, {arm: 'different-arm', phase,
      script: '/unit/script.py', config: '/run/config.json', output: '/run/result'});
    assert.deepEqual(calls.map(x => x[0]), ['execute', 'snapshot']);
    assert.match(result.nextReview, /before\.ee_xyz_m/);
    assert.match(result.nextReview, /review table support/);
    assert.match(result.nextReview, /only when rack placement was requested/);
    assert.match(result.nextReview, /unchanged aperture alone does not establish attachment/);
  }
});

test('transfer measurement composes capture and existing CLI without a motion phase', async () => {
  const {tools, calls} = fakeTools();
  await reviewedPhase(tools, {arm:'different-arm', runner:'transfer', phase:'measure',
    script:'/unit/transfer_held_tube.py', config:'/run/current.json', output:'/run/measured',
    captureBefore:true, captureAfter:false});
  assert.deepEqual(calls.map(x => x[0]), ['snapshot','execute']);
  assert.match(calls[1][1].cmd, /--measure-only/);
  assert.doesNotMatch(calls[1][1].cmd, /--phase/);
});
