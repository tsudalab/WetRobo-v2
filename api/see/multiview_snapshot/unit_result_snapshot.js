/* Record a unit's measured outcome, then obtain fresh bench evidence through MCP.
 * find_api(calls=[unit_result,snapshot_all]) had no composition on 2026-12-08.
 * Uses injected public tools so host-side image publication remains available.
 */
(async function unitResultSnapshot(tools, result, snapshot) {
  const unit = result ? await tools.mcp__wetrobo__unit_result(result) : null;
  const views = await tools.mcp__wetrobo__snapshot_all(snapshot);
  return {unit, views};
})
