import { metadata } from "./services/siteSeo";
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import PublicSite from "./components/PublicSite";
import NotFoundPage from "./components/NotFoundPage";
import { publicShopDestination, resolveSiteSurface } from "./services/dashboardRoutes";
import { BrowserRouter, useLocation } from "react-router-dom";

function syncMetadata(path: string) {
  // The HTML template is built exclusively from the allowlisted constants above.
  const fragment = document.createElement('template')
  fragment.innerHTML = metadata(path)
  document.head.querySelectorAll('[data-sv-seo],title,meta[name="robots"]').forEach(node => node.remove())
  document.head.append(fragment.content)
}

function ShopRedirect({ destination }: { destination: string }) {
  React.useEffect(() => {
    // A document navigation lets Nginx/Vite serve the existing backend HTML.
    window.location.replace(destination);
  }, [destination]);
  return <p><a href={destination}>Open Points Shop</a></p>;
}

function SiteRouter(){
  const {pathname,search}=useLocation();
  const surface=resolveSiteSurface(pathname,search,import.meta.env.VITE_KCMS_SURFACE);
  React.useLayoutEffect(() => {
    syncMetadata(surface === "public" ? pathname.replace(/\/$/, "") || "/" : "");
  }, [pathname, surface]);
  if(surface==="dashboard") return <App/>;
  if(surface==="public") return <PublicSite/>;
  if(surface==="shop") return <ShopRedirect destination={publicShopDestination(pathname)!}/>;
  return <NotFoundPage/>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter><SiteRouter /></BrowserRouter>
  </React.StrictMode>
);
