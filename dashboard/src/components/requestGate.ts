/** One current read per scope. Explicit refresh supersedes a background read. */
export function createRequestGate() {
  let enabled = false;
  let current: AbortController | null = null;
  return {
    activate() { enabled = true; },
    deactivate() { enabled = false; const old = current; current = null; old?.abort(); },
    begin(background = false) {
      if (!enabled || (background && current)) return null;
      const old = current;
      const controller = new AbortController();
      current = controller;
      old?.abort();
      return {
        signal: controller.signal,
        isCurrent: () => enabled && current === controller,
        finish: () => { if (current === controller) current = null; },
      };
    },
  };
}
