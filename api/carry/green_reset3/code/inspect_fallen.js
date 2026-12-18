// Compose fresh fallen-object imagery and its operator-facing lab record.
// Search 2026-12-11 find_api calls=[look,report_fallen] returned no existing composition.
// Caller supplies the visually reviewed object/location; this does not infer success.
async function inspectAndReportFallen(tools, view, report) {
 const picture=await tools.mcp__wetrobo__look(view);
 const receipt=await tools.mcp__wetrobo__report_fallen(report);
 return {picture,receipt};
}
