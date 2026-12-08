import { useLayoutEffect, useRef } from 'react';

const duration=1250, stagger=120;
const glyphs=Array.from({length:10},(_,i)=>i.toLocaleString(undefined,{useGrouping:false}));
function RollingDigit({digit,direction,delay}:{digit:number;direction:number;delay:number}) {
  const node=useRef<HTMLSpanElement>(null);
  const target=useRef<number|null>(null);
  const position=useRef(0);
  const running=useRef<{animation:Animation;sequence:number[];reverse:boolean}|null>(null);
  const finish=()=>{
    const r=running.current;
    if(r){r.animation.cancel();running.current=null;}
    if(node.current&&target.current!==null)node.current.textContent=glyphs[target.current];
    position.current=target.current??0;
  };
  useLayoutEffect(()=>{
    const el=node.current;if(!el||target.current===digit)return;
    if(running.current){
      const r=running.current;
      const progress=r.animation.effect?.getComputedTiming().progress??0;
      const step=Math.round(progress*(r.sequence.length-1));
      position.current=r.sequence[r.reverse?r.sequence.length-1-step:step]??position.current;
      r.animation.cancel();running.current=null;
    }
    target.current=digit;
    const start=position.current;
    if(start===digit||window.matchMedia('(prefers-reduced-motion: reduce)').matches||typeof el.animate!=='function'){finish();return;}
    const sequence=[start];
    while(sequence[sequence.length-1]!==digit&&sequence.length<10)sequence.push((sequence[sequence.length-1]+direction+10)%10);
    const reverse=direction<0;
    if(reverse)sequence.reverse();
    el.replaceChildren();
    const strip=document.createElement('span');strip.className='nv-digit-strip';
    for(const n of sequence){const line=document.createElement('span');line.className='nv-digit-line';line.textContent=glyphs[n];strip.append(line);}
    el.append(strip);
    const distance=-(sequence.length-1)*100/sequence.length;
    const animation=strip.animate([{transform:`translateY(${reverse?distance:0}%)`},{transform:`translateY(${reverse?0:distance}%)`}],{duration,delay,easing:'cubic-bezier(.22,1,.36,1)',fill:'both'});
    running.current={animation,sequence,reverse};
    animation.onfinish=()=>{if(running.current?.animation===animation)finish();};
  });
  useLayoutEffect(()=>{
    const media=window.matchMedia('(prefers-reduced-motion: reduce)');
    const change=()=>{if(media.matches)finish();};
    media.addEventListener('change',change);
    return()=>{media.removeEventListener('change',change);running.current?.animation.cancel();running.current=null;target.current=null;position.current=0;};
  },[]);
  return <span className="nv-digit-window" ref={node} aria-hidden="true"/>;
}
/** Presentational only. Actual metrics, precision and editable values remain untouched. */
export default function AnimatedValue({value,decimals=0,group=false,suffix=''}:{value:number|null|undefined;decimals?:number;group?:boolean;suffix?:string}){
  const previous=useRef(0);
  const direction=value!=null&&value<previous.current?-1:1;
  useLayoutEffect(()=>{if(value!=null&&Number.isFinite(value))previous.current=value;},[value]);
  if(value==null||!Number.isFinite(value))return <span aria-label="Value unavailable">...</span>;
  const formatted=value.toLocaleString(undefined,{minimumFractionDigits:decimals,maximumFractionDigits:decimals,useGrouping:group});
  const chars=Array.from(formatted);let rank=chars.filter(c=>glyphs.includes(c)).length;
  return <span className="nv-number" aria-label={formatted+suffix}><span className="nv-sr-only">{formatted+suffix}</span><span className="nv-number-visual" aria-hidden="true">{chars.map((c,i)=>{const digit=glyphs.indexOf(c);if(digit<0)return <span key={`punct-${i}`} className="nv-digit-punctuation">{c}</span>;const digitRank=--rank;return <RollingDigit key={`digit-${digitRank}`} digit={digit} direction={direction} delay={digitRank*stagger}/>;})}{suffix}</span></span>;
}
