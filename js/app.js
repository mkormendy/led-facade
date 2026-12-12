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


const P=['P1','P2','P3','P4','P5'];const tasks=['Confirm lightweight PVC product class and remaining stock','Verify final upper and lower rails and common level datum','String panels and count actual visible and hidden pixels','Verify physical data order and side returns','Test IDC fit, contact resistance and full-white current','Measure voltage drop at farthest pixel','Determine isolated power zones and fuse ratings','Confirm controller count, connector ratings and mounting holes','Generate WLED ledmap.json and keep hidden pixels black','Test diagonal candy stripes and seasonal removal'];let state={rows:recordedPixelRows(),checks:{},notes:''};try{let s=localStorage.getItem('facade-led-v1');if(s)state=JSON.parse(s)}catch(e){};const $=id=>document.getElementById(id);function save(){state.notes=$('notes').value;try{localStorage.setItem('facade-led-v1',JSON.stringify(state))}catch(e){}}

function pixelGroups() {
  const groups = new Map(P.map(panel => [panel, []]));
  state.rows.forEach((row, index) => {
    const panel = P.includes(row.panel) ? row.panel : "";
    if (!groups.has(panel)) groups.set(panel, []);
    groups.get(panel).push({ row, index });
  });
  return groups;
}

function panelSummary(entries, panel) {
  if (!entries.length) return "Visible: — · Concealed: — · Physical: —";
  const rows = entries.map(entry => entry.row);
  const known = value => value !== "" && value != null && Number.isFinite(Number(value));
  const visibleCounts = rows.map(row => row.visible).filter(known);
  const concealedCounts = rows.flatMap(row => [row.before, row.after]).filter(known);
  const sum = counts => counts.reduce((total, count) => total + Number(count), 0);
  const visible = sum(visibleCounts);
  const concealed = sum(concealedCounts);
  const visibleLabel = visibleCounts.length ? visible : "Pending";
  const concealedLabel = concealedCounts.length ? concealed : "Pending";
  const physical = visibleCounts.length || concealedCounts.length ? visible + concealed : "Pending";
  const incomplete = panel === "P2" || visibleCounts.length !== rows.length ||
    concealedCounts.length !== rows.length * 2;
  return "Visible: " + visibleLabel + " · Concealed: " + concealedLabel +
    " · Physical: " + physical + (incomplete && physical !== "Pending" ? " recorded so far" : "");
}

function totals() {
  let visible = 0, concealed = 0, injections = 0;
  state.rows.forEach(row => {
    visible += +row.visible || 0;
    concealed += (+row.before || 0) + (+row.after || 0);
    injections += row.inject ? 1 : 0;
  });
  $("totals").textContent = state.rows.length + " columns · " + visible + " visible · " +
    concealed + " recorded concealed · " + (visible + concealed) + " recorded physical · " +
    injections + " marked injection points (" + injections * 2 + " IDCs)";
  for (const [panel, entries] of pixelGroups()) {
    const summary = $("pixel-summary-" + (panel || "unassigned"));
    if (summary) summary.textContent = panelSummary(entries, panel);
  }
}

function pixelRow(row, index) {
  const tr = document.createElement("tr");

  function field(key, type, options = []) {
    const cell = document.createElement("td");
    const input = document.createElement(type === "select" ? "select" : "input");
    const label = key + " column " + (index + 1);
    if (type === "select") {
      options.forEach(value => input.add(new Option(value, value)));
    } else {
      input.type = type;
      if (type === "number") {
        input.min = 0;
        input.step = 1;
      }
    }
    if (type === "checkbox") input.checked = Boolean(row[key]);
    else input.value = row[key] ?? "";
    input.setAttribute("aria-label", label);
    input.onchange = () => {
      row[key] = type === "checkbox" ? input.checked
        : type === "number" && input.value !== "" ? Math.max(0, Math.floor(+input.value || 0))
        : input.value;
      save();
      if (key === "panel" || key === "column") {
        render();
        $("entries").querySelector('[aria-label="' + label + '"]')?.focus();
      } else {
        totals();
      }
    };
    cell.append(input);
    tr.append(cell);
  }

  field("panel", "select", P);
  field("column", "number");
  field("direction", "select", ["Down", "Up"]);
  ["visible", "before", "after", "lowest"].forEach(key => field(key, "number"));
  field("inject", "checkbox");
  const cell = document.createElement("td");
  const remove = document.createElement("button");
  remove.textContent = "Remove";
  remove.onclick = () => {
    state.rows.splice(index, 1);
    save();
    render();
  };
  cell.append(remove);
  tr.append(cell);
  return tr;
}

function render() {
  const table = $("entries");
  table.querySelectorAll("tbody").forEach(group => group.remove());
  for (const [panel, entries] of pixelGroups()) {
    const group = document.createElement("tbody");
    const headingRow = document.createElement("tr");
    headingRow.className = "pixel-group-heading";
    const heading = document.createElement("th");
    heading.scope = "rowgroup";
    heading.colSpan = 9;
    const panelName = panel ? "Panel " + panel.slice(1) : "Unassigned panel";
    heading.textContent = panelName + (panel === "P2" ? " — Partial" : "");
    const summary = document.createElement("span");
    summary.id = "pixel-summary-" + (panel || "unassigned");
    summary.className = "pixel-group-summary";
    heading.append(summary);
    headingRow.append(heading);
    group.append(headingRow);
    if (!entries.length) {
      const row = document.createElement("tr");
      const empty = document.createElement("td");
      empty.colSpan = 9;
      empty.textContent = "No counts recorded";
      row.append(empty);
      group.append(row);
    }
    entries.sort((a, b) => Number(a.row.column) - Number(b.row.column));
    entries.forEach(({ row, index }) => group.append(pixelRow(row, index)));
    table.append(group);
  }
  totals();
}

function download(name,data,type){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}$('add').onclick=()=>{let prev=state.rows.at(-1);state.rows.push({panel:prev?.panel||'P1',column:prev?prev.column+1:1,direction:prev?.direction==='Down'?'Up':'Down',visible:0,before:0,after:0,lowest:0,inject:false});save();render()};$('export').onclick=()=>{save();download('facade-project-state.json',JSON.stringify(state,null,2),'application/json')};$('csv').onclick=()=>download('facade-pixels.csv','panel,column,direction,visible,hidden_before,hidden_after,lowest_row,injection_after\n'+state.rows.map(r=>[r.panel,r.column,r.direction,r.visible,r.before,r.after,r.lowest,r.inject].join(',')).join('\n'),'text/csv');$('import').onchange=async e=>{try{let s=JSON.parse(await e.target.files[0].text());if(!Array.isArray(s.rows)||!s.checks||typeof s.notes!=='string')throw Error();state=s;init();save()}catch(e){alert('Invalid project JSON')}};function init(){$('notes').value=state.notes;$('checks').replaceChildren();tasks.forEach((t,i)=>{let l=document.createElement('label');l.className='check';let c=document.createElement('input');c.type='checkbox';c.checked=!!state.checks[i];c.onchange=()=>{state.checks[i]=c.checked;save()};l.append(c,document.createTextNode(t));$('checks').append(l)});render()}$('notes').oninput=save;$('load-recorded').onclick=loadMissingRecordedRows;function load(){let w=Math.max(0,+$('count').value)*Math.max(0,+$('watts').value);$('load').textContent=w.toFixed(1)+' W / '+(w/12).toFixed(2)+' A'}$('count').oninput=$('watts').oninput=load;init();load();
