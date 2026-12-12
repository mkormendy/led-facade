const panelOneRuns = [
  [2, 29], [31, 58], [60, 87], [89, 116], [118, 145], [147, 174],
  [177, 204], [206, 234], [236, 264], [266, 294], [297, 326],
  [328, 357], [361, 390], [392, 421],
];

function recordedPixelRows() {
  const panelOne = panelOneRuns.map(([first, last], index) => ({
    panel: "P1",
    column: index + 1,
    direction: index % 2 ? "Up" : "Down",
    visible: last - first + 1,
    before: index === 0 ? first - 1 : 0,
    after: index + 1 < panelOneRuns.length ? panelOneRuns[index + 1][0] - last - 1 : 0,
    lowest: "",
    inject: false,
  }));
  const panelTwo = [1, 2].map(column => ({
    panel: "P2",
    column,
    direction: column === 1 ? "Down" : "Up",
    visible: 40,
    before: "",
    after: "",
    lowest: "",
    inject: false,
  }));
  return [...panelOne, ...panelTwo];
}

function loadMissingRecordedRows() {
  const key = row => row.panel + ":" + Number(row.column);
  const known = new Set(state.rows.map(key));
  const missing = recordedPixelRows().filter(row => !known.has(key(row)));
  state.rows.push(...missing);
  save();
  render();
  $("recorded-status").textContent = missing.length
    ? "Loaded " + missing.length + " recorded columns."
    : "All recorded columns are already present.";
}


const P=['P1','P2','P3','P4','P5'];const tasks=['Confirm lightweight PVC product class and remaining stock','Verify final upper and lower rails and common level datum','String panels and count actual visible and hidden pixels','Verify physical data order and side returns','Test IDC fit, contact resistance and full-white current','Measure voltage drop at farthest pixel','Determine isolated power zones and fuse ratings','Confirm controller count, connector ratings and mounting holes','Generate WLED ledmap.json and keep hidden pixels black','Test diagonal candy stripes and seasonal removal'];let state={rows:recordedPixelRows(),checks:{},notes:''};try{let s=localStorage.getItem('facade-led-v1');if(s)state=JSON.parse(s)}catch(e){};const $=id=>document.getElementById(id);function save(){state.notes=$('notes').value;try{localStorage.setItem('facade-led-v1',JSON.stringify(state))}catch(e){}}function totals(){let v=0,h=0,i=0;state.rows.forEach(r=>{v+=+r.visible||0;h+=(+r.before||0)+(+r.after||0);i+=r.inject?1:0});$('totals').textContent=`${state.rows.length} columns · ${v} visible · ${h} recorded hidden · ${v+h} recorded physical · ${i} marked injection points (${i*2} IDCs)`}function render(){let el=$('entries');el.replaceChildren();state.rows.forEach((r,i)=>{let tr=document.createElement('tr');function field(k,type,opts){let td=document.createElement('td'),x=document.createElement(type==='select'?'select':'input');if(type==='select'){opts.forEach(o=>{let z=document.createElement('option');z.value=z.textContent=o;x.append(z)})}else{x.type=type;if(type==='number'){x.min=0;x.step=1}}if(type==='checkbox')x.checked=!!r[k];else x.value=r[k];x.setAttribute('aria-label',k+' column '+(i+1));x.onchange=()=>{r[k]=type==='checkbox'?x.checked:type==='number'&&x.value!==''?Math.max(0,Math.floor(+x.value||0)):x.value;save();totals()};td.append(x);tr.append(td)}field('panel','select',P);field('column','number');field('direction','select',['Down','Up']);['visible','before','after','lowest'].forEach(k=>field(k,'number'));field('inject','checkbox');let td=document.createElement('td'),b=document.createElement('button');b.textContent='Remove';b.onclick=()=>{state.rows.splice(i,1);save();render()};td.append(b);tr.append(td);el.append(tr)});totals()}function download(name,data,type){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}$('add').onclick=()=>{let prev=state.rows.at(-1);state.rows.push({panel:prev?.panel||'P1',column:prev?prev.column+1:1,direction:prev?.direction==='Down'?'Up':'Down',visible:0,before:0,after:0,lowest:0,inject:false});save();render()};$('export').onclick=()=>{save();download('facade-project-state.json',JSON.stringify(state,null,2),'application/json')};$('csv').onclick=()=>download('facade-pixels.csv','panel,column,direction,visible,hidden_before,hidden_after,lowest_row,injection_after\n'+state.rows.map(r=>[r.panel,r.column,r.direction,r.visible,r.before,r.after,r.lowest,r.inject].join(',')).join('\n'),'text/csv');$('import').onchange=async e=>{try{let s=JSON.parse(await e.target.files[0].text());if(!Array.isArray(s.rows)||!s.checks||typeof s.notes!=='string')throw Error();state=s;init();save()}catch(e){alert('Invalid project JSON')}};function init(){$('notes').value=state.notes;$('checks').replaceChildren();tasks.forEach((t,i)=>{let l=document.createElement('label');l.className='check';let c=document.createElement('input');c.type='checkbox';c.checked=!!state.checks[i];c.onchange=()=>{state.checks[i]=c.checked;save()};l.append(c,document.createTextNode(t));$('checks').append(l)});render()}$('notes').oninput=save;$('load-recorded').onclick=loadMissingRecordedRows;function load(){let w=Math.max(0,+$('count').value)*Math.max(0,+$('watts').value);$('load').textContent=w.toFixed(1)+' W / '+(w/12).toFixed(2)+' A'}$('count').oninput=$('watts').oninput=load;init();load();
