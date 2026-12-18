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

test('approach captures once and hands off displacement review without another motion', async () => {
  const {tools, calls} = fakeTools();
  const result = await reviewedPhase(tools, {
    arm: 'different-arm', phase: 'approach', script: '/unit/script.py', config: '/run/config.json', output: '/run/result'
  });
  assert.deepEqual(calls.map(x => x[0]), ['execute', 'snapshot']);
  assert.match(result.nextReview, /close or correction \(no automatic lift\)/);
  assert.match(result.nextReview, /tray\/support displacement/);
  assert.match(result.nextReview, /snagged cable/);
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
    assert.match(result.nextReview, /return_pose/);
    assert.match(result.nextReview, /full rotation/);
    assert.match(result.nextReview, /jaw_rise_m/);
    assert.match(result.nextReview, /Review support before opening/);
    assert.match(result.nextReview, /only for rack placement/);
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

test('transfer startup defaults to waiting and imaging its first handoff', async () => {
  const {tools, calls} = fakeTools();
  tools.exec_command = async args => {
    calls.push(['execute', args]);
    return {session_id: 9, output: 'carrying'};
  };
  tools.write_stdin = async args => {
    calls.push(['wait', args]);
    return {session_id: 9, output: 'Supply JSON update path after current MCP image review:'};
  };
  const result = await reviewedPhase(tools, {arm:'different-arm', runner:'transfer',
    phase:'transfer', transferMode:'table', script:'/unit/transfer_held_tube.py',
    config:'/run/current.json', output:'/run/carried'});
  assert.deepEqual(calls.map(x => x[0]), ['execute','wait','snapshot']);
  assert.equal(calls[0][1].tty, true);
  assert.equal(calls[1][1].chars, '');
  assert.equal(result.execution.session_id, 9);
  assert.ok(result.observation.snapshot);
});

test('transfer preview exits without waiting for interactive input or capturing', async () => {
  const {tools, calls} = fakeTools();
  const result = await reviewedPhase(tools, {arm:'different-arm', runner:'transfer',
    phase:'transfer', transferMode:'table', dryRun:true,
    script:'/unit/transfer_held_tube.py', config:'/run/current.json', output:'/run/plan'});
  assert.deepEqual(calls.map(x => x[0]), ['execute']);
  assert.equal(calls[0][1].tty, false);
  assert.equal(result.after, null);
});

test('named release returns failed localization with motion evidence and never retries motion', async () => {
  const {tools, calls} = fakeTools();
  tools.mcp__wetrobo__point_by_eye = async args => {
    calls.push(['point', args]);
    return receipt({ok: false, ray_gap_mm: 70.3, why: 'different objects'});
  };
  const result = await reviewedPhase(tools, {arm:'different-arm', cameras:['a','b'],
    target:'blue screw cap of the released tube', phase:'release',
    script:'/unit/script.py', config:'/run/current.json', output:'/run/released'});
  assert.deepEqual(calls.map(x => x[0]), ['execute','snapshot','point']);
  assert.equal(calls[2][1].thing, 'blue screw cap of the released tube');
  assert.deepEqual(calls[2][1].cameras, ['a','b']);
  assert.equal(JSON.parse(result.point.content[0].text).ok, false);
  assert.ok(result.after);
  assert.equal(result.execution.exit_code, 0);
  assert.match(result.nextReview, /Empty jaws do not prove supported placement/);
});

test('locator exception after release preserves evidence; explicit description wins', async () => {
  const {tools, calls} = fakeTools();
  tools.mcp__wetrobo__point_by_eye = async args => {
    assert.equal(args.thing, 'visible capped end');
    calls.push(['point']);
    throw new Error('locator unavailable');
  };
  const result = await reviewedPhase(tools, {arm:'different-arm', phase:'release',
    target:'tube', pointByEye:{thing:'visible capped end'}, script:'/unit/script.py',
    config:'/run/current.json', output:'/run/released'});
  assert.ok(result.point.isError);
  assert.match(result.point.content[0].text, /locator unavailable/);
  assert.ok(result.after);
  assert.equal(result.execution.exit_code, 0);
  assert.equal(calls.filter(x => x[0] === 'execute').length, 1);
});

test('named release preview does not query a post-release location', async () => {
  const {tools, calls} = fakeTools();
  await reviewedPhase(tools, {arm:'different-arm', phase:'release', target:'tube',
    dryRun:true, script:'/unit/script.py', config:'/run/current.json', output:'/run/preview'});
  assert.deepEqual(calls.map(x => x[0]), ['execute']);
});

test('transfer measurement uses its saved capture by default; extra overview remains optional', async () => {
  const args = {arm:'different-arm', runner:'transfer', phase:'measure',
    script:'/unit/transfer_held_tube.py', config:'/run/current.json', output:'/run/measured'};
  const {tools, calls} = fakeTools();
  const result = await reviewedPhase(tools, args);
  assert.deepEqual(calls.map(x => x[0]), ['execute']);
  assert.equal(result.after, null);
  assert.equal(result.measurementReport, '/run/measured/measurements.json');
  await reviewedPhase(tools, {...args, captureAfter:true});
  assert.deepEqual(calls.map(x => x[0]), ['execute','execute','snapshot']);
});

test('saved measurement phases return their evidence without replacing it with later pixels', async () => {
  for (const phase of ['measure', 'plane_correspondence', 'plane_points', 'free_holes', 'reviewed_points']) {
    const {tools, calls} = fakeTools();
    const args = {arm:'different-arm', phase, script:'/unit/script.py',
      config:'/run/current.json', output:'/run/measured'};
    const result = await reviewedPhase(tools, args);
    assert.deepEqual(calls.map(x => x[0]), ['execute']);
    assert.equal(result.measurementReport, '/run/measured/report.json');
    assert.equal(result.after, null);
    assert.match(result.nextReview, /source and marked images/);
    await reviewedPhase(tools, {...args, captureAfter:true});
    assert.deepEqual(calls.map(x => x[0]), ['execute','execute','snapshot']);
  }
});

test('read-only preview composes camera evidence without motion-only CLI flags', async () => {
  const {tools, calls} = fakeTools();
  await reviewedPhase(tools, {arm:'different-arm', phase:'preview', runner:'preview',
    script:'/unit/plan.py', config:'/run/current.json', output:'/run/plan.json'});
  assert.deepEqual(calls.map(x => x[0]), ['execute','snapshot']);
  assert.doesNotMatch(calls[0][1].cmd, /--phase|--dry-run/);
});

test('failed measurement retains a diagnostic snapshot without rerunning the reader', async () => {
  const {tools, calls} = fakeTools();
  tools.exec_command = async args => {
    calls.push(['execute', args]);
    return {exit_code:1, output:'camera read failed'};
  };
  const result = await reviewedPhase(tools, {arm:'different-arm', phase:'plane_points',
    script:'/unit/script.py', config:'/run/current.json', output:'/run/failed'});
  assert.deepEqual(calls.map(x => x[0]), ['execute','snapshot']);
  assert.equal(result.execution.exit_code, 1);
  assert.ok(result.after);
});
