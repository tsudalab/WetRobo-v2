// One axial probe with before, in-motion and settled MCP views. Use with
// reviewed_phase.js. find_api found the lifted review but no mid-pull images.
// Pass timing and camera names from the run. Review actual frame times and
// depicted poses against the stream log, since a fixed view can lag the wrist.
async function pullViews(tools, args, show) {
  const launch = await reviewedPhase(tools, {...args, phase:'probe',
    captureBefore:true, interactive:true});
  const exec = launch.execution;
  const quote = x => "'" + x.replaceAll("'", "'\\''") + "'";
  async function keep(label, observation) {
    const d = receiptData(observation?.snapshot || {});
    if (d.snapshot) await tools.exec_command({cmd:'cp ' + quote(d.snapshot.source) +
      ' ' + quote(args.output + '/' + label + '.json')});
    await show(label, d);
  }
  if (exec.session_id) {
    await new Promise(resolve => setTimeout(resolve, args.delayMs));
    await keep('during', await reviewedObservation(tools,args));
  }
  let r=exec, log=r.output;
  while (r.session_id) {
    r = await tools.write_stdin({session_id:r.session_id,chars:'',yield_time_ms:1000});
    log += r.output;
  }
  await keep('before',launch.before);
  await keep('after',await reviewedObservation(tools,args));
  return {log,exit:r.exit_code};
}
