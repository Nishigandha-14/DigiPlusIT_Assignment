const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
let cache={};
async function api(path){const r=await fetch('/api/'+path);const d=await r.json();if(!r.ok)throw Error(d.error||'API error');if(d.handover_ref!=='NOC-5149')throw Error('Invalid handover reference');return d}
function esc(s){return String(s??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function fmtDate(s){return s?new Date(s).toLocaleString('en-IN',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'UTC'}):'—'}
function showToast(t){const x=$('#toast');x.textContent=t;x.classList.add('show');setTimeout(()=>x.classList.remove('show'),2300)}
function table(headers,rows){return `<table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.length?rows.join(''):`<tr><td colspan="${headers.length}" style="text-align:center;padding:30px;color:#9aa4b3">No records found</td></tr>`}</tbody></table>`}
function incidentRows(items){return items.map(x=>`<tr><td><strong>${esc(x.site_id)}</strong></td><td>${fmtDate(x.start)}</td><td>${fmtDate(x.end)}</td><td>${x.duration_min} min</td><td>${x.cells.map(esc).join(', ')}</td><td><span class="status ${x.classification.toLowerCase()}">${x.classification}</span></td><td>${x.tickets.join(', ')||'—'}</td><td><button class="investigate-btn" data-incident-id="${x.id}">Investigate →</button></td></tr>`)}
async function loadOverview(){
 const d=await api('summary');cache.summary=d;
 try{await loadTopology()}catch(topologyError){console.warn('Topology could not load:',topologyError)}
 $('#traffic').textContent=d.total_traffic_gb.toLocaleString('en-IN',{maximumFractionDigits:2})+' GB';
 $('#unplanned').textContent=d.unplanned_incidents;
 $('#sleeping').textContent=d.sleeping_suspects;
 $('#prb').textContent=d.avg_prb_util.toFixed(2)+'%';
 $('#incident-count').textContent=d.unplanned_incidents;
 $('#sleep-count').textContent=d.sleeping_suspects;
 $('#vendor-list').innerHTML=d.vendors.map((v,i)=>`<div class="vendor-row"><span>${v.vendor}</span><div class="bar"><i style="width:${(v.cells/Math.max(d.total_cells,1))*100}%"></i></div><strong>${v.cells}</strong></div>`).join('');
 drawTraffic(d.hourly_traffic);
 const inc=(await api('incidents')).incidents.slice(0,5);
 $('#overview-incidents').innerHTML=table(['SITE','START','END','DURATION','CELLS','TYPE','CHANGE TICKET','INVESTIGATION'],incidentRows(inc));
}
function drawTraffic(data){
 const c=$('#traffic-chart'),ctx=c.getContext('2d'),w=c.clientWidth,h=c.clientHeight,ratio=devicePixelRatio||1;
 c.width=w*ratio;c.height=h*ratio;ctx.scale(ratio,ratio);ctx.clearRect(0,0,w,h);
 const vals=data.map(x=>x.gb),max=Math.max(...vals,0.01),left=34,right=8,top=10,bottom=26,pw=w-left-right,ph=h-top-bottom;
 ctx.font='9px DM Sans';ctx.fillStyle='#9aa4b3';ctx.strokeStyle='#edf0f5';ctx.lineWidth=1;
 for(let i=0;i<4;i++){let y=top+ph*i/3;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(w-right,y);ctx.stroke();ctx.fillText((max*(1-i/3)).toFixed(1),2,y+3)}
 const step=pw/Math.max(data.length,1),bw=Math.max(2,step*.62);
 vals.forEach((v,i)=>{let bh=v/max*(ph-5),x=left+i*step+(step-bw)/2,y=top+ph-bh;ctx.fillStyle=i>data.length-8?'#e5a84d':'#7393f4';ctx.beginPath();ctx.roundRect(x,y,bw,bh,2);ctx.fill()});
 ctx.fillStyle='#9aa4b3';[0,Math.floor(data.length/2),data.length-1].forEach(i=>{if(data[i])ctx.fillText(data[i].hour.slice(5,13),left+i*step,h-7)});
}
async function loadIncidents(){const d=await api('incidents');cache.incidents=d.incidents;renderIncidents()}
function renderIncidents(){let f=$('#incident-filter').value;let a=cache.incidents.filter(x=>f==='ALL'||x.classification===f);$('#incident-table').innerHTML=table(['SITE','START (UTC)','END (UTC)','DURATION','AFFECTED CELLS','CLASSIFICATION','CHANGE TICKET','ACTION'],incidentRows(a))}
async function loadIncidentDetail(id){
 const panel=$('#investigation-panel'),content=$('#investigation-content');
 panel.hidden=false;content.innerHTML='<p class="loading-note">Loading incident evidence…</p>';
 panel.scrollIntoView({behavior:'smooth',block:'start'});
 try{
  const d=await api(`incidents/${id}`),x=d.incident,a=d.analysis;
  $('#investigation-title').textContent=`${x.site_id} · Incident #${x.id}`;
  $('#investigation-subtitle').textContent=`${fmtDate(x.start)} to ${fmtDate(x.end)} (UTC) · ${x.duration_min} minutes`;
  const cellCards=d.cell_details.map(c=>`<div class="detail"><small>${esc(c.cell_id)} · ${esc(c.vendor||'Vendor unknown')}</small><b>${esc(c.cluster||'—')}</b><span>${esc(c.band_mhz)} MHz · ${esc(c.status)}</span></div>`).join('');
  const maint=d.maintenance.length?d.maintenance.map(m=>`<tr><td>${esc(m.ticket)}</td><td>${esc(m.activity)}</td><td>${fmtDate(m.start_utc)}</td><td>${fmtDate(m.end_utc)}</td></tr>`).join(''):'<tr><td colspan="4">No maintenance window overlaps this incident.</td></tr>';
  const byCell={};d.timeline.forEach(r=>(byCell[r.cell_id]??=[]).push(r));
  const timelineRows=d.timeline.map(r=>{const inIncident=r.ts>=x.start&&r.ts<x.end;return `<tr class="${inIncident?'incident-period':''}"><td>${esc(r.cell_id)}</td><td>${fmtDate(r.ts)}</td><td>${r.avail_sec===0?'<span class="status unplanned">DOWN</span>':r.avail_sec==null?'—':'Available'}</td><td>${((r.volume_bytes||0)/1e6).toFixed(3)} MB</td><td>${r.prb_util==null?'—':Number(r.prb_util).toFixed(2)+'%'}</td><td>${r.rrc_conn??'—'}</td><td>${r.drop_calls??'—'} / ${r.call_attempts??'—'}</td></tr>`}).join('');
  content.innerHTML=`<div class="investigation-kpis"><div class="detail"><small>CLASSIFICATION</small><b><span class="status ${x.classification.toLowerCase()}">${x.classification}</span></b></div><div class="detail"><small>DOWN READINGS IN INCIDENT</small><b>${a.down_readings_during_incident}</b></div><div class="detail"><small>TRAFFIC DURING INCIDENT</small><b>${a.traffic_gb_during_incident.toFixed(4)} GB</b></div><div class="detail"><small>AVERAGE PRB DURING INCIDENT</small><b>${a.average_prb_during_incident==null?'—':a.average_prb_during_incident+'%'}</b></div></div>
  <h4 class="investigation-heading">Affected cells</h4><div class="investigation-cells">${cellCards||'<p>No cell metadata available.</p>'}</div>
  <div class="reason-box"><strong>Classification explanation</strong><p>${esc(a.classification_reason)}</p><small>Matched tickets: ${x.tickets.length?x.tickets.map(esc).join(', '):'None'}</small></div>
  <h4 class="investigation-heading">Maintenance windows</h4><div class="table-wrap">${table(['TICKET','ACTIVITY','START (UTC)','END (UTC)'],[maint])}</div>
  <h4 class="investigation-heading">Cell timeline · 1 hour before and after</h4><p class="timeline-help">Rows shaded in amber fall inside the incident interval. Traffic is the calculated 5-minute downlink volume.</p><div class="table-wrap timeline-table">${table(['CELL','TIME (UTC)','AVAILABILITY','TRAFFIC','PRB','RRC','DROPS / ATTEMPTS'],timelineRows)}</div>`;
 }catch(e){content.innerHTML=`<p class="error-note">${esc(e.message)}</p>`;showToast(e.message)}
}
async function loadSleeping(){const d=await api('sleeping');cache.sleeping=d.suspects;$('#sleep-table').innerHTML=table(['CELL','SITE','START','END','ZERO INTERVALS','YESTERDAY BASELINE','EVIDENCE'],d.suspects.map(x=>`<tr><td><strong>${esc(x.cell_id)}</strong></td><td>${esc(x.site_id)}</td><td>${fmtDate(x.start_utc)}</td><td>${fmtDate(x.end_utc)}</td><td>${x.zero_intervals}</td><td>${(x.baseline_bytes/1e6).toFixed(2)} MB</td><td>${esc(x.evidence)}</td></tr>`))}
async function loadCells(){const q=encodeURIComponent($('#cell-search').value),v=encodeURIComponent($('#vendor-filter').value);const d=await api(`cells?q=${q}&vendor=${v}`);$('#cell-table').innerHTML=table(['CELL ID','SITE','CLUSTER','VENDOR','BAND','STATUS','TRAFFIC (GB)','AVG PRB','DOWN SLOTS'],d.cells.map(x=>`<tr><td><strong>${esc(x.cell_id)}</strong></td><td>${esc(x.site_id)}</td><td>${esc(x.cluster)}</td><td>${esc(x.vendor)}</td><td>${x.band_mhz} MHz</td><td><span class="status ${x.status==='active'?'available':'planned'}">${esc(x.status)}</span></td><td>${Number(x.traffic_gb).toFixed(3)}</td><td>${x.avg_prb==null?'—':Number(x.avg_prb).toFixed(2)+'%'}</td><td>${x.down_slots||0}</td></tr>`))}
async function loadPipeline(){const d=await api('pipeline'),p=d.pipeline;const vals=[['Rows received',p.rows_ingested],['Unique readings',p.unique_readings],['Duplicates removed',p.duplicates_removed],['Cells in inventory',p.cells],['Worker processes',p.workers],['Processing time',p.duration_seconds+' sec'],['Traffic records',p.traffic_records],['Completed',p.completed_at?new Date(p.completed_at).toLocaleString():'—'],['Handover reference','NOC-5149']];$('#pipeline-details').innerHTML=vals.map(x=>`<div class="detail"><small>${x[0]}</small><b>${esc(x[1])}</b></div>`).join('')}
async function loadHeatmap(){
 const d=await api('heatmap');cache.heat=d;renderHeatmap();
}
function renderHeatmap(){
 const d=cache.heat;if(!d)return;const q=$('#heat-search').value.toLowerCase(),indices=d.cells.map((c,i)=>({c,i})).filter(x=>!q||x.c.toLowerCase().includes(q));
 const cw=2,ch=2,canvas=$('#heat-canvas'),ctx=canvas.getContext('2d');canvas.width=d.times.length*cw;canvas.height=Math.max(indices.length*ch,20);ctx.fillStyle='#e9edf3';ctx.fillRect(0,0,canvas.width,canvas.height);
 const colors=['#e9edf3','#edb84f','#e15e69','#31b98b'];
 indices.forEach((o,row)=>{const vals=d.matrix[o.i];for(let x=0;x<vals.length;x++){ctx.fillStyle=colors[vals[x]];ctx.fillRect(x*cw,row*ch,cw,ch)}});
 $('#heat-meta').textContent=`${indices.length} of ${d.cells.length} cells · ${d.times.length} intervals · 48 hours`;
 canvas.title='Rows: cells sorted by ID. Columns: 5-minute intervals.';
}

// Telecom-style logical topology. Nodes are derived from the existing cell inventory;
// their positions are schematic, not real-world geographic coordinates.
let topology={cells:[],nodes:[],scale:1,filter:'ALL',hits:[]};
async function loadTopology(){
 const [cellData,summary,incidents,sleeping]=await Promise.all([api('cells'),api('summary'),api('incidents'),api('sleeping')]);
 topology.cells=cellData.cells;
 const sites=new Map();
 topology.cells.forEach(c=>{if(!sites.has(c.site_id))sites.set(c.site_id,[]);sites.get(c.site_id).push(c)});
 const downCells=topology.cells.filter(c=>Number(c.down_slots||0)>0).length;
 $('#map-total-cells').textContent=summary.total_cells;
 $('#map-total-sites').textContent=sites.size;
 $('#map-down-cells').textContent=downCells;
 $('#map-sleep-cells').textContent=sleeping.suspects.length;
 $('#map-unplanned').textContent=summary.unplanned_incidents;
 $('#map-planned').textContent=summary.planned_incidents;
 $('#map-sleeping-alerts').textContent=sleeping.suspects.length;
 $('#topology-count').textContent=`${sites.size} sites · ${topology.cells.length} cells`;
 topology.siteGroups=[...sites.entries()].map(([site,cells],i)=>({site,cells,index:i}));
 drawTopology();
}
function topologyColor(c){return c.status==='decommissioned'?'#8b98a8':Number(c.down_slots||0)>0?'#e8aa45':'#35c9c0'}
function drawTopology(){
 const canvas=$('#topology-canvas');if(!canvas)return;const box=canvas.parentElement,w=box.clientWidth,h=box.clientHeight,ratio=window.devicePixelRatio||1;
 canvas.width=w*ratio;canvas.height=h*ratio;canvas.style.width=w+'px';canvas.style.height=h+'px';
 const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);
 ctx.fillStyle='#0a1724';ctx.fillRect(0,0,w,h);
 // Subtle engineering-grid background.
 ctx.strokeStyle='rgba(94,153,174,.10)';ctx.lineWidth=1;for(let x=0;x<w;x+=34){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,h);ctx.stroke()}for(let y=0;y<h;y+=34){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke()}
 const groups=topology.siteGroups||[],cols=Math.max(1,Math.ceil(Math.sqrt(groups.length*w/Math.max(h,1)))),rows=Math.ceil(groups.length/cols);
 const positions=groups.map((g,i)=>({g,x:35+(i%cols)*(w-70)/Math.max(cols-1,1),y:35+Math.floor(i/cols)*(h-70)/Math.max(rows-1,1)}));
 const query=($('#topology-search')?.value||'').trim().toLowerCase(),filter=topology.filter;
 const visible=positions.filter(p=>!query||p.g.site.toLowerCase().includes(query)||p.g.cells.some(c=>c.cell_id.toLowerCase().includes(query)));
 const hubs=new Map(visible.map(p=>[p.g.site,p]));topology.hits=[];
 // Cluster backbone links.
 const clusterCenters=new Map();visible.forEach(p=>{const cl=p.g.cells[0]?.cluster||'Cluster';if(!clusterCenters.has(cl))clusterCenters.set(cl,{x:0,y:0,n:0});const q=clusterCenters.get(cl);q.x+=p.x;q.y+=p.y;q.n++});
 clusterCenters.forEach((v,cl)=>{v.x/=v.n;v.y/=v.n;ctx.beginPath();ctx.arc(v.x,v.y,7,0,Math.PI*2);ctx.fillStyle='#173d50';ctx.fill();ctx.strokeStyle='#2d8195';ctx.stroke();ctx.fillStyle='rgba(171,213,224,.7)';ctx.font='9px Arial';ctx.fillText(cl,v.x+9,v.y-8)});
 // Links from each site to its cluster hub.
 visible.forEach(p=>{const cl=p.g.cells[0]?.cluster||'Cluster',hub=clusterCenters.get(cl);if(hub){ctx.beginPath();ctx.moveTo(hub.x,hub.y);ctx.lineTo(p.x,p.y);ctx.strokeStyle='rgba(65,174,196,.23)';ctx.lineWidth=1;ctx.stroke()}});
 visible.forEach(p=>{
  const siteFault=p.g.cells.some(c=>Number(c.down_slots||0)>0),siteDown=p.g.cells.every(c=>c.status==='decommissioned');
  const siteColor=siteDown?'#8b98a8':siteFault?'#e8aa45':'#4cc9d6';
  if(filter!=='CELLS'){
   ctx.beginPath();ctx.arc(p.x,p.y,filter==='SITES'?7:5,0,Math.PI*2);ctx.fillStyle=siteColor;ctx.shadowColor=siteColor;ctx.shadowBlur=10;ctx.fill();ctx.shadowBlur=0;
   ctx.strokeStyle='rgba(215,248,255,.7)';ctx.lineWidth=1;ctx.stroke();
   if(filter==='SITES'){ctx.fillStyle='#c6e5ed';ctx.font='9px Arial';ctx.fillText(p.g.site,p.x+9,p.y-8)}
   topology.hits.push({x:p.x,y:p.y,r:11,type:'site',data:p.g});
  }
  if(filter==='ALL'||filter==='CELLS'||filter==='FAULTS'){
   p.g.cells.forEach((c,j)=>{if(filter==='FAULTS'&&!(Number(c.down_slots||0)>0||c.status==='decommissioned'))return;
    const a=(Math.PI*2*j/Math.max(p.g.cells.length,1))-.8,rad=filter==='CELLS'?12:9,nx=p.x+Math.cos(a)*rad,ny=p.y+Math.sin(a)*rad,col=topologyColor(c);
    ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(nx,ny);ctx.strokeStyle='rgba(76,201,214,.28)';ctx.lineWidth=1;ctx.stroke();ctx.beginPath();ctx.arc(nx,ny,filter==='CELLS'?4:3,0,Math.PI*2);ctx.fillStyle=col;ctx.shadowColor=col;ctx.shadowBlur=5;ctx.fill();ctx.shadowBlur=0;
    topology.hits.push({x:nx,y:ny,r:8,type:'cell',data:c});
   });
  }
 });
 $('#topology-count').textContent=`${visible.length} sites shown · ${topology.cells.length} cells total`;
}
function selectTopologyNode(hit){const el=$('#topology-detail');if(hit.type==='site'){const g=hit.data,down=g.cells.filter(c=>Number(c.down_slots||0)>0).length;el.innerHTML=`<small>SITE / ${esc(g.cells[0]?.cluster||'—')}</small><b>${esc(g.site)}</b><p>${g.cells.length} cells · ${down} with down intervals · ${esc(g.cells[0]?.vendor||'Multiple vendors')}</p><div class="selected-tags">${g.cells.map(c=>`<span>${esc(c.cell_id)}</span>`).join('')}</div>`;}else{const c=hit.data;el.innerHTML=`<small>CELL / ${esc(c.cluster)}</small><b>${esc(c.cell_id)}</b><p>Site ${esc(c.site_id)} · ${esc(c.vendor)} · ${c.band_mhz} MHz</p><div class="selected-tags"><span>${esc(c.status)}</span><span>${Number(c.down_slots||0)} down intervals</span><span>${Number(c.traffic_gb||0).toFixed(3)} GB traffic</span></div>`;}}
$('#topology-canvas')?.addEventListener('click',e=>{const r=e.currentTarget.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;let best=null,dist=Infinity;topology.hits.forEach(h=>{const d=Math.hypot(h.x-x,h.y-y);if(d<h.r+4&&d<dist){best=h;dist=d}});if(best)selectTopologyNode(best)});
$('#topology-search')?.addEventListener('input',drawTopology);
$('#topology-filters')?.addEventListener('click',e=>{const b=e.target.closest('[data-map-filter]');if(!b)return;topology.filter=b.dataset.mapFilter;$$('[data-map-filter]').forEach(x=>x.classList.toggle('selected',x===b));drawTopology()});
$('#topology-reset')?.addEventListener('click',()=>{$('#topology-search').value='';topology.filter='ALL';$$('[data-map-filter]').forEach(x=>x.classList.toggle('selected',x.dataset.mapFilter==='ALL'));drawTopology();$('#topology-detail').innerHTML='<small>SELECTED NETWORK ELEMENT</small><b>Choose a site or cell</b><p>Click a node on the topology to inspect its inventory details.</p>'});
$('#map-zoom-in')?.addEventListener('click',()=>showToast('Topology is fitted to the panel; use search and filters to focus the view.'));
$('#map-zoom-out')?.addEventListener('click',()=>showToast('Topology is fitted to the panel; use search and filters to focus the view.'));

const pageTitles={overview:'Network overview',incidents:'Incident log',heatmap:'Cell availability map',sleeping:'Sleeping cell intelligence',cells:'Cell inventory',pipeline:'Data pipeline'};
async function navigate(page){
 $$('.page').forEach(x=>x.classList.remove('active'));$('#page-'+page).classList.add('active');
 $$('.nav').forEach(x=>x.classList.toggle('active',x.dataset.page===page));$('#page-title').textContent=pageTitles[page];
 try{if(page==='incidents')await loadIncidents();if(page==='sleeping')await loadSleeping();if(page==='cells')await loadCells();if(page==='heatmap')await loadHeatmap();if(page==='pipeline')await loadPipeline()}catch(e){showToast(e.message)}
}
$$('.nav').forEach(b=>b.addEventListener('click',()=>navigate(b.dataset.page)));
$$('[data-goto]').forEach(b=>b.addEventListener('click',()=>navigate(b.dataset.goto)));
$('#refresh').addEventListener('click',async()=>{try{await loadOverview();showToast('Dashboard refreshed')}catch(e){showToast(e.message)}});
$('#incident-filter').addEventListener('change',renderIncidents);
$('#incident-table').addEventListener('click',e=>{const b=e.target.closest('[data-incident-id]');if(b)loadIncidentDetail(b.dataset.incidentId)});
$('#overview-incidents').addEventListener('click',e=>{const b=e.target.closest('[data-incident-id]');if(b){navigate('incidents').then(()=>loadIncidentDetail(b.dataset.incidentId))}});
$('#close-investigation').addEventListener('click',()=>{$('#investigation-panel').hidden=true});
let cellSearchTimer;
$('#cell-search').addEventListener('input',()=>{clearTimeout(cellSearchTimer);cellSearchTimer=setTimeout(()=>loadCells().catch(e=>showToast(e.message)),250)});
$('#vendor-filter').addEventListener('change',()=>loadCells().catch(e=>showToast(e.message)));
$('#heat-search').addEventListener('input',renderHeatmap);
window.addEventListener('resize',()=>{if(cache.summary)drawTraffic(cache.summary.hourly_traffic);if(topology.cells.length)drawTopology()});
(async()=>{try{await loadOverview()}catch(e){showToast(e.message)}})();
