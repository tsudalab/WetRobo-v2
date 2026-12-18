// Fresh detail plus two-camera point, using public perception tools.
// find_api calls=[look,point_by_eye] found no composition 2026-12-11.
// Returns evidence for review; no movement or success inference.
async function inspectPoint(tools,view,point) {
 const picture=await tools.mcp__wetrobo__look(view);
 const measurement=await tools.mcp__wetrobo__point_by_eye(point);
 return {picture,measurement};
}
