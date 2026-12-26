import React from 'react';
import {Composition, registerRoot, AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Sequence, Easing, Audio, staticFile, Img} from 'remotion';
import timeline from './timeline.json';
const FPS=30, clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
type Bar={label:string,v:number,color?:string,unit?:string};
type Item={id:string,scene:string,speaker:string,text:string,audio?:string,dur:number,title?:string,bars?:Bar[],cards?:string[],material?:string};
const items=timeline as Item[];
let acc=0; const starts=items.map(i=>{const s=acc;acc+=Math.round(i.dur*FPS);return s;});
const TOTAL=acc;
const ease=(f:number,s:number,d=24)=>interpolate(f,[s,s+d],[0,1],{...clamp,easing:Easing.out(Easing.cubic)});
const fmt=(n:number)=>Math.round(n).toLocaleString('en-US');

function chunks(text:string){const parts=text.match(/[^，。；？！、]+[，。；？！、]?/g)||[text];const out:string[]=[];let cur='';
 for(const p of parts){if((cur+p).length<=24)cur+=p;else{if(cur)out.push(cur);cur=p;}} if(cur)out.push(cur); return out;}

const Subtitle:React.FC<{item:Item,durF:number}>=({item,durF})=>{
 const f=useCurrentFrame(); if(!item.text)return null;
 const cs=chunks(item.text); const total=item.text.length; let before=0; let idx=0;
 const pos=(f/Math.max(1,durF-10))*total;
 for(let i=0;i<cs.length;i++){if(pos<before+cs[i].length){idx=i;break;} before+=cs[i].length; if(i===cs.length-1)idx=i;}
 const chunk=cs[idx]; const startChar=cs.slice(0,idx).join('').length;
 const active=Math.floor(pos-startChar);
 return <div style={{position:'absolute',left:0,right:0,bottom:0,height:150,background:'rgba(2,8,20,0.78)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:50,padding:'0 350px'}}>
  <div style={{fontSize:46,fontWeight:800,textAlign:'center',lineHeight:1.3,textShadow:'0 3px 10px #000'}}>
   <span style={{color:item.speaker==='cat'?'#7DD3FC':'#FBBF24',fontSize:34,marginRight:16}}>{item.speaker==='cat'?'以太喵':'比特汪'}</span>
   {chunk.split('').map((c,i)=><span key={i} style={{color:i<=active?'#FFD93D':'#FFFFFF'}}>{c}</span>)}
  </div></div>;
};

const Host:React.FC<{who:string,active:boolean,side:'left'|'right'}>=({who,active,side})=>{
 const f=useCurrentFrame(); const bounce=active?Math.sin(f/4)*7:Math.sin(f/18)*2;
 const scale=active?1.06:0.94;
 return <div style={{position:'absolute',bottom:158,[side]:28,width:310,textAlign:'center',zIndex:40,opacity:active?1:0.72,transform:`translateY(${bounce}px) scale(${scale})`}}>
  <Img src={staticFile(who==='cat'?'cat.png':'dog.png')} style={{width:295,height:295,borderRadius:'50%',border:`6px solid ${active?'#FFD93D':'#335'}`,boxShadow:'0 10px 40px rgba(0,0,0,.6)'}}/>
  <div style={{marginTop:6,fontSize:30,fontWeight:900,color:'#fff',background:active?'#B45309':'#1E3A5F',borderRadius:999,padding:'4px 0'}}>{who==='cat'?'以太喵':'比特汪'}</div>
 </div>;
};

const Roll:React.FC<{to:number,dec?:number,prefix?:string,suffix?:string,size?:number,color?:string,delay?:number}>=({to,dec=0,prefix='',suffix='',size=120,color='#FFD93D',delay=8})=>{
 const f=useCurrentFrame();const{fps}=useVideoConfig();
 const p=spring({frame:f-delay,fps,config:{damping:200}});
 const v=interpolate(p,[0,1],[0,to]);
 const s=dec?v.toFixed(dec):fmt(v);
 return <span style={{fontSize:size,fontWeight:900,color,fontFamily:'Arial',letterSpacing:1}}>{prefix}{s}{suffix}</span>;
};

const Bars:React.FC<{data:{label:string,v:number,color:string,unit?:string}[],max?:number,height?:number}>=({data,max,height=360})=>{
 const f=useCurrentFrame(); const m=max||Math.max(...data.map(d=>d.v))*1.15;
 return <div style={{display:'flex',alignItems:'flex-end',gap:56,height,justifyContent:'center'}}>
  {data.map((d,i)=>{const p=ease(f,14+i*14,36);const h=Math.max(8,(d.v/m)*(height-90)*p);
   return <div key={i} style={{textAlign:'center',width:210}}>
    <div style={{fontSize:38,fontWeight:900,color:'#fff',opacity:p}}>{d.v>=100?fmt(d.v*p):(d.v*p).toFixed(3).replace(/0+$/,'').replace(/\.$/,'')}{d.unit||''}</div>
    <div style={{height:h,background:`linear-gradient(180deg,${d.color},#123B63)`,borderRadius:'16px 16px 0 0',margin:'10px auto 0',width:150,boxShadow:'0 0 30px rgba(63,167,255,.35)'}}/>
    <div style={{fontSize:32,color:'#CFE8FF',marginTop:12,fontWeight:700}}>{d.label}</div></div>;})}
 </div>;
};

const LineChart:React.FC<{points:number[],labels:string[]}>=({points,labels})=>{
 const f=useCurrentFrame();const p=ease(f,10,70);
 const min=Math.min(...points)-250,max=Math.max(...points)+250,W=980,H=340;
 const xy=points.map((v,i)=>[60+i*(W-120)/(points.length-1),H-40-((v-min)/(max-min))*(H-90)]);
 const path=xy.map((q,i)=>(i?'L':'M')+q[0]+','+q[1]).join(' ');
 return <svg width={W} height={H+50} viewBox={`0 0 ${W} ${H+50}`}>
  {[0.25,0.5,0.75].map(g=><line key={g} x1={40} x2={W-40} y1={H*g} y2={H*g} stroke="#2A4A73" strokeDasharray="6 8"/>)}
  <path d={path} fill="none" stroke="#FFD93D" strokeWidth={7} strokeLinecap="round" strokeDasharray={1600} strokeDashoffset={1600*(1-p)}/>
  {xy.map((q,i)=>{const q2=ease(f,18+i*18,16);return <g key={i} opacity={q2}><circle cx={q[0]} cy={q[1]} r={13} fill="#3FA7FF" stroke="#fff" strokeWidth={4}/>
   <text x={q[0]} y={q[1]-28} fill="#fff" fontSize={34} fontWeight={900} textAnchor="middle">{fmt(points[i])}</text>
   <text x={q[0]} y={H+34} fill="#9AD1FF" fontSize={29} fontWeight={700} textAnchor="middle">{labels[i]}</text></g>;})}
 </svg>;
};

const Card:React.FC<{title:string,sub?:string,delay:number,color?:string}>=({title,sub,delay,color='#123B63'})=>{
 const f=useCurrentFrame();const p=ease(f,delay,22);
 return <div style={{background:color,border:'2px solid #2A6CB6',borderRadius:26,padding:'34px 30px',width:400,textAlign:'center',opacity:p,transform:`translateY(${(1-p)*60}px) scale(${0.92+0.08*p})`,boxShadow:'0 18px 50px rgba(0,0,0,.45)'}}>
  <div style={{fontSize:46,fontWeight:900,color:'#fff',lineHeight:1.25}}>{title}</div>
  {sub&&<div style={{fontSize:32,color:'#FFD93D',fontWeight:800,marginTop:14,lineHeight:1.35}}>{sub}</div>}</div>;
};

const Title:React.FC<{children:React.ReactNode,size?:number}>=({children,size=72})=>{
 const f=useCurrentFrame();const p=ease(f,4,20);
 return <div style={{fontSize:size,fontWeight:900,color:'#fff',textAlign:'center',lineHeight:1.22,opacity:p,transform:`translateY(${(1-p)*36}px)`,textShadow:'0 6px 24px rgba(0,0,0,.6)'}}>{children}</div>;
};

const Scene:React.FC<{item:Item}>=({item})=>{
 const f=useCurrentFrame();
 const wrap=(node:React.ReactNode)=><AbsoluteFill style={{justifyContent:'flex-start',alignItems:'center',padding:'104px 340px 0'}}>{node}</AbsoluteFill>;
 switch(item.scene){
  case 'intro': case 'outro': return wrap(<div style={{textAlign:'center',marginTop:90}}>
    <div style={{fontSize:130,fontWeight:900,color:'#FFD93D',letterSpacing:8}}>幣圈報報</div>
    <div style={{fontSize:52,color:'#fff',fontWeight:800,marginTop:22}}>以太喵 × 比特汪 · 每日晨報</div>
    <div style={{fontSize:36,color:'#9AD1FF',marginTop:18}}>{item.scene==='intro'?'2026年12月26日':'現貨 · 長期 · 不碰槓桿'}</div></div>);
  case 'hook': return wrap(<><Title size={86}>衝 <span style={{color:'#FFD93D'}}>50,705</span> 守不住！</Title>
    <div style={{fontSize:44,color:'#9AD1FF',fontWeight:800,margin:'14px 0 6px'}}>ETF 進 2.817 億，誰在賣？</div>
    <LineChart points={[49400,50262,50705,49400]} labels={['起點','15:51','高點','現在']}/></>);
  case 'banter': return wrap(<><Title>禮物送到門口</Title><div style={{display:'flex',gap:36,marginTop:70}}>
    <Card title="聖誕老人送禮" sub="ETF 真錢進來" delay={10}/><Card title="屋裡先關門" sub="價格退回 49,400" delay={34} color="#5B2A12"/></div></>);
  case 'agenda': return wrap(<><Title>今天看三件事</Title><div style={{display:'flex',gap:32,marginTop:64}}>
    <Card title="誰推的？" sub="衝 50,705 那一下" delay={8}/><Card title="算趨勢嗎？" sub="ETF 2.817 億" delay={28}/><Card title="假期異動" sub="巨鯨與日圓穩定幣" delay={48}/></div></>);
  case 'price': return wrap(<><div style={{fontSize:42,color:'#9AD1FF',fontWeight:800}}>BTC 現價（美元）</div>
    <Roll to={49400} prefix="$" size={170}/><div style={{fontSize:46,color:'#4ADE80',fontWeight:900}}>24 小時 +2.1%</div>
    <div style={{marginTop:36}}><Bars height={300} data={[{label:'盤中高點',v:50705,color:'#3FA7FF'},{label:'現在',v:49400,color:'#FFD93D'}]} max={54000}/></div>
    <div style={{fontSize:38,color:'#FCA5A5',fontWeight:800}}>高點回落約 1,305 美元</div></>);
  case 'timeline': return wrap(<><Title size={64}>一分鐘，成交 504 顆</Title><div style={{marginTop:30}}>
    <LineChart points={[49400,50262,49837]} labels={['衝刺前','15:51','16:00']}/></div></>);
  case 'timeline2': return wrap(<><Title size={64}>假期盤口薄</Title><div style={{display:'flex',gap:36,marginTop:70}}>
    <Card title="少量買盤" sub="推過 50,000" delay={10}/><Card title="少量賣盤" sub="又推回來" delay={36} color="#5B2A12"/></div>
    <div style={{fontSize:42,color:'#FFD93D',fontWeight:900,marginTop:48}}>最高 50,705 → 跌回五萬下方</div></>);
  case 'joke': return wrap(<><Title>冷笑話時間</Title><div style={{display:'flex',gap:40,marginTop:66,alignItems:'center'}}>
    <Card title="禮物" sub="剛拆封" delay={12}/><div style={{fontSize:80,color:'#FFD93D',fontWeight:900}}>？</div>
    <Card title="禮誤" sub="拆封就跌" delay={44} color="#5B2A12"/></div></>);
  case 'cta': case 'cta2': return wrap(<div style={{textAlign:'center',marginTop:60}}>
    <Title size={70}>{item.scene==='cta'?'每天對到分鐘':'價格與情緒，還沒對齊'}</Title>
    <div style={{margin:'64px auto 0',width:460,background:'#DC2626',borderRadius:999,padding:'30px 0',fontSize:56,fontWeight:900,color:'#fff',transform:`scale(${1+Math.sin(f/7)*0.035})`,boxShadow:'0 16px 50px rgba(220,38,38,.5)'}}>訂閱幣圈報報</div>
    <div style={{fontSize:38,color:'#9AD1FF',fontWeight:800,marginTop:36}}>{item.scene==='cta'?'站穩，還是假期煙火？':'陪我們看它哪天對齊'}</div></div>);
  case 'etf': return wrap(<><div style={{fontSize:42,color:'#9AD1FF',fontWeight:800}}>美國現貨比特幣 ETF · 12月24日淨流入</div>
    <Roll to={2.817} dec={3} suffix=" 億美元" size={150}/><div style={{marginTop:30}}>
    <Bars height={320} data={[{label:'12月8日',v:4.182,color:'#3FA7FF',unit:'億'},{label:'12月24日',v:2.817,color:'#FFD93D',unit:'億'}]} max={4.8}/></div>
    <div style={{fontSize:38,color:'#fff',fontWeight:800}}>12月8日以來最大單日流入</div></>);
  case 'etfbars': return wrap(<><Title size={62}>兩檔就占約 98.2%</Title><div style={{marginTop:44}}>
    <Bars height={430} data={[{label:'富達',v:1.408,color:'#3FA7FF',unit:'億'},{label:'貝萊德',v:1.357,color:'#FFD93D',unit:'億'},{label:'Bitwise',v:0.0524,color:'#4ADE80',unit:'億'}]} max={1.65}/></div></>);
  case 'week': return wrap(<><Title size={62}>這一週，把洞補平</Title><div style={{display:'flex',gap:28,marginTop:60,alignItems:'center'}}>
    <Card title="-2.939 億" sub="前兩個交易日" delay={8} color="#5B2A12"/><div style={{fontSize:60,color:'#fff'}}>+</div>
    <Card title="+2.817 億" sub="12月24日" delay={30}/><div style={{fontSize:60,color:'#fff'}}>=</div>
    <Card title="+760 萬" sub="一週淨額" delay={54} color="#14532D"/></div></>);
  case 'liq': return wrap(<><div style={{fontSize:42,color:'#9AD1FF',fontWeight:800}}>24 小時加密清算</div>
    <Roll to={4.623} dec={3} suffix=" 億美元" size={140}/><div style={{marginTop:34}}>
    <Bars height={330} data={[{label:'空單清算',v:3.428,color:'#F87171',unit:'億'},{label:'多單清算',v:1.195,color:'#3FA7FF',unit:'億'}]} max={4}/></div>
    <div style={{fontSize:42,color:'#FFD93D',fontWeight:900}}>空單占約 74.2%</div></>);
  case 'fear': {const p=ease(f,12,50);const ang=-90+180*(15/100)*p;
    return wrap(<><Title size={64}>恐懼與貪婪指數</Title>
    <svg width={760} height={430} viewBox="0 0 760 430" style={{marginTop:26}}>
     <path d="M80 380 A300 300 0 0 1 680 380" fill="none" stroke="#334155" strokeWidth={54}/>
     <path d="M80 380 A300 300 0 0 1 680 380" fill="none" stroke="#F87171" strokeWidth={54} strokeDasharray={950} strokeDashoffset={950*(1-0.25*p)}/>
     <g transform={`rotate(${ang} 380 380)`}><line x1={380} y1={380} x2={380} y2={130} stroke="#FFD93D" strokeWidth={12} strokeLinecap="round"/></g>
     <circle cx={380} cy={380} r={26} fill="#FFD93D"/>
     <text x={110} y={425} fill="#FCA5A5" fontSize={34} fontWeight={900}>極度恐懼</text>
     <text x={560} y={425} fill="#86EFAC" fontSize={34} fontWeight={900}>熱絡</text></svg>
    <div style={{fontSize:64,color:'#F87171',fontWeight:900,marginTop:-6}}>15 <span style={{fontSize:38,color:'#fff'}}>連續 43 天極度恐懼</span></div></>);}
  case 'recap': return wrap(<><Title size={62}>三個數字一起看</Title><div style={{display:'flex',gap:30,marginTop:58}}>
    <Card title="50,705 → 49,400" sub="衝高又退回" delay={8}/><Card title="ETF +2.817 億" sub="一週淨額 +760 萬" delay={30}/><Card title="恐懼 15" sub="連續 43 天" delay={52} color="#5B2A12"/></div></>);
  case 'change': return wrap(<><Title size={62}>什麼情況改變看法？</Title><div style={{display:'flex',gap:30,marginTop:58}}>
    <Card title="站穩 50,000" sub="不是摸一下" delay={8}/><Card title="ETF 續流入" sub="12月28日重開" delay={32}/><Card title="週線靠攏" sub="往 51,600" delay={56}/></div>
    <div style={{fontSize:40,color:'#FFD93D',fontWeight:900,marginTop:44}}>三個一起出現，才是資金回歸</div></>);
  case 'closing': return wrap(<div style={{textAlign:'center',marginTop:40}}><Title size={76}>12月28日，再對一次帳</Title>
    <div style={{fontSize:46,color:'#9AD1FF',fontWeight:800,marginTop:34}}>2.817 億是起點，還是聖誕禮物？</div>
    <div style={{margin:'56px auto 0',width:460,background:'#DC2626',borderRadius:999,padding:'28px 0',fontSize:54,fontWeight:900,color:'#fff',transform:`scale(${1+Math.sin(f/7)*0.035})`}}>記得訂閱</div></div>);
  default: return wrap(<><Title size={64}>{item.title||item.text.slice(0,18)}</Title>
    {item.bars&&<div style={{marginTop:36}}><Bars height={380} data={item.bars.map((b,i)=>({label:b.label,v:b.v,unit:b.unit,color:b.color||['#3FA7FF','#FFD93D','#4ADE80','#F87171'][i%4]}))}/></div>}
    {item.cards&&<div style={{display:'flex',gap:36,marginTop:60,justifyContent:'center'}}>{item.cards.map((c,i)=><Card key={i} delay={10+i*16} color={['#0E2A4A','#3A2A08','#123B2A'][i%3]}><div style={{fontSize:44,fontWeight:900,color:'#fff',lineHeight:1.35}}>{c}</div></Card>)}</div>}
  </>);
 }
};

const Daily:React.FC=()=>{
 const f=useCurrentFrame();
 const shift=interpolate(f,[0,TOTAL],[0,50]);
 return <AbsoluteFill style={{background:`linear-gradient(${130+shift}deg,#050F22,#0B2A4A 55%,#123B63)`,fontFamily:'Noto Sans TC, sans-serif',overflow:'hidden'}}>
  {Array.from({length:14}).map((_,i)=>{const x=(i*173+((f*(0.4+i%3*0.25))%2100))%2100-100;const y=90+(i*97)%760;
   return <div key={i} style={{position:'absolute',left:x,top:y,width:14+(i%4)*8,height:14+(i%4)*8,borderRadius:'50%',background:'rgba(255,217,61,0.20)'}}/>;})}
  <div style={{position:'absolute',top:34,left:0,right:0,textAlign:'center',fontSize:36,color:'#9AD1FF',fontWeight:900,letterSpacing:3,zIndex:30}}>幣圈報報 · 每日晨報</div>
  {items.map((item,i)=>{const durF=Math.round(item.dur*FPS);
   return <Sequence key={item.id} from={starts[i]} durationInFrames={durF}>
    <Scene item={item}/>
    {item.speaker!=='none'&&<><Host who="cat" side="left" active={item.speaker==='cat'}/><Host who="dog" side="right" active={item.speaker==='dog'}/></>}
    {(item.scene==='intro'||item.scene==='outro')&&<><Host who="cat" side="left" active/><Host who="dog" side="right" active/></>}
    <Subtitle item={item} durF={durF}/>
    {item.audio&&<Audio src={staticFile(item.audio)}/>}
    {item.scene==='intro'&&<Audio src={staticFile('intro.mp3')}/>}
    {item.scene==='outro'&&<Audio src={staticFile('outro.mp3')}/>}
   </Sequence>;})}
 </AbsoluteFill>;
};
const Root:React.FC=()=><Composition id="Daily" component={Daily} durationInFrames={TOTAL} fps={FPS} width={1920} height={1080}/>;
registerRoot(Root);
