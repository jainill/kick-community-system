import { createContext, useContext } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { parseDashboardRoute, routePath } from "./dashboardRoutes";

export const ApprovedPathContext = createContext<string | null>(null);

/** Keep navigation on the same component tree; only the URL-backed tab changes. */
export function useDashboardTab<T extends string>(dimension: string, fallback: T, toRoute: (value:T)=>string = value=>value, fromRoute: (value:string)=>T = value=>value as T): [T,(value:T)=>void] {
  const location=useLocation(), navigate=useNavigate();
  const approved=useContext(ApprovedPathContext);
  const route=parseDashboardRoute(location.pathname);
  const value=parseDashboardRoute(approved??location.pathname)?.values[dimension];
  return [value===undefined?fallback:fromRoute(value), next=>{
    if (!route || !(dimension in route.values)) return;
    const path=routePath(route.definition.mode,route.definition.page,{...route.values,[dimension]:toRoute(next)});
    if (path!==location.pathname) void navigate({pathname:path,search:location.search,hash:location.hash});
  }];
}
