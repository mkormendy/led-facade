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
    before: first - (index === 0 ? 0 : panelOneRuns[index - 1][1]) - 1,
    lowest: "",
    inject: false,
  }));
  const panelTwo = [1, 2].map(column => ({
    panel: "P2",
    column,
    direction: column === 1 ? "Down" : "Up",
    visible: 40,
    before: "",
    lowest: "",
    inject: false,
  }));
  return [...panelOne, ...panelTwo];
}

function loadMissingRecordedRows() {
  const key = row => row.panel + ":" + Number(row.column);
  const known = new Set(state.rows.map(key));
  const missing = recordedPixelRows().filter(row => !known.has(key(row)));
  for (const row of missing) carryHiddenBefore(row);
  state.rows.push(...missing);
  save();
  render();
  $("recorded-status").textContent = missing.length
    ? "Loaded " + missing.length + " recorded columns."
    : "All recorded columns are already present.";
}


const P=['P1','P2','P3','P4','P5'];const tasks=['Confirm lightweight PVC product class and remaining stock','Verify final upper and lower rails and common level datum','String panels and count actual visible and hidden pixels','Verify physical data order and side returns','Test IDC fit, contact resistance and full-white current','Measure voltage drop at farthest pixel','Determine isolated power zones and fuse ratings','Confirm controller count, connector ratings and mounting holes','Generate WLED ledmap.json and keep hidden pixels black','Test diagonal candy stripes and seasonal removal'];let state={rows:recordedPixelRows(),checks:{},notes:''};try{let s=localStorage.getItem('facade-led-v1');if(s){state=JSON.parse(s);migratePixelRows(state.rows)}}catch(e){};const $=id=>document.getElementById(id);function save(){state.notes=$('notes').value;try{localStorage.setItem('facade-led-v1',JSON.stringify(state))}catch(e){}}


function hasPixelCount(value) {
  return value !== "" && value != null && Number.isSafeInteger(Number(value)) && Number(value) >= 0;
}

function carryHiddenBefore(row) {
  const previous = state.rows.find(candidate =>
    candidate.panel === row.panel && Number(candidate.column) === Number(row.column) - 1 &&
    Number(candidate.trailingHidden) > 0
  );
  if (!previous) return;
  if (!hasPixelCount(row.before)) row.beforePending = true;
  row.before = previous.trailingHidden;
  delete previous.trailingHidden;
}

function migratePixelRows(rows) {
  const grouped = new Map();
  for (const row of rows) {
    if (!grouped.has(row.panel)) grouped.set(row.panel, []);
    grouped.get(row.panel).push(row);
  }
  for (const panelRows of grouped.values()) {
    panelRows.sort((a, b) => Number(a.column) - Number(b.column));
    panelRows.forEach((row, index) => {
      if (!Object.hasOwn(row, "after")) return;
      const successor = panelRows[index + 1];
      const adjacent = successor && Number(successor.column) === Number(row.column) + 1;
      if (adjacent) {
        const pending = !hasPixelCount(row.after) || !hasPixelCount(successor.before) || successor.beforePending;
        const count = (Number(row.after) || 0) + (Number(successor.before) || 0);
        successor.before = pending && count === 0 ? "" : count;
        if (pending && count > 0) successor.beforePending = true;
      } else if (Number(row.after) > 0) {
        row.trailingHidden = (Number(row.trailingHidden) || 0) + Number(row.after);
      }
      delete row.after;
    });
  }
}

function pixelAddresses(entries) {
  let address = 1;
  return entries.map(({ row }, index) => {
    const column = Number(row.column);
    const next = entries[index + 1]?.row;
    if (address === null || column !== index + 1 || (next && Number(next.column) === column) ||
        !hasPixelCount(row.before) || row.beforePending || !hasPixelCount(row.visible)) {
      address = null;
      return ["", ""];
    }
    const visible = Number(row.visible);
    const start = address + Number(row.before);
    const end = start + visible - 1;
    address = end + 1 + (Number(row.trailingHidden) || 0);
    return visible ? [start, end] : ["", ""];
  });
}


function addMissingProvisionalRows(onlyPanel) {
  const known = new Set(state.rows.map(row => row.panel + ":" + Number(row.column)));
  for (const table of document.querySelectorAll("[data-provisional-panel]")) {
    const panel = table.dataset.provisionalPanel;
    if (onlyPanel && panel !== onlyPanel) continue;
    for (const tr of table.querySelectorAll("tbody tr")) {
      const [columnCell, , directionCell, visibleCell, beforeCell] = tr.cells;
      const column = Number(columnCell.textContent);
      if ((panel === "P2" && column <= 2) || known.has(panel + ":" + column)) continue;
      const row = {
        panel, column, direction: directionCell.textContent,
        visible: Number(visibleCell.textContent), before: Number(beforeCell.textContent),
        lowest: "", inject: false, projected: true,
      };
      carryHiddenBefore(row);
      state.rows.push(row);
      known.add(panel + ":" + column);
    }
  }
  state.provisionalRowsAdded = true;
  state.panelFourRowsAdded = true;
}

function migrateProvisionalRows() {
  if (!state.provisionalRowsAdded) {
    addMissingProvisionalRows();
  } else {
    if (!state.panelFourRowsAdded) addMissingProvisionalRows("P4");
    if (!state.panelFiveRowsAdded) addMissingProvisionalRows("P5");
  }
  state.panelFiveRowsAdded = true;
}

function pixelGroups() {
  const groups = new Map(P.map(panel => [panel, []]));
  state.rows.forEach((row, index) => {
    const panel = P.includes(row.panel) ? row.panel : "";
    if (!groups.has(panel)) groups.set(panel, []);
    groups.get(panel).push({ row, index });
  });
  for (const entries of groups.values()) entries.sort((a, b) => Number(a.row.column) - Number(b.row.column));
  return groups;
}

function panelSummary(entries, panel) {
  if (!entries.length) return "Visible: — · Concealed: — · Physical: —";
  const rows = entries.map(entry => entry.row);
  const visibleCounts = rows.map(row => row.visible).filter(hasPixelCount);
  const concealedCounts = rows.map(row => row.before).filter(hasPixelCount);
  const sum = counts => counts.reduce((total, count) => total + Number(count), 0);
  const visible = sum(visibleCounts);
  const trailing = sum(rows.map(row => row.trailingHidden).filter(hasPixelCount));
  const concealed = sum(concealedCounts) + trailing;
  const visibleLabel = visibleCounts.length ? visible : "Pending";
  const concealedLabel = concealedCounts.length || trailing ? concealed : "Pending";
  const physical = visibleCounts.length || concealedCounts.length || trailing ? visible + concealed : "Pending";
  const projected = rows.some(row => row.projected);
  const incomplete = panel === "P2" || projected || visibleCounts.length !== rows.length ||
    concealedCounts.length !== rows.length || rows.some(row => row.beforePending);
  return "Visible: " + visibleLabel + " · Concealed: " + concealedLabel +
    " · Physical: " + physical + (incomplete && physical !== "Pending" ? (projected ? " estimated from rows" : " recorded so far") : "") +
    (trailing ? " · Includes " + trailing + " carried over after older worksheet rows" : "");
}

function totals() {
  let visible = 0, concealed = 0, injections = 0;
  state.rows.forEach(row => {
    visible += +row.visible || 0;
    concealed += (+row.before || 0) + (+row.trailingHidden || 0);
    injections += row.inject ? 1 : 0;
  });
  $("totals").textContent = state.rows.length + " columns · " + visible + " visible · " +
    concealed + " concealed · " + (visible + concealed) + " physical across worksheet rows · " +
    injections + " marked injection points (" + injections * 2 + " IDCs)";
  for (const [panel, entries] of pixelGroups()) {
    const summary = $("pixel-summary-" + (panel || "unassigned"));
    if (summary) summary.textContent = panelSummary(entries, panel);
    pixelAddresses(entries).forEach(([start, end], i) => {
      const index = entries[i].index;
      $("pixel-start-" + index).textContent = start === "" ? "—" : start;
      $("pixel-end-" + index).textContent = end === "" ? "—" : end;
    });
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
      if (key === "before") {
        delete row.beforePending;
        input.removeAttribute("aria-describedby");
        cell.querySelector(".muted")?.remove();
      }
      save();
      if (key === "panel" || key === "column") {
        render();
        $("entries").querySelector('[aria-label="' + label + '"]')?.focus();
      } else {
        totals();
      }
    };
    cell.append(input);
    if (key === "visible" && row.projected) {
      const basis = document.createElement("small");
      basis.className = "muted";
      basis.textContent = "Projected";
      cell.append(basis);
    }
    if (key === "before" && row.beforePending) {
      const pending = document.createElement("small");
      pending.id = "pixel-hidden-pending-" + index;
      pending.className = "muted";
      pending.textContent = "Partial count";
      input.setAttribute("aria-describedby", pending.id);
      cell.append(pending);
    }
    tr.append(cell);
  }

  field("panel", "select", P);
  field("column", "number");
  field("direction", "select", ["Down", "Up"]);
  field("visible", "number");
  field("before", "number");
  for (const position of ["start", "end"]) {
    const address = document.createElement("td");
    address.className = "pixel-address";
    address.id = "pixel-" + position + "-" + index;
    tr.append(address);
  }
  field("lowest", "number");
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
    heading.colSpan = 10;
    const panelName = panel ? "Panel " + panel.slice(1) : "Unassigned panel";
    heading.textContent = panelName + (panel === "P2" ? " — Partial" : "") +
      (entries.some(({ row }) => row.projected) ? " · Includes projections" : "");
    const summary = document.createElement("span");
    summary.id = "pixel-summary-" + (panel || "unassigned");
    summary.className = "pixel-group-summary";
    heading.append(summary);
    headingRow.append(heading);
    group.append(headingRow);
    if (!entries.length) {
      const row = document.createElement("tr");
      const empty = document.createElement("td");
      empty.colSpan = 10;
      empty.textContent = "No counts recorded";
      row.append(empty);
      group.append(row);
    }
    entries.forEach(({ row, index }) => group.append(pixelRow(row, index)));
    table.append(group);
  }
  totals();
}

function download(name,data,type){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}$('add').onclick=()=>{let prev=state.rows.at(-1);const row={panel:prev?.panel||'P1',column:prev?Number(prev.column)+1:1,direction:prev?.direction==='Down'?'Up':'Down',visible:0,before:0,lowest:0,inject:false};carryHiddenBefore(row);state.rows.push(row);save();render()};$('export').onclick=()=>{save();download('facade-project-state.json',JSON.stringify(state,null,2),'application/json')};$('csv').onclick = () => {
  const addresses = new Map();
  for (const entries of pixelGroups().values()) {
    pixelAddresses(entries).forEach((range, i) => addresses.set(entries[i].index, range));
  }
  const columns = ["panel", "column", "direction", "visible", "hidden_before", "start", "end", "lowest_row", "injection_after"];
  const hasTrailing = state.rows.some(row => Number(row.trailingHidden) > 0);
  const hasPartial = state.rows.some(row => row.beforePending);
  const hasProjected = state.rows.some(row => row.projected);
  if (hasTrailing) columns.push("legacy_trailing_hidden");
  if (hasPartial) columns.push("hidden_before_partial");
  if (hasProjected) columns.push("count_basis");
  const rows = state.rows.map((row, index) => {
    const values = [row.panel, row.column, row.direction, row.visible, row.before,
      ...addresses.get(index), row.lowest, row.inject];
    if (hasTrailing) values.push(row.trailingHidden || "");
    if (hasPartial) values.push(row.beforePending ? "true" : "");
    if (hasProjected) values.push(row.projected ? "projected" : "recorded");
    return values.join(",");
  });
  download("facade-pixels.csv", [columns.join(","), ...rows].join("\n"), "text/csv");
};
$('import').onchange=async e=>{try{let s=JSON.parse(await e.target.files[0].text());if(!Array.isArray(s.rows)||!s.checks||typeof s.notes!=='string')throw Error();migratePixelRows(s.rows);state=s;if(!state.panelFiveRowsAdded)migrateProvisionalRows();init();save()}catch(e){alert('Invalid project JSON')}};function init(){$('notes').value=state.notes;$('checks').replaceChildren();tasks.forEach((t,i)=>{let l=document.createElement('label');l.className='check';let c=document.createElement('input');c.type='checkbox';c.checked=!!state.checks[i];c.onchange=()=>{state.checks[i]=c.checked;save()};l.append(c,document.createTextNode(t));$('checks').append(l)});render()}$('notes').oninput=save;$('load-recorded').onclick=loadMissingRecordedRows;function load(){let w=Math.max(0,+$('count').value)*Math.max(0,+$('watts').value);$('load').textContent=w.toFixed(1)+' W / '+(w/12).toFixed(2)+' A'}$('count').oninput=$('watts').oninput=load;const needsProvisionalRows = !state.panelFiveRowsAdded;
if (needsProvisionalRows) migrateProvisionalRows();
init();
if (needsProvisionalRows) save();
load();
