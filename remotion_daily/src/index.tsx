import React from 'react';
import {Composition, registerRoot, AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Sequence, Easing, Audio, staticFile, Img, OffthreadVideo, Loop} from 'remotion';
import timelineData from './timeline.json';
// Remotion 日報/週報管線（Mo 2026-12-26 明令明日切換；週一週報其餘日報）
// 版型定版：素材幕素材全幅主體＋簡報半透明小卡靠邊不遮主體；
// 主播頭像舊日報定版 174px 雙主持同尺寸不縮放等比例；
// 聲紋/音波/同心圓等無意義裝飾動畫禁用，動畫只用數據相關。
const FPS=30, clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
type Item=any;
const data:any=timelineData as any;
const meta=data.meta||{};
const items:Item[]=Array.isArray(data)?data:(data.items||[]);
const sItems:Item[]=Array.isArray(data)?[]:(data.shorts||[]);
const SERIES=meta.seriesLabel||'每日晨報';
const DATE_LABEL=meta.dateLabel||'';
let acc=0; const starts=items.map(i=>{const s=acc;acc+=Math.round(i.dur*FPS);return s;});
const TOTAL=Math.max(acc,1);
let sacc=0; const sStarts=sItems.map(i=>{const s=sacc;sacc+=Math.round(i.dur*FPS);return s;});
const STOTAL=Math.max(sacc,1);
const ease=(f:number,s:number,d=24)=>interpolate(f,[s,s+d],[0,1],{...clamp,easing:Easing.out(Easing.cubic)});
const fmt=(n:number)=>Math.round(n).toLocaleString('en-US');
const sceneType=(it:Item)=>it.type||it.scene||'title';
const barNorm=(bars:any[])=> (bars||[]).map((b:any)=>Array.isArray(b)?b:[b.label,b.v,b.unit||'']);

// 字幕定版（Mo 2026-12-26）：不用跑馬燈。整句固定顯示在專屬底帶，
// 長句依標點分頁、每頁固定分行，逐字只變色高亮，文字不橫向捲動、
// 不逐字出現、不因段落長度位移。日報/週報/喵懂/Shorts 全適用。
function subtitlePages(text:string,perLine:number,maxLines:number){
 const parts=text.match(/[^，。；？！、]+[，。；？！、]?/g)||[text];
 const lines:string[]=[]; let cur='';
 const pushLine=()=>{if(cur){lines.push(cur);cur='';}};
 for(const part of parts){
  let rest=part;
  while(rest.length>0){
   const room=perLine-cur.length;
   if(rest.length<=room){cur+=rest;rest='';}
   else if(cur){pushLine();}
   else{cur=rest.slice(0,perLine);rest=rest.slice(perLine);pushLine();}
  }
  if(cur.length>=perLine-2)pushLine();
 }
 pushLine();
 const pages:string[][]=[];
 for(let i=0;i<lines.length;i+=maxLines)pages.push(lines.slice(i,i+maxLines));
 return pages.length?pages:[[text]];
}

const Subtitle:React.FC<{item:Item,durF:number,vertical?:boolean}>=({item,durF,vertical})=>{
 const f=useCurrentFrame(); if(!item.text)return null;
 const perLine=vertical?16:26, maxLines=2;
 const pages=subtitlePages(item.text,perLine,maxLines);
 const pageLens=pages.map(pg=>pg.join('').length);
 const total=item.text.length;
 const tSec=f/FPS;
 const pos=item.align?Math.max(0,item.align.filter((a:any)=>a.start<=tSec).length-1):(f/Math.max(1,durF-10))*total;
 let idx=pages.length-1, before=0;
 for(let i=0;i<pages.length;i++){if(pos<before+pageLens[i]){idx=i;break;} before+=pageLens[i];}
 const active=Math.floor(pos-before);
 let charIdx=0;
 return <div style={{position:'absolute',left:0,right:0,bottom:0,height:vertical?300:150,background:'rgba(2,8,20,0.82)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:50}}>
  <div style={{width:vertical?920:1220,height:vertical?190:120,display:'flex',alignItems:'center'}}>
   <span style={{color:item.speaker==='cat'?'#7DD3FC':'#FBBF24',fontSize:vertical?40:32,fontWeight:800,width:vertical?150:120,flexShrink:0,textAlign:'center'}}>{item.speaker==='cat'?'以太喵':'比特汪'}</span>
   <div style={{fontSize:vertical?54:46,fontWeight:800,lineHeight:1.3,textShadow:'0 3px 10px #000',textAlign:'left',whiteSpace:'nowrap'}}>
    {pages[idx].map((line:string,li:number)=><div key={li} style={{height:vertical?70:60}}>
     {line.split('').map((c:string,i:number)=>{const n=charIdx++;return <span key={i} style={{color:n<=active?'#FFD93D':'#FFFFFF'}}>{c}</span>;})}
    </div>)}
   </div>
  </div></div>;
};

// 主播頭像舊日報定版 174px 雙主持同尺寸不縮放等比例；
// 聲紋/音波/同心圓等無意義裝飾動畫禁用，動畫只用數據相關。
const FPS=30, clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
type Item=any;
const data:any=timelineData as any;
const meta=data.meta||{};
const items:Item[]=Array.isArray(data)?data:(data.items||[]);
const sItems:Item[]=Array.isArray(data)?[]:(data.shorts||[]);
const SERIES=meta.seriesLabel||'每日晨報';
const DATE_LABEL=meta.dateLabel||'';
let acc=0; const starts=items.map(i=>{const s=acc;acc+=Math.round(i.dur*FPS);return s;});
const TOTAL=Math.max(acc,1);
let sacc=0; const sStarts=sItems.map(i=>{const s=sacc;sacc+=Math.round(i.dur*FPS);return s;});
const STOTAL=Math.max(sacc,1);
const ease=(f:number,s:number,d=24)=>interpolate(f,[s,s+d],[0,1],{...clamp,easing:Easing.out(Easing.cubic)});
const fmt=(n:number)=>Math.round(n).toLocaleString('en-US');
const sceneType=(it:Item)=>it.type||it.scene||'title';
const barNorm=(bars:any[])=> (bars||[]).map((b:any)=>Array.isArray(b)?b:[b.label,b.v,b.unit||'']);

function chunks(text:string){const parts=text.match(/[^，。；？！、]+[，。；？！、]?/g)||[text];const out:string[]=[];let cur='';
 for(const p of parts){if((cur+p).length<=24)cur+=p;else{if(cur)out.push(cur);cur=p;}} if(cur)out.push(cur); return out;}

const Subtitle:React.FC<{item:Item,durF:number,vertical?:boolean}>=({item,durF,vertical})=>{
 const f=useCurrentFrame(); if(!item.text)return null;
 const cs=chunks(item.text); const total=item.text.length; let before=0; let idx=0;
 const tSec=f/FPS; const pos=item.align?Math.max(0,item.align.filter((a:any)=>a.start<=tSec).length-1):(f/Math.max(1,durF-10))*total;
 for(let i=0;i<cs.length;i++){if(pos<before+cs[i].length){idx=i;break;} before+=cs[i].length; if(i===cs.length-1)idx=i;}
 const chunk=cs[idx]; const startChar=cs.slice(0,idx).join('').length;
 const active=Math.floor(pos-startChar);
 return <div style={{position:'absolute',left:0,right:0,bottom:0,height:vertical?300:150,background:'rgba(2,8,20,0.82)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:50,padding:vertical?'0 60px':'0 350px'}}>
  <div style={{fontSize:vertical?62:46,fontWeight:800,textAlign:'center',lineHeight:1.3,textShadow:'0 3px 10px #000'}}>
   <span style={{color:item.speaker==='cat'?'#7DD3FC':'#FBBF24',fontSize:vertical?44:34,marginRight:16}}>{item.speaker==='cat'?'以太喵':'比特汪'}</span>
   {chunk.split('').map((c:string,i:number)=><span key={i} style={{color:i<=active?'#FFD93D':'#FFFFFF'}}>{c}</span>)}
  </div></div>;
};

// 主播：174px 雙主持同尺寸，說話只換邊框/名牌色不縮放，等比例不拉伸。
// 說話時播動態片段（Mo 2026-12-26 同意）：以太喵 warn speaking 片段；
// 比特汪 dog_shocked 預裁中央 760x760（浮水印在右上角，裁在框外零露出，
// 逐幀驗證），額度恢復生成乾淨版替換。非說話時靜態頭像。
const Host:React.FC<{who:string,active:boolean,side:'left'|'right',item?:Item}>=({who,active,side,item})=>{
 const f=useCurrentFrame(); const bounce=active?Math.sin(f/4)*3:0;
 const frames=item&&active?item[who==='cat'?'catFrames':'dogFrames']:null;
 const src=frames?staticFile(frames.dir+'/'+String(Math.floor(f/3)%(frames.count||1)+1).padStart(3,'0')+'.jpg')
                 :staticFile(who==='cat'?'cat.png':'dog.png');
 return <div style={{position:'absolute',bottom:158,[side]:48,width:174,textAlign:'center',zIndex:40,opacity:active?1:0.85,transform:`translateY(${bounce}px)`}}>
  <div style={{width:174,height:174,borderRadius:'50%',overflow:'hidden',border:`5px solid ${active?'#FFD93D':'#335'}`,boxShadow:'0 10px 40px rgba(0,0,0,.6)',margin:'0 auto',background:'#0B2A4A'}}>
   {active&&!frames
    ? <Loop durationInFrames={who==='cat'?300:150}><OffthreadVideo muted src={staticFile(who==='cat'?'host-cat.mp4':'host-dog.mp4')} style={{width:'100%',height:'100%',objectFit:'cover'}}/></Loop>
    : <Img src={src} style={{width:'100%',height:'100%',objectFit:'cover'}}/>}
  </div>
  <div style={{marginTop:6,fontSize:24,fontWeight:900,color:'#fff',background:active?'#B45309':'#1E3A5F',borderRadius:999,padding:'4px 0'}}>{who==='cat'?'以太喵':'比特汪'}</div>
 </div>;
};

const MaterialLayer:React.FC<{item:Item}>=({item})=>{
 const f=useCurrentFrame(); const m=item.material;
 if(!m||typeof m!=='object')return null;
 const split=item.layout==='split';
 return <div style={{position:'absolute',left:0,top:0,width:split?'60%':'100%',height:'100%',zIndex:1,overflow:'hidden'}}>
  {m.type==='video'&&m.frameDir
   ? <Img src={staticFile(m.frameDir+'/'+String(Math.floor(f/3)%(m.frames||1)+1).padStart(3,'0')+'.jpg')} style={{width:'100%',height:'100%',objectFit:'cover'}}/>
   : m.type==='video'
   ? <Loop durationInFrames={Math.max(30,Math.round((m.dur||10)*FPS))}><OffthreadVideo src={staticFile(m.file)} startFrom={Math.round((m.offset||0)*FPS)} muted style={{width:'100%',height:'100%',objectFit:'cover'}}/></Loop>
   : <Img src={staticFile(m.file)} style={{width:'100%',height:'100%',objectFit:'cover'}}/>}
  <AbsoluteFill style={{background:'linear-gradient(180deg,rgba(3,10,24,0.28),rgba(3,10,24,0) 22%,rgba(3,10,24,0) 72%,rgba(3,10,24,0.35))'}}/>
  {(m.credit_line||m.credit)&&<div style={{position:'absolute',bottom:162,left:0,right:0,textAlign:'center',zIndex:5}}><span style={{fontSize:22,color:'rgba(255,255,255,0.9)',background:'rgba(0,0,0,0.4)',padding:'5px 14px',borderRadius:8}}>{m.credit_line||m.credit}</span></div>}
 </div>;
};

const Roll:React.FC<{to:number,dec?:number,prefix?:string,suffix?:string,size?:number}>=({to,dec=0,prefix='',suffix='',size=140})=>{
 const f=useCurrentFrame();const{fps}=useVideoConfig();
 const p=spring({frame:f-8,fps,config:{damping:200}});
 const v=interpolate(p,[0,1],[0,to]);
 const s=dec?v.toFixed(dec):fmt(v);
 return <span style={{fontSize:size,fontWeight:900,color:'#FFD93D',fontFamily:'Arial',letterSpacing:1}}>{prefix}{s}{suffix}</span>;
};

const Bars:React.FC<{data:any[],max?:number,height?:number,compact?:boolean}>=({data,max,height=330,compact})=>{
 const f=useCurrentFrame(); const rows=barNorm(data);
 const m=max||Math.max(...rows.map(d=>Math.abs(d[1])))*1.15||1;
 const cols=['#3FA7FF','#FFD93D','#4ADE80','#F87171'];
 return <div style={{display:'flex',alignItems:'flex-end',gap:compact?26:56,height,justifyContent:'center'}}>
  {rows.map((d,i)=>{const p=ease(f,14+i*14,36);const h=Math.max(8,(Math.abs(d[1])/m)*(height-(compact?64:90))*p);
   const val=Math.abs(d[1])>=100?fmt(d[1]*p):(d[1]*p).toFixed(3).replace(/0+$/,'').replace(/\.$/,'');
   return <div key={i} style={{textAlign:'center',width:compact?150:220}}>
    <div style={{fontSize:compact?28:38,fontWeight:900,color:'#fff',opacity:p}}>{val}{d[2]||''}</div>
    <div style={{height:h,background:`linear-gradient(180deg,${cols[i%4]},#123B63)`,borderRadius:'16px 16px 0 0',margin:'10px auto 0',width:compact?92:150,boxShadow:'0 0 30px rgba(63,167,255,.35)'}}/>
    <div style={{fontSize:compact?24:32,color:'#CFE8FF',marginTop:12,fontWeight:700}}>{d[0]}</div></div>;})}
 </div>;
};

const LineChart:React.FC<{points:number[],labels:string[]}>=({points,labels})=>{
 const f=useCurrentFrame();const p=ease(f,10,70);
 const span=(Math.max(...points)-Math.min(...points))||1;
 const min=Math.min(...points)-span*0.15,max=Math.max(...points)+span*0.15,W=980,H=330;
 const xy=points.map((v,i)=>[60+i*(W-120)/Math.max(1,points.length-1),H-40-((v-min)/(max-min))*(H-90)]);
 const path=xy.map((q,i)=>(i?'L':'M')+q[0]+','+q[1]).join(' ');
 return <svg width={W} height={H+50} viewBox={`0 0 ${W} ${H+50}`}>
  {[0.25,0.5,0.75].map(g=><line key={g} x1={40} x2={W-40} y1={H*g} y2={H*g} stroke="#2A4A73" strokeDasharray="6 8"/>)}
  <path d={path} fill="none" stroke="#FFD93D" strokeWidth={7} strokeLinecap="round" strokeDasharray={1600} strokeDashoffset={1600*(1-p)}/>
  {xy.map((q,i)=>{const q2=ease(f,18+i*18,16);return <g key={i} opacity={q2}><circle cx={q[0]} cy={q[1]} r={13} fill="#3FA7FF" stroke="#fff" strokeWidth={4}/>
   <text x={q[0]} y={q[1]-28} fill="#fff" fontSize={34} fontWeight={900} textAnchor="middle">{fmt(points[i])}</text>
   <text x={q[0]} y={H+34} fill="#9AD1FF" fontSize={29} fontWeight={700} textAnchor="middle">{labels[i]||''}</text></g>;})}
 </svg>;
};

const Card:React.FC<{title:string,sub?:string,delay:number,idx:number,compact?:boolean}>=({title,sub,delay,idx,compact})=>{
 const f=useCurrentFrame();const p=ease(f,delay,22);
 const cols=['rgba(18,59,99,0.88)','rgba(91,42,18,0.88)','rgba(20,83,45,0.88)','rgba(59,42,99,0.88)'];
 return <div style={{background:cols[idx%4],border:'2px solid rgba(42,108,182,0.8)',borderRadius:compact?18:26,padding:compact?'16px 18px':'32px 22px',flex:1,textAlign:compact?'left':'center',opacity:p,transform:`translateY(${(1-p)*60}px) scale(${0.92+0.08*p})`,boxShadow:'0 18px 50px rgba(0,0,0,.45)'}}>
  <div style={{fontSize:compact?34:44,fontWeight:900,color:'#fff',lineHeight:1.25}}>{title}</div>
  {sub&&<div style={{fontSize:compact?26:31,color:'#FFD93D',fontWeight:800,marginTop:compact?6:14,lineHeight:1.35}}>{sub}</div>}</div>;
};
const cardNorm=(c:any)=>Array.isArray(c)?[c[0],c[1]]:[String(c),''];

const Title:React.FC<{children:React.ReactNode,size?:number}>=({children,size=68})=>{
 const f=useCurrentFrame();const p=ease(f,4,20);
 return <div style={{fontSize:size,fontWeight:900,color:'#fff',textAlign:'center',lineHeight:1.22,opacity:p,transform:`translateY(${(1-p)*36}px)`,textShadow:'0 6px 24px rgba(0,0,0,.6)'}}>{children}</div>;
};

const Gauge:React.FC<{value:number,compact?:boolean}>=({value,compact})=>{
 const f=useCurrentFrame();const p=ease(f,12,50);const ang=-90+180*(Math.max(0,Math.min(100,value))/100)*p;
 const svg=<svg width={760} height={420} viewBox="0 0 760 420" style={compact?{transform:'scale(0.62)',transformOrigin:'top left'}:{marginTop:20}}>
  <path d="M80 370 A300 300 0 0 1 680 370" fill="none" stroke="#334155" strokeWidth={54}/>
  <path d="M80 370 A300 300 0 0 1 680 370" fill="none" stroke="#F87171" strokeWidth={54} strokeDasharray={950} strokeDashoffset={950*(1-(value/100)*p)}/>
  <g transform={`rotate(${ang} 380 370)`}><line x1={380} y1={370} x2={380} y2={125} stroke="#FFD93D" strokeWidth={12} strokeLinecap="round"/></g>
  <circle cx={380} cy={370} r={26} fill="#FFD93D"/>
  <text x={100} y={415} fill="#FCA5A5" fontSize={34} fontWeight={900}>極度恐懼</text>
  <text x={570} y={415} fill="#86EFAC" fontSize={34} fontWeight={900}>熱絡</text></svg>;
 return compact?<div style={{height:235,overflow:'hidden'}}>{svg}</div>:svg;
};

const Scene:React.FC<{item:Item,idx:number}>=({item,idx})=>{
 const f=useCurrentFrame(); const type=sceneType(item);
 const wrap=(node:React.ReactNode)=><AbsoluteFill style={{justifyContent:'flex-start',alignItems:'center',padding:'104px 340px 0',zIndex:10}}>{node}</AbsoluteFill>;
 // 版型二/四混用（Mo 2026-12-26）：split=素材60簡報40；bottom_bar=素材全幅底部資訊條
 if(item.material&&type!=='intro'&&type!=='outro'){
  if(item.layout==='bottom_bar'){
   return <div style={{position:'absolute',left:300,right:300,bottom:160,zIndex:10,background:'rgba(6,16,38,.88)',borderRadius:16,padding:'14px 36px',display:'flex',justifyContent:'space-between',alignItems:'center',opacity:ease(f,2,18)}}>
    <div><div style={{fontSize:34,fontWeight:900,color:'#fff'}}>{item.title||item.label||''}</div>
    {item.note&&<div style={{fontSize:27,color:'#9AD1FF',fontWeight:800}}>{item.note}</div>}</div>
    {item.to!==undefined&&<Roll to={item.to} dec={item.dec||0} prefix={item.prefix||''} suffix={item.suffix||''} size={72}/>}
   </div>;
  }
  const panel=(node:React.ReactNode)=><div style={{position:'absolute',right:0,top:0,width:'40%',bottom:140,background:'rgba(5,15,34,0.94)',borderLeft:'3px solid rgba(125,211,252,0.4)',padding:'110px 50px 30px',zIndex:10,overflow:'hidden',opacity:ease(f,2,18)}}>{node}</div>;
  const pTitle=(t:string)=><div style={{fontSize:46,fontWeight:900,color:'#fff',lineHeight:1.25,textShadow:'0 3px 12px rgba(0,0,0,.6)'}}>{t}</div>;
  switch(type){
   case 'chart': return panel(<>{pTitle(item.title||'')}
     {item.sub&&<div style={{fontSize:30,color:'#9AD1FF',fontWeight:800,marginTop:8}}>{item.sub}</div>}
     {item.points&&<div style={{height:205,overflow:'hidden',marginTop:6}}><div style={{transform:'scale(0.5)',transformOrigin:'top left'}}><LineChart points={item.points} labels={item.labels||[]}/></div></div>}</>);
   case 'big': return panel(<><div style={{fontSize:30,color:'#9AD1FF',fontWeight:800}}>{item.label||item.title||''}</div>
     {item.to!==undefined&&<Roll to={item.to} dec={item.dec||0} prefix={item.prefix||''} suffix={item.suffix||''} size={78}/>}
     {item.bars&&<div style={{marginTop:4}}><Bars compact height={178} data={item.bars} max={item.bmax}/></div>}
     {item.note&&<div style={{fontSize:30,color:'#fff',fontWeight:800,marginTop:14,lineHeight:1.4}}>{item.note}</div>}</>);
   case 'bars': return panel(<>{pTitle(item.title||'')}
     {item.bars&&<div style={{marginTop:16}}><Bars compact height={300} data={item.bars} max={item.bmax}/></div>}</>);
   case 'gauge': return panel(<>{pTitle(item.title||'')}<Gauge value={item.value||0} compact/>
     {item.note&&<div style={{fontSize:38,color:'#F87171',fontWeight:900}}>{item.note}</div>}</>);
   case 'cta': return panel(<>{pTitle(item.title||'')}
     <div style={{marginTop:22,width:380,background:'#DC2626',borderRadius:999,padding:'18px 0',fontSize:40,fontWeight:900,color:'#fff',textAlign:'center',transform:`scale(${1+Math.sin(f/7)*0.035})`}}>訂閱幣圈報報</div>
     {item.sub&&<div style={{fontSize:30,color:'#9AD1FF',fontWeight:800,marginTop:18}}>{item.sub}</div>}</>);
   default: return panel(<>{pTitle(item.title||'')}
     {item.cards&&<div style={item.cards.length>=4?{display:'grid',gridTemplateColumns:'1fr 1fr',gap:12,marginTop:18}:{display:'flex',flexDirection:'column',gap:12,marginTop:18}}>
      {item.cards.map((c:any,i:number)=>{const [t,s]=cardNorm(c);return <Card key={i} compact title={t} sub={s} delay={10+i*22} idx={i}/> ;})}</div>}
     {item.foot&&<div style={{fontSize:32,color:'#FFD93D',fontWeight:900,marginTop:16}}>{item.foot}</div>}</>);
  }
 }
 switch(type){
  case 'intro': case 'outro': return wrap(<div style={{textAlign:'center',marginTop:90}}>
    <div style={{fontSize:130,fontWeight:900,color:'#FFD93D',letterSpacing:8}}>幣圈報報</div>
    <div style={{fontSize:52,color:'#fff',fontWeight:800,marginTop:22}}>以太喵 × 比特汪 · {SERIES}</div>
    <div style={{fontSize:36,color:'#9AD1FF',marginTop:18}}>{type==='intro'?DATE_LABEL:'現貨 · 長期 · 不碰槓桿'}</div></div>);
  case 'chart': return wrap(<><Title size={80}>{item.title||''}</Title>
    {item.sub&&<div style={{fontSize:44,color:'#9AD1FF',fontWeight:800,margin:'12px 0 4px'}}>{item.sub}</div>}
    {item.points&&<LineChart points={item.points} labels={item.labels||[]}/>}</>);
  case 'big': return wrap(<><div style={{fontSize:42,color:'#9AD1FF',fontWeight:800,textAlign:'center'}}>{item.label||item.title||''}</div>
    {item.to!==undefined&&<Roll to={item.to} dec={item.dec||0} prefix={item.prefix||''} suffix={item.suffix||''} size={item.bars?140:170}/>}
    {item.bars&&<div style={{marginTop:16}}><Bars height={290} data={item.bars} max={item.bmax}/></div>}
    {item.note&&<div style={{fontSize:40,color:'#fff',fontWeight:800,marginTop:item.bars?18:44,textAlign:'center'}}>{item.note}</div>}</>);
  case 'bars': return wrap(<><Title size={64}>{item.title||''}</Title>
    {item.bars&&<div style={{marginTop:40}}><Bars height={440} data={item.bars} max={item.bmax}/></div>}</>);
  case 'gauge': return wrap(<><Title size={64}>{item.title||''}</Title><Gauge value={item.value||0}/>
    {item.note&&<div style={{fontSize:56,color:'#F87171',fontWeight:900}}>{item.note}</div>}</>);
  case 'cta': return wrap(<div style={{textAlign:'center',marginTop:56}}>
    <Title size={70}>{item.title||''}</Title>
    <div style={{margin:'60px auto 0',width:460,background:'#DC2626',borderRadius:999,padding:'30px 0',fontSize:56,fontWeight:900,color:'#fff',transform:`scale(${1+Math.sin(f/7)*0.035})`,boxShadow:'0 16px 50px rgba(220,38,38,.5)'}}>訂閱幣圈報報</div>
    {item.sub&&<div style={{fontSize:40,color:'#9AD1FF',fontWeight:800,marginTop:36}}>{item.sub}</div>}</div>);
  default: return wrap(<><Title size={64}>{item.title||''}</Title>
    {item.sub&&<div style={{fontSize:42,color:'#9AD1FF',fontWeight:800,marginTop:20,textAlign:'center'}}>{item.sub}</div>}
    {item.cards&&<div style={{display:'flex',gap:30,marginTop:64,width:'100%'}}>
     {item.cards.map((c:any,i:number)=>{const [t,s]=cardNorm(c);return <Card key={i} title={t} sub={s} delay={10+i*22} idx={i}/> ;})}</div>}
    {item.bars&&<div style={{marginTop:36}}><Bars height={380} data={item.bars} max={item.bmax}/></div>}
    {item.foot&&<div style={{fontSize:42,color:'#FFD93D',fontWeight:900,marginTop:50}}>{item.foot}</div>}</>);
 }
};

const Header:React.FC<{item:Item}>=({item})=>
 <div style={{position:'absolute',top:24,left:0,right:0,textAlign:'center',zIndex:30}}><span style={{fontSize:item.material?28:36,color:'#9AD1FF',fontWeight:900,letterSpacing:3,background:item.material?'rgba(3,10,24,0.55)':'transparent',padding:'6px 20px',borderRadius:999}}>幣圈報報 · {SERIES}{DATE_LABEL?' · '+DATE_LABEL:''}</span></div>;

const Daily:React.FC=()=>(
 <AbsoluteFill style={{background:'linear-gradient(140deg,#050F22,#0B2A4A 55%,#123B63)',fontFamily:'Noto Sans TC, sans-serif',overflow:'hidden'}}>
  {meta.bgm&&<Audio src={staticFile(meta.bgm)} volume={0.05} loop/>}
  {items.map((item,i)=>{const durF=Math.round(item.dur*FPS);const type=sceneType(item);
   return <Sequence key={item.id} from={starts[i]} durationInFrames={durF}>
    <Header item={item}/><MaterialLayer item={item}/><Scene item={item} idx={i}/>
    <Host who="cat" side="left" item={item} active={item.speaker==='cat'||item.speaker==='none'}/>
    <Host who="dog" side="right" item={item} active={item.speaker==='dog'||item.speaker==='none'}/>
    <Subtitle item={item} durF={durF}/>
    {item.audio&&<Audio src={staticFile(item.audio)}/>}
    {type==='intro'&&<Audio src={staticFile('intro.mp3')}/>}
    {type==='outro'&&<Audio src={staticFile('outro.mp3')}/>}
   </Sequence>;})}
 </AbsoluteFill>);

const Shorts:React.FC=()=>(
 <AbsoluteFill style={{background:'linear-gradient(150deg,#050F22,#0B2A4A 55%,#123B63)',fontFamily:'Noto Sans TC, sans-serif',overflow:'hidden'}}>
  {meta.bgm&&<Audio src={staticFile(meta.bgm)} volume={0.05} loop/>}
  {sItems.map((item,i)=>{const durF=Math.round(item.dur*FPS);
   return <Sequence key={item.id} from={sStarts[i]} durationInFrames={durF}>
    <div style={{position:'absolute',top:56,left:0,right:0,textAlign:'center',fontSize:40,color:'#9AD1FF',fontWeight:900,letterSpacing:3,zIndex:30}}>幣圈報報{DATE_LABEL?' · '+DATE_LABEL:''}</div>
    <AbsoluteFill style={{alignItems:'center',padding:'150px 70px 0',zIndex:10}}>
     <div style={{fontSize:96,fontWeight:900,color:'#FFD93D',textAlign:'center',lineHeight:1.2,textShadow:'0 6px 24px rgba(0,0,0,.6)'}}>{item.title||''}</div>
     {item.sub&&<div style={{fontSize:52,color:'#9AD1FF',fontWeight:800,marginTop:28,textAlign:'center'}}>{item.sub}</div>}
     {item.points&&<div style={{marginTop:90,transform:'scale(0.92)'}}><LineChart points={item.points} labels={item.labels||[]}/></div>}
     {item.bars&&<div style={{marginTop:80}}><Bars height={460} data={item.bars} max={item.bmax}/></div>}
     {item.foot&&<div style={{marginTop:120,fontSize:72,fontWeight:900,color:'#fff',textAlign:'center'}}>{item.foot}</div>}
     {item.cta&&<div style={{marginTop:70,background:'#DC2626',borderRadius:999,padding:'28px 64px',fontSize:56,fontWeight:900,color:'#fff'}}>點進主片看完整版</div>}
    </AbsoluteFill>
    <div style={{position:'absolute',bottom:340,left:0,right:0,display:'flex',justifyContent:'center',gap:36,zIndex:40}}>
     {['cat','dog'].map(who=>{const active=item.speaker===who;
      return <div key={who} style={{textAlign:'center',opacity:active?1:0.85}}>
       <div style={{width:330,height:330,borderRadius:'50%',overflow:'hidden',border:`7px solid ${active?'#FFD93D':'#335'}`,background:'#0B2A4A'}}>
        <Img src={staticFile(who==='cat'?'cat.png':'dog.png')} style={{width:'100%',height:'100%',objectFit:'cover'}}/>
       </div>
       <div style={{marginTop:8,fontSize:34,fontWeight:900,color:'#fff',background:active?'#B45309':'#1E3A5F',borderRadius:999,padding:'5px 0'}}>{who==='cat'?'以太喵':'比特汪'}</div>
      </div>;})}
    </div>
    <Subtitle item={item} durF={durF} vertical/>
    {item.audio&&<Audio src={staticFile(item.audio)}/>}
   </Sequence>;})}
 </AbsoluteFill>);

const Root:React.FC=()=><>
 <Composition id="Daily" component={Daily} durationInFrames={TOTAL} fps={FPS} width={1920} height={1080}/>
 <Composition id="Shorts" component={Shorts} durationInFrames={STOTAL} fps={FPS} width={1080} height={1920}/>
</>;
registerRoot(Root);
