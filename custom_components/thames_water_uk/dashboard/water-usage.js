// Thames Water UK · read-only Lovelace card. All meter data stays inside Home Assistant.
(() => {
 const tag="tw-uk-water-usage";
 if(customElements.get(tag))return;
 const H=3600000,D=24*H,zone="Europe/London";
 const local=new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",hourCycle:"h23"});
 const fmt=(date,options={day:"numeric",month:"short"})=>new Date(date+"T12:00:00Z").toLocaleDateString("en-GB",{timeZone:zone,...options});
 const short=d=>fmt(d,{weekday:"short",day:"numeric",month:"short"});
 const num=n=>n.toLocaleString("en-GB",{maximumFractionDigits:2});
 const total=a=>a.reduce((sum,h)=>sum+(h.v??0),0);
 const valid=a=>a.filter(x=>x.v!=null).length;
 function model(rows, now){
   const readings=new Map();
   for(const r of rows){
     if(!Number.isFinite(r.start)||r.start%H||r.start+H>now||!Number.isFinite(r.state)||r.state<0)continue;
     readings.set(r.start,readings.has(r.start)?null:r.state);
   }
   if(!readings.size)return [];
   const end=Date.parse(local.format(Math.max(...readings.keys())).slice(0,10)+"T00:00:00Z");
   const days=[];
   for(let day=end-29*D;day<=end;day+=D){
     const date=new Date(day).toISOString().slice(0,10),hours=[];
     for(let t=day-H;t<day+D;t+=H){
       const label=local.format(t);
       if(label.startsWith(date)) hours.push({hour:Number(label.slice(-2)),v:readings.get(t)??null,t});
     }
     const n=valid(hours);
     days.push({date,hours,n,full:n===hours.length,v:n?total(hours):null});
   }
   return days;
 }
 const css=`
 :host{display:block;color:var(--primary-text-color,#132e45);font-family:var(--primary-font-family,system-ui);font-size:15px;line-height:1.4;--muted:var(--secondary-text-color,#597185);--accent:#0389ae;--mint:#119986;--border:var(--divider-color,#dbe7ec);container-type:inline-size}
 *{box-sizing:border-box}
 main{max-width:1260px;margin:auto;padding:18px;display:grid;gap:17px}
 header,.row,.legend,footer{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
 h1,h2,p{margin:0}
 h1{font-size:26px;letter-spacing:-.9px;font-weight:740}
 h2{font-size:17px;letter-spacing:-.3px;font-weight:670}
 section{padding:22px;border:1px solid var(--border);border-radius:22px;background:var(--ha-card-background,var(--card-background-color,#fff));min-width:0;overflow:hidden}
 .grid{display:grid;grid-template-columns:1.15fr 1fr;gap:17px}
 .eyebrow{font-size:11px;font-weight:750;letter-spacing:1.65px;text-transform:uppercase}
 .muted,footer{color:var(--muted);font-size:13px}
 .hero,.night{border:none;color:#fff;position:relative;isolation:isolate;padding:24px 27px}
 .hero{background:linear-gradient(113deg,#063965,#007b9d 90%)}.night{background:linear-gradient(115deg,#13263f,#233e60)}
 .hero svg,.night svg{position:absolute;pointer-events:none;inset:0;width:100%;height:100%;z-index:-1}
 .hero .eyebrow,.night .eyebrow{color:#b1efff}
 .value{font-size:clamp(56px,6.4cqw,82px);font-weight:750;letter-spacing:-.055em;line-height:1.15;margin:12px 0 7px;font-variant-numeric:tabular-nums}
 .value small,.metric small{font-size:.39em;letter-spacing:0;font-weight:500}
 .chip{padding:5px 11px;border-radius:20px;font-size:12px;font-weight:650;background:#ffffff20}
 .notice{background:#fff1d3;color:#72420d;border-radius:13px;padding:10px 15px;font-size:13px}
 .metric{font-size:30px;font-weight:700;letter-spacing:-1px;line-height:1.15;margin-top:9px}
 button{font:inherit;color:inherit;cursor:pointer;border:0;background:none;padding:0;border-radius:6px}
 .action{font-size:13px;color:var(--primary-color,#027c9f);font-weight:650;padding:5px 8px}
 button:focus-visible{outline:2px solid #ed9647;outline-offset:2px}
 .plot{display:flex;gap:3px;margin-top:17px;position:relative;background:repeating-linear-gradient(to top,transparent 0,transparent calc(25% - 1px),var(--border) calc(25% - 1px),var(--border) 25%) center 20px / 100% 132px no-repeat}
 .col{flex:1;min-width:0;text-align:center;display:flex;align-items:center;flex-direction:column;position:relative}
 .track{height:132px;width:100%;display:flex;align-items:flex-end;justify-content:center}
 .bar{width:82%;max-width:41px;min-height:3px;border-radius:5px 5px 2px 2px;background:var(--accent)}
 .month{--accent:var(--mint)}.month .bar{width:100%;border-radius:3px}
 .partial{background:repeating-linear-gradient(135deg,var(--accent) 0 4px,transparent 4px 7px),color-mix(in srgb,var(--accent) 28%,transparent)}
 .empty{background:var(--border);height:5px!important;min-height:5px}
 .caption{height:20px;font-variant-numeric:tabular-nums;font-size:11px;white-space:nowrap;font-weight:650}
 .tick{height:21px;padding-top:6px;font-size:11px;color:var(--muted);white-space:nowrap}
 .col:hover,.col[aria-pressed=true]{background:color-mix(in srgb,var(--accent) 10%,transparent)}
 .col[aria-pressed=true] .bar{outline:2px solid currentColor;outline-offset:1px}
 .col[aria-pressed=true] .tick{color:inherit;font-weight:800}
 .legend{justify-content:flex-start;font-size:12px;gap:16px;color:var(--muted);padding-top:14px}
 .legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}
 .hourly .plot{margin-top:8px;--accent:#487ccd}
 .hourly .track{height:92px}.hourly .plot{background-size:100% 92px}
 .hourly .bar{width:77%}.hourly .col:nth-child(n+2):nth-child(-n+5){--accent:#705cc5}
 .hourly .caption{font-size:10px}
 .tip{min-height:19px;margin-top:12px;color:var(--muted);font-size:13px}
 .night p,.hero p{font-size:14px;line-height:1.6}
 footer{padding:0 4px}
 @container(max-width:780px){main{padding:10px;gap:12px}.grid{grid-template-columns:1fr;gap:12px}section,.hero,.night{padding:18px}h1{font-size:23px}.value{font-size:56px}.hourly .caption{visibility:hidden}.plot{gap:2px}.month .tick{font-size:10px}.hourly .bar{width:88%}}
 @container(max-width:400px){.hero,.night,section{padding:15px}.chip{font-size:11px}.value{font-size:48px}.caption,.tick{font-size:10px}.muted{font-size:12px}.metric{font-size:26px}main{padding:6px}}
 `;
 const waves=`<svg viewBox="0 0 600 230" preserveAspectRatio="none" aria-hidden="true"><path fill="#4ce0f6" opacity=".18" d="M0 190 Q150 260 350 155 T670 83V240H0Z"/><path fill="#48dbfc" opacity=".2" d="M0 220 Q220 170 380 194 T650 100V250H0Z"/><path fill="none" stroke="#76e3f6" opacity=".45" d="M180 249 Q320 234 440 140 T660 116"/></svg>`;
 const moon=`<svg viewBox="0 0 480 230" preserveAspectRatio="xMaxYMid meet" aria-hidden="true"><g fill="#a1d5fa" opacity=".42"><path d="M400 68a42 42 0 1 0 40 57 42 42 0 0 1-40-57"/><circle cx="350" cy="65" r="2"/><circle cx="430" cy="85" r="2"/><circle cx="319" cy="125" r="1.5"/><path d="M331 84l2 7 7 2-7 2-2 7-2-7-7-2 7-2z"/></g></svg>`;
 class WaterCard extends HTMLElement{
   constructor(){super();this.attachShadow({mode:"open"});this.days=[]}
   setConfig(config){this.config=config;this.paint()}
   getCardSize(){return 16}
   set hass(hass){
     this.h=hass;
     const key=["sensor.thames_water_uk_last_successful_check","binary_sensor.thames_water_uk_portal_connection"].map(k=>hass.states[k]?.last_updated).join("-");
     if(this.key!==key){this.key=key;this.fetchData()}
   }
   connectedCallback(){if(this.h)this.fetchData();this.timer=setInterval(()=>this.fetchData(),1800000)}
   disconnectedCallback(){clearInterval(this.timer)}
   async fetchData(){
     if(this.busy||!this.h)return;
     this.busy=true;
     try{
       const id="thames_water_uk:consumption",now=Date.now();
       const data=await this.h.callWS({type:"recorder/statistics_during_period",start_time:new Date(now-65*D).toISOString(),statistic_ids:[id],period:"hour",types:["state"]});
       this.days=model(data[id]||[],now);this.failed=false;
     }catch{this.failed=true}
     finally{this.busy=false;this.paint()}
   }
   chart(list,kind,title,selected){
     const max=Math.max(1,...list.map(x=>x.v||0)),week=kind==="week",hour=kind==="hourly";
     const bars=list.map((x,i)=>{
       const pct=100*(x.v||0)/max;
       const when=hour?local.format(x.t).slice(-2)+":00 "+(new Date(x.t).getUTCHours()===x.hour?"GMT":"BST"):short(x.date);
       const label=when+" · "+(x.v==null?"No reading":num(x.v)+" L"+(!hour&&!x.full?" · "+x.n+" of "+x.hours.length+" hours":""));
       const tick=hour?(x.hour%3===0?String(x.hour).padStart(2,"0"):""):week?fmt(x.date,{weekday:"short"}):([0,5,10,15,20,25,29].includes(i)?String(+x.date.slice(-2)):"");
       return `<button class="col" title="${label}" data-label="${label}" aria-label="${label}" ${hour?"":'data-day="'+x.date+'" aria-pressed="'+(x.date===selected)+'"'}><span class="caption">${(week||hour)&&x.v!=null?num(x.v):""}</span><span class="track"><i class="bar ${x.v==null?"empty":!hour&&!x.full?"partial":""}" style="height:${pct}%"></i></span><span class="tick">${tick}</span></button>`;
     }).join("");
     const complete=list.filter(x=>x.full).length;
     const meta=hour?(valid(list)?num(total(list))+" L recorded · ":"")+valid(list)+" of "+list.length+" hours":fmt(list[0].date)+" – "+fmt(list.at(-1).date)+" · "+complete+" of "+list.length+" days complete";
     return `<section class="${kind}"><div class="row"><div><h2>${title}</h2><div class="muted">${meta}</div></div>${hour?'<button class="action" data-reset>Latest full day</button>':""}</div>
     ${hour?"":'<div class="metric">'+num(total(list))+' <small>L recorded</small></div>'}
     <div class="plot">${bars}</div>
     <div class="tip" aria-live="polite">${hour?"Select an hour to see its reading.":"Select a day to see hourly use."}</div>
     ${hour?"":'<div class="legend"><span><i style="background:var(--accent)"></i>Complete</span><span><i class="partial"></i>Partial</span><span><i class="empty"></i>Missing</span></div>'}
     </section>`;
   }
   paint(){
     const root=this.shadowRoot,days=this.days;
     const layout=html=>{root.innerHTML="<style>"+css+"</style><main>"+html+"</main>"};
     if(!days.length){layout('<section><h2>Water usage</h2><p>'+(this.failed?"Could not read the Home Assistant recorder.":this.busy||!this.h?"Loading hourly readings…":"No readings received in the last 65 days.")+'</p><button class="action" data-refresh>Check again</button></section>');root.querySelector("button").onclick=()=>this.fetchData();return}
     const last=days.at(-1),recent=days.slice().reverse(),full=recent.find(x=>x.full);
     const day=days.find(x=>x.date===this.date)||full||last;
     const night=x=>x.hours.filter(h=>h.hour>=1&&h.hour<5);
     const n=recent.find(x=>night(x).every(h=>h.v!=null)),nh=n?night(n):[];
     let run=0,peak=0;for(const h of nh){run=h.v>0?run+1:0;peak=Math.max(peak,run)}
     const now=Date.now(),latest=last.hours.filter(x=>x.v!=null).at(-1);
     const connected=this.h.states["binary_sensor.thames_water_uk_portal_connection"]?.state==="on";
     const lag=now-latest.t>48*H;
     const message=this.failed?"Recorder unavailable. Showing the last saved readings.":!connected?"Portal connection unavailable. Showing saved readings.":lag?"Readings are delayed. More recent nights are still unconfirmed.":"";
     layout(`<header><h1>Water usage</h1><span class="muted">Thames Water UK &nbsp; · &nbsp; Latest reading ${short(last.date)}, ${local.format(latest.t).slice(-2)}:00</span></header>
       ${message?'<div class="notice">'+message+'</div>':""}
       <div class="grid"><section class="hero">${waves}<div class="row"><span class="eyebrow">Daily usage</span><span class="chip">${day===full?"Latest full day":day.full?"Complete day":day.n?"Partial day":"No readings"}</span></div>
       <div class="value">${day.v==null?"—":num(day.v)} <small>L</small></div><p><b>${fmt(day.date,{weekday:"long",day:"numeric",month:"long"})}</b></p><p>${day.n} of ${day.hours.length} hours recorded</p></section>
       <section class="night">${moon}<div class="row"><span class="eyebrow">Overnight watch</span><span class="chip">01:00 – 05:00</span></div><div class="value">${n?num(total(nh)):"—"} <small>L</small></div><p><b>${n?"Latest full night · "+short(n.date):"No complete night"}</b></p><p>${peak>=3?"Possible leak · "+peak+" consecutive hours":peak?"Water used in "+nh.filter(x=>x.v>0).length+" of "+nh.length+" hours":n?"No recorded use":"Waiting for readings"}</p></section></div>
       <div class="grid">${this.chart(days.slice(-7),"week","Weekly usage",day.date)}${this.chart(days,"month","Monthly usage",day.date)}</div>
       ${this.chart(day.hours,"hourly","Hourly usage · "+short(day.date),day.date)}
       <footer><span>All times UK local. Totals include only recorded litres.</span><button class="action" data-refresh>Refresh from Home Assistant ↻</button></footer>`);
     const update=el=>{el.closest("section").querySelector(".tip").textContent=el.dataset.label};
     root.querySelectorAll(".col").forEach(el=>{
       el.onfocus=el.onmouseenter=()=>update(el);
       el.onclick=()=>{
         if(!el.dataset.day){update(el);return}
         const kind=el.closest("section").className;
         this.date=el.dataset.day;this.paint();
         const selected=root.querySelector("."+kind+' [aria-pressed=true]');selected.focus({preventScroll:true});update(selected);
         if(this.getBoundingClientRect().width<781)root.querySelector(".hourly").scrollIntoView({block:"nearest"});
       }
     });
     root.querySelector("[data-reset]").onclick=()=>{this.date=null;this.paint()};
     root.querySelector("[data-refresh]").onclick=()=>this.fetchData();
   }
 }
 customElements.define(tag,WaterCard);
 window.customCards=window.customCards||[];
 window.customCards.push({type:tag,name:"Thames Water UK usage",description:"Daily, weekly, monthly and overnight meter readings"});
})();
