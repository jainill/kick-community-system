import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import PublicSite from "./components/PublicSite";
import NotFoundPage from "./components/NotFoundPage";
import { resolveSiteSurface } from "./services/dashboardRoutes";
import { BrowserRouter, useLocation } from "react-router-dom";

function SiteRouter(){
  const {pathname,search}=useLocation();
  const surface=resolveSiteSurface(pathname,search,import.meta.env.VITE_KCMS_SURFACE);
  if(surface==="dashboard") return <App/>;
  if(surface==="public") return <PublicSite/>;
  return <NotFoundPage/>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter><SiteRouter /></BrowserRouter>
  </React.StrictMode>
);
