/** Literal draft preview: deliberately does not invent runtime substitutions or send messages. */
export default function MessagePreview({message,fallback,label='Draft preview'}:{message:string;fallback?:string;label?:string}){
 return <div className="nv-message-preview"><small>{label} · unsaved</small><div>{message.trim()||fallback||'No message configured.'}</div><small>Variables are resolved by the existing delivery service.</small></div>;
}
