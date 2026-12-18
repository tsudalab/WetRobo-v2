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

async function reviewedPoint(tools, args, phase) {
  // A named release includes its resting-location lookup. It is evidence,
  // never a support verdict, a motion retry, or a condition for dispatch.
  const request = args.pointByEye || (phase === 'release' && args.target ? {thing: args.target} : null);
  if (!request || args.dryRun) return null;
  try {
    return await tools.mcp__wetrobo__point_by_eye({arm: args.arm, cameras: args.cameras, ...request});
  } catch (error) {
    // The release has already happened: retain its receipt and pictures even
    // when the independent locator is unavailable.
    return {isError: true, content: [{type: 'text', text: JSON.stringify({
      ok: false, why: String(error), thing: request.thing, hardware_motion: false
    })}]};
  }
}

async function reviewedPhase(tools, args) {
  // Reuse audit 2026-12-10: find_api found this existing phase wrapper.
  // Optional close-up uses the public look tool before the existing runner.
  const closeup = args.lookBefore ? await tools.mcp__wetrobo__look(args.lookBefore) : null;
  // Reuse audit 2026-12-10: find_api(calls=['right_capped_tube.py',
  // 'point_by_eye']) found no composition. Optional named-point measurement
  // follows the phase; observe resumes a completed motion without replaying it.
  // Reuse audit 2026-12-07: find_api(calls=['unit_result','right_capped_tube'])
  // found no composition. Record only a caller's already-reviewed preceding
  // step; never infer a unit verdict from command completion or predeclare one.
  const unitResult = args.reviewedUnitResult ?
    await tools.mcp__wetrobo__unit_result(args.reviewedUnitResult) : null;
  if (unitResult && !args.phase) return {unitResult, evidence: args.evidence};
  if (args.reviewedEvent) {
    const event = await tools.mcp__wetrobo__mark_event(args.reviewedEvent);
    if (!args.phase) return {event, evidence: args.evidence};
  }
  const phase = args.phase || 'observe';
  if (phase === 'observe' || phase === 'search') {
    return {closeup, observation: await reviewedObservation(tools, args, phase === 'search'),
      point: await reviewedPoint(tools, args, phase),
      hardware_motion: false, target: args.target || null,
      readinessNote: 'Read acquire_arm.not_ready_here for the phase being used. Missing torque_model.firm_rise_Nm leaves the hub native defaults active: retain them and report that fallback. Commissioning write access is not itself a prerequisite for this unit. Diagnose actual runtime refusals and observed obstruction; do not change guards or infer support from load alone.',
      nextReview: args.target ?
        'Identify the named target in the original table images, including clipped edges, support and neighboring objects. If coverage is insufficient, call phase: search to include the remaining cameras. Extra views do not become calibrated. Decide the measurement or relocation approach before leasing; this receipt does not classify visibility or refuse motion.' : null};
  }
  const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";
  // The reviewed preceding observation already supplies before evidence.
  // Explicit captureBefore is available for a separate newly started phase.
  const before = args.captureBefore && !args.dryRun ? await reviewedObservation(tools, args) : null;
  // transfer_held_tube.py composes the held-tube phases and has interactive
  // image handoffs. Reuse this observation wrapper, not a second capture loop.
  // Read-only planners share the same post-run observation without phase flags.
  // find_api 2026-12-10 found no paired-cap-preview/camera composition.
  const phaseArgs = args.runner === 'preview' ? [] : args.runner === 'transfer' ?
    (phase === 'measure' ? ['--measure-only'] : (args.transferMode === 'table' ? ['--table'] : [])) : ['--phase', phase];
  const cmd = ['python', args.script, '--config', args.config, ...phaseArgs,
    '--output', args.output, ...(args.dryRun ? ['--dry-run'] : [])].map(quote).join(' ');
  const transferReview = args.runner === 'transfer' && phase !== 'measure' && !args.dryRun;
  let execution = await tools.exec_command({cmd, tty: transferReview || !!args.interactive, yield_time_ms: 1000, max_output_tokens: 2000});
  if (transferReview) return {unitResult, before,
    ...await transferReviewObservation(tools, args, execution),
    nextReview: 'Review the returned pictures, then use continueTransferReview with a saved review path.'};
  if (args.interactive) return {unitResult, before, execution, nextReview: 'Continue the returned session at its named image handoffs.'};
  const chunks = [execution.output];
  while (execution.session_id && execution.exit_code === undefined) {
    execution = await tools.write_stdin({session_id: execution.session_id,
      chars: '', yield_time_ms: 1000, max_output_tokens: 2000});
    chunks.push(execution.output);
  }
  // These readers already save their source/marked images. A later snapshot
  // adds latency and cannot be used as the pixels behind their measurements.
  // Keep an outcome snapshot for failed readers and for every motion phase.
  const savedMeasurement = (args.runner === 'transfer' && phase === 'measure') ||
    (!args.runner && ['measure', 'plane_correspondence', 'plane_points', 'free_holes', 'reviewed_points'].includes(phase));
  const captureAfter = args.captureAfter ?? !(savedMeasurement && execution.exit_code === 0);
  const observation = args.dryRun || !captureAfter ? null : await reviewedObservation(tools, args);
  const after = observation?.snapshot || null;
  const detail = args.lookAfter && !args.dryRun ? await tools.mcp__wetrobo__look(args.lookAfter) : null;
  const nextApi = args.nextApiQuery ? await tools.mcp__wetrobo__find_api({query: args.nextApiQuery, limit: 5}) : null;
  const point = await reviewedPoint(tools, args, phase);
  return {unitResult, before, closeup, detail, execution: {exit_code: execution.exit_code, output: chunks.join('')},
    after, observation, nextApi, point,
    measurementReport: savedMeasurement ? `${args.output}/${args.runner === 'transfer' ? 'measurements.json' : 'report.json'}` : null,
    nextReview: savedMeasurement ? 'Review the source and marked images linked by measurementReport; later snapshot pixels are not the measured pixels. captureAfter: true adds an optional overview.' :
      phase === 'approach' ? 'Review opposing target contact surfaces, tray/support displacement and the hanging cable in the returned views; choose close or correction (no automatic lift). If the scene moved, identify and relieve the contact and remeasure the target; returning the hand to its old endpoint does not restore a displaced support or free a snagged cable.' :
      phase === 'close' ? 'Review actual contact and existing rack support before choosing release or lift.' :
      phase === 'seat' ? 'Default seat measures the current tip and translates without reorientation. Review actual support, then release or correct from fresh tip/hole measurements; tracking/retry is opt-in.' :
      phase === 'place_tip' ? 'Use check_insertion with fresh tube-axis and hole measurements; rim contact is not seating. Then choose release or correction.' :
      ['lift', 'close_lift'].includes(phase) ? 'Review actual attachment, jaw_rise_m (not flange rise) and hold_elapsed_s. return_pose contains the measured pre-lift position AND full rotation for a same-place move; retain the first supported pose across correction lifts. Review support before opening. Measure a rack hole only for rack placement; unchanged aperture alone does not establish attachment.' :
      phase === 'right' ? 'Review actual attachment and body direction. For requested rack placement, measure the current tube tip and destination hole before seat; unchanged aperture does not establish rigid attachment.' :
      phase === 'release' ? 'Locate the released object in the fixed views and review the returned point before switching objects. Empty jaws do not prove supported placement. If unseen, follow the last sighting and retreat evidence; absence of a detection does not prove an off-table fall. Supply target for the automatic named-point lookup, or pointByEye for an explicit description.' :
      phase === 'park' ? 'Read execution_summary.native_receipts for reached and residual, then review the folded image before releasing the lease.' : null};
}

async function continueTransferReview(tools, args) {
  // Resume the existing transfer at an agent-reviewed handoff, then capture
  // only when the next review prompt or process exit is returned.
  const execution = await tools.write_stdin({session_id: args.sessionId,
    chars: args.reviewPath + '\n', yield_time_ms: 1000, max_output_tokens: 1500});
  return transferReviewObservation(tools, args, execution);
}

async function transferReviewObservation(tools, args, execution) {
  // Startup and continuation both capture at a handoff or exit, never while
  // the preceding action is still running. Failed processes are not replayed.
  let output = execution.output;
  while (execution.session_id && execution.exit_code === undefined &&
         !output.includes('Supply JSON update path')) {
    execution = await tools.write_stdin({session_id: execution.session_id,
      chars: '', yield_time_ms: 10000, max_output_tokens: 1500});
    output += execution.output;
  }
  return {execution: {...execution, output},
    observation: await reviewedObservation(tools, args)};
}

async function continueInteractiveReview(tools, args) {
  // Reuse the existing observation handoff for a lower unit's review callback.
  // A pending prompt never grants its own review; caller supplies input after images.
  let execution = await tools.write_stdin({session_id: args.sessionId,
    chars: args.input || '', yield_time_ms: 1000, max_output_tokens: 1800});
  let output = execution.output;
  while (execution.session_id && execution.exit_code === undefined && !output.includes('REVIEW ')) {
    execution = await tools.write_stdin({session_id: execution.session_id,
      chars: '', yield_time_ms: 1000, max_output_tokens: 1800});
    output += execution.output;
  }
  return {execution: {...execution, output}, observation: await reviewedObservation(tools,args)};
}
if (typeof module !== 'undefined') module.exports = {reviewedPhase, reviewedObservation, continueTransferReview, continueInteractiveReview};
