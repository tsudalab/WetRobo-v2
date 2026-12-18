// Compose MCP snapshots with the existing Python righting phase. Tool-host entry.
// Reuse audit: find_api(calls=['snapshot_all']) found no matching composition;
// move_reviewed.py uses the same hub snapshots but shell publication is read-only.
// Invoke in a tool host as reviewedPhase(tools, {script, config, phase, output, arm}).
// No phase means observe the selected table, including for a named target.
// Explicit search expands coverage when the target is missing from those views.
// Reuse audit 2026-12-02: extends this unit's snapshot/phase composition; all
// capture and motion work still belongs to the hub and right_capped_tube.py.
function receiptData(receipt) {
  if (receipt.structuredContent) return receipt.structuredContent;
  for (const item of receipt.content || []) {
    if (item.type === 'text') {
      try { return JSON.parse(item.text); } catch (_) { /* retain original */ }
    }
  }
  return {};
}

async function captureEach(tools, cameras) {
  return Promise.all(cameras.map(async camera => {
    try {
      const capture = await tools.mcp__wetrobo__capture({camera, include_image: true});
      return {camera, capture};
    } catch (error) {
      return {camera, error: String(error)};
    }
  }));
}

async function reviewedObservation(tools, args, searchAll = false) {
  const request = {arm: args.arm, include_image: true};
  if (args.cameras) request.cameras = args.cameras;
  if (args.regions) request.regions = args.regions;
  let snapshot = null, snapshotError = null, registryError = null;
  try {
    snapshot = await tools.mcp__wetrobo__snapshot_all(request);
    if (snapshot.isError) snapshotError = 'Snapshot returned an error receipt; see snapshot.';
  }
  catch (error) { snapshotError = String(error); }
  let additional = [];
  if (searchAll || snapshotError) {
    let cameras = args.cameras;
    if (searchAll || !cameras) {
      try {
        const facts = receiptData(await tools.mcp__wetrobo__robot_facts({}));
        cameras = (facts.cameras || []).map(camera => camera.name);
      } catch (error) { registryError = String(error); }
    }
    const captured = new Set((receiptData(snapshot || {}).frames || []).map(frame => frame.camera));
    additional = await captureEach(tools, [...new Set(cameras || [])].filter(camera => !captured.has(camera)));
  }
  return {snapshot, snapshotError, registryError, additional,
    note: 'Review originals and camera coverage. Unseen is not evidence of off-table absence.'};
}

async function reviewedPhase(tools, args) {
  if (args.reviewedEvent) {
    const event = await tools.mcp__wetrobo__mark_event(args.reviewedEvent);
    if (!args.phase) return {event, evidence: args.evidence};
  }
  const phase = args.phase || 'observe';
  if (phase === 'observe' || phase === 'search') {
    return {observation: await reviewedObservation(tools, args, phase === 'search'),
      hardware_motion: false, target: args.target || null,
      nextReview: args.target ?
        'Identify the named target in the original table images, including clipped edges, support and neighboring objects. If coverage is insufficient, call phase: search to include the remaining cameras. Extra views do not become calibrated. Decide the measurement or relocation approach before leasing; this receipt does not classify visibility or refuse motion.' : null};
  }
  const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";
  // The reviewed preceding observation already supplies before evidence.
  // Explicit captureBefore is available for a separate newly started phase.
  const before = args.captureBefore && !args.dryRun ? await reviewedObservation(tools, args) : null;
  const cmd = ['python', args.script, '--config', args.config, '--phase', phase,
    '--output', args.output, ...(args.dryRun ? ['--dry-run'] : [])].map(quote).join(' ');
  let execution = await tools.exec_command({cmd, yield_time_ms: 1000, max_output_tokens: 2000});
  const chunks = [execution.output];
  while (execution.session_id && execution.exit_code === undefined) {
    execution = await tools.write_stdin({session_id: execution.session_id,
      chars: '', yield_time_ms: 1000, max_output_tokens: 2000});
    chunks.push(execution.output);
  }
  const observation = args.dryRun ? null : await reviewedObservation(tools, args);
  const after = observation?.snapshot || null;
  const nextApi = args.nextApiQuery ? await tools.mcp__wetrobo__find_api({query: args.nextApiQuery, limit: 5}) : null;
  return {before, execution: {exit_code: execution.exit_code, output: chunks.join('')},
    after, observation, nextApi,
    nextReview: phase === 'approach' ? 'Inspect pads, then use close (no automatic lift).' :
      phase === 'close' ? 'Review actual contact and existing rack support before choosing release or lift.' :
      phase === 'seat' ? 'Default seat measures the current tip and translates without reorientation. Review actual support, then release or correct from fresh tip/hole measurements; tracking/retry is opt-in.' :
      phase === 'place_tip' ? 'Use check_insertion with fresh tube-axis and hole measurements; rim contact is not seating. Then choose release or correction.' :
      ['right', 'lift', 'close_lift'].includes(phase) ? 'Measure the actual tube tip and current free hole for seat at the current orientation; unchanged aperture does not establish rigid attachment. Righting is optional, not a routine return step.' :
      phase === 'park' ? 'Read execution_summary.native_receipts for reached and residual, then review the folded image before releasing the lease.' : null};
}

if (typeof module !== 'undefined') module.exports = {reviewedPhase, reviewedObservation};
