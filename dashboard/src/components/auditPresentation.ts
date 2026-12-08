/** Display-only classification; do not change retention or recording. Unknown events remain visible. */
const routine = new Set(["slot request randomly selected","platform login security viewed"]);
export function isRoutineAudit(action:string):boolean {return routine.has(action.trim().toLowerCase().replace(/[_-]+/g," ").replace(/\s+/g," "));}
