import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import PublicSite from "./components/PublicSite";
import { BrowserRouter, useLocation } from "react-router-dom";

function SiteRouter(){
  const {pathname,search}=useLocation();
  const query=new URLSearchParams(search);
  const surface=import.meta.env.VITE_KCMS_SURFACE;
  const publicRoute=["/","/features","/privacy","/terms"].includes(pathname.replace(/\/$/, "")||"/");
  if(surface==="platform"||surface==="streamer"||query.has("kcms-overlay")||query.has("overlay")) return <App/>;
  return publicRoute ? <PublicSite/> : <App/>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter><SiteRouter /></BrowserRouter>
  </React.StrictMode>
);
