/** Promise-based application dialogs. Cancellation never executes the requested action. */
type Choice = { label: string; value: string; destructive?: boolean };
let active = false;
function openDialog(title: string, message: string, choices: Choice[], initial?: string, slot?: {name:string; username:string; count:number}): Promise<string | null> {
  if (active) return Promise.resolve(null);
  active = true;
  return new Promise(resolve => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialog = document.createElement('dialog');
    dialog.className = 'nv-dialog';
    dialog.setAttribute('aria-labelledby','nv-dialog-title');
    dialog.setAttribute('aria-describedby','nv-dialog-description');
    const heading = document.createElement('h2'); heading.id='nv-dialog-title'; heading.textContent=title;
    const body = document.createElement('div'); body.id='nv-dialog-description';
    if(slot){dialog.classList.add('nv-selected-slot');for(const [label,value,cls] of [['Slot name',slot.name,'nv-slot-name'],['Requested by',`@${slot.username}`,'nv-slot-user']]){const field=document.createElement('div');field.className='nv-slot-field';const caption=document.createElement('small');caption.textContent=label;const text=document.createElement('strong');text.className=cls;text.textContent=value;field.append(caption,text);body.append(field);}const note=document.createElement('p');note.textContent=`Chosen from ${slot.count} requests.`;body.append(note);}else{const paragraph=document.createElement('p');paragraph.textContent=message;body.append(paragraph);}
    const form = document.createElement('form'); form.method='dialog';
    let input: HTMLInputElement | undefined;
    if(initial !== undefined){input=document.createElement('input');input.type='text';input.value=initial;input.setAttribute('aria-label','Response');form.append(input);}
    const actions=document.createElement('div');actions.className='nv-dialog-actions';
    let result:string|null=null;
    let settled=false;
    const finish=(value:string|null)=>{if(settled)return;settled=true;result=value;dialog.classList.add("nv-closing");dialog.querySelectorAll("button,input").forEach(el=>{(el as HTMLButtonElement|HTMLInputElement).disabled=true;});window.setTimeout(()=>{if(dialog.open)dialog.close();},window.matchMedia("(prefers-reduced-motion: reduce)").matches?0:250);};
    const cancel=document.createElement('button');cancel.type='button';cancel.className='nv-neutral-button';cancel.textContent=(choices.length===1&&choices[0].value==='ok')||title==='Selected slot'?'Dismiss':'Cancel';cancel.onclick=()=>finish(null);actions.append(cancel);
    for(const choice of choices){const b=document.createElement('button');b.type='button';b.className=choice.destructive?'danger-button':'action-button';b.textContent=choice.label;b.onclick=()=>finish(input?input.value:choice.value);actions.append(b);}
    form.onsubmit=e=>{e.preventDefault();if(input)finish(input.value);};
    form.append(actions);dialog.append(heading,body,form);
    dialog.addEventListener('cancel',e=>{e.preventDefault();finish(null);});
    dialog.addEventListener('close',()=>{dialog.remove();active=false;try{if(previous?.isConnected)previous.focus();}finally{resolve(result);}}, {once:true});
    document.body.append(dialog);
    try{dialog.showModal();(input||cancel).focus();}catch{dialog.remove();active=false;resolve(null);}
  });
}
export async function uiConfirm(message: string):Promise<boolean>{return (await openDialog('Confirm action',message,[{label:'Confirm',value:'yes',destructive:/delete|remove|clear|suspend|disconnect|reset|revoke|end this|refund/i.test(message)}]))==='yes';}
export async function uiPrompt(message:string,initial=''):Promise<string|null>{return openDialog('Enter information',message,[{label:'Continue',value:'ok'}],initial);}
export async function uiAlert(message:string):Promise<void>{await openDialog('StreamVolt notice',message,[{label:'OK',value:'ok'}]);}
export async function uiSlotChoice(slot:{name:string;username:string;count:number},allowActions=true):Promise<'complete'|'remove'|null>{const result=await openDialog('Selected slot','',allowActions?[{label:'Remove & Complete',value:'complete'},{label:'Remove',value:'remove',destructive:true}]:[],undefined,slot);return result==='complete'||result==='remove'?result:null;}

/** Dedicated destructive confirmation: the password is never shown as plain text. */
export function uiStreamerDeletion(
  name: string, slug: string, counts: Record<string, number>, total: number
): Promise<{confirmation: string; password: string} | null> {
  if (active) return Promise.resolve(null);
  active = true;
  return new Promise(resolve => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialog = document.createElement("dialog");
    dialog.className = "nv-dialog";
    dialog.setAttribute("aria-label", "Permanently delete streamer");
    const title = document.createElement("h2");
    title.textContent = "Permanently delete streamer";
    const notice = document.createElement("p");
    notice.textContent = `Delete ${name} (${slug}) and ${total} database records, including accounts, integrations, and history? This cannot be undone. Other streamers and platform accounts are preserved. Existing backups and external Kick/Discord records are not erased.`;
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "View affected records";
    details.append(summary);
    const list = document.createElement("ul");
    for (const [table, count] of Object.entries(counts)) {
      if (!count) continue;
      const item = document.createElement("li");
      item.textContent = `${table.replace(/_/g, " ")}: ${count}`;
      list.append(item);
    }
    details.append(list);
    const form = document.createElement("form");
    const confirmationLabel = document.createElement("label");
    confirmationLabel.textContent = `Type the streamer slug: ${slug}`;
    const confirmation = document.createElement("input");
    confirmation.required = true; confirmation.autocomplete = "off";
    confirmation.maxLength = 100;
    confirmationLabel.append(confirmation);
    const passwordLabel = document.createElement("label");
    passwordLabel.textContent = "Your Platform Owner password";
    const password = document.createElement("input");
    password.type = "password"; password.required = true;
    password.autocomplete = "current-password"; password.maxLength = 256;
    passwordLabel.append(password);
    const actions = document.createElement("div"); actions.className = "nv-dialog-actions";
    const cancel = document.createElement("button"); cancel.type = "button";
    cancel.className = "nv-neutral-button"; cancel.textContent = "Cancel";
    const remove = document.createElement("button"); remove.type = "submit";
    remove.className = "danger-button"; remove.textContent = "Delete permanently";
    const sync = () => { remove.disabled = confirmation.value !== slug || !password.value; };
    confirmation.oninput = sync; password.oninput = sync; sync();
    let result: {confirmation: string; password: string} | null = null;
    cancel.onclick = () => dialog.close();
    form.onsubmit = event => {
      event.preventDefault();
      if (remove.disabled) return;
      result = {confirmation: confirmation.value, password: password.value};
      dialog.close();
    };
    actions.append(cancel, remove); form.append(confirmationLabel, passwordLabel, actions);
    dialog.append(title, notice, details, form);
    dialog.addEventListener("close", () => {
      password.value = ""; dialog.remove(); active = false;
      if (previous?.isConnected) previous.focus();
      resolve(result);
    }, {once: true});
    document.body.append(dialog);
    try { dialog.showModal(); cancel.focus(); }
    catch { dialog.remove(); active = false; resolve(null); }
  });
}
