import { useLayoutEffect, useMemo } from "react";
import { createRequestGate } from "./requestGate";

export function useRequestGate(scope: string | number) {
  // A different scope has a different gate; late actions cannot reopen an old one.
  const gate = useMemo(() => createRequestGate(), [scope]);
  useLayoutEffect(() => {
    gate.activate();
    return () => gate.deactivate();
  }, [gate]);
  return gate;
}
