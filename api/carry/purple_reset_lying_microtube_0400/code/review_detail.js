// Compose existing reviewedPhase with a current enlarged camera view.
// Reuse search 2026-12-11 calls=[look,reviewedPhase] returned no composition.
// Tool host supplies imported reviewedPhase; camera, region and run paths vary.
async function reviewedDetail(tools, reviewedPhase, args) {
  const phase = await reviewedPhase(tools,args);
  const detail = args.detail ? await tools.mcp__wetrobo__look(args.detail) : null;
  return {phase,detail};
}
if(typeof module!=='undefined') module.exports={reviewedDetail};
