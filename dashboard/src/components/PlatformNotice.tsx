import { useEffect, useState } from "react";
import { api } from "../services/api";
type Notice={title:string;message:string;starts_at:string;ends_at:string};
export default function PlatformNotice({streamerId}:{streamerId:number}){
  const [notice,setNotice]=useState<Notice|null>(null);
  useEffect(()=>{let live=true;setNotice(null);const refresh=()=>{api.get("/auth/notice").then(r=>{if(live)setNotice(r.data.notice);}).catch(()=>{if(live)setNotice(null);});};refresh();const timer=window.setInterval(refresh,60000);return()=>{live=false;window.clearInterval(timer);};},[streamerId]);
  if(!notice)return null;
  return <div className="content-card" role="status" style={{marginBottom:16,borderLeft:"3px solid var(--border)"}}><strong>{notice.title}</strong><p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{notice.message}</p></div>;
}
