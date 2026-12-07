const $ = id => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const dimensions = {w:210,h:68};
const gap = {x:244,y:88};
const anchorArea = {x:337,y:272,w:322,h:175};
const cohortHeight = 32;
const measuring = document.createElement("canvas").getContext("2d");

function element(tag, attributes = {}, text) {
  const part = document.createElementNS(SVG, tag);
  for (const [key,value] of Object.entries(attributes)) part.setAttribute(key,value);
  if (text) part.textContent = text;
  return part;
}

function wrap(label, width, font) {
  measuring.font = font;
  const fits = string => measuring.measureText(string).width <= width;
  if (fits(label)) return [label];
  let end = label.length;
  while (end > 1 && !fits(label.slice(0,end))) end--;
  const space = label.lastIndexOf(" ",end);
  if (space > Math.floor(end*.55)) end = space;
  const rest = label.slice(end).trimStart();
  if (fits(rest)) return [label.slice(0,end),rest];
  let trim = rest.length;
  while (trim > 1 && !fits(rest.slice(0,trim) + "…")) trim--;
  return [label.slice(0,end),rest.slice(0,trim).trimEnd() + "…"];
}

function node(entry, typeName, x, y, isAnchor = false) {
  const {w,h} = isAnchor ? {w:256,h:82} : dimensions;
  const card = element("g",{class:"board-node" + (isAnchor ? " is-anchor" : ""),
    "data-id":entry.id,"data-type":entry.type});
  card.append(element("title",{},entry.label + " · " + entry.id));
  card.append(element("rect",{class:"board-card",width:w,height:h,rx:9}),
    element("path",{class:"board-card-band",d:`M9 1 H${w-9} Q${w-1} 1 ${w-1} 9 V22 H1 V9 Q1 1 9 1 Z`}),
    element("text",{class:"board-node-type",x:12,y:15},typeName));
  const lines = wrap(entry.label,w-25,isAnchor ? "680 16px system-ui" : "680 14px system-ui");
  for (const [index,line] of lines.entries()) {
    const ordinate = isAnchor ? (lines.length === 2 ? 40 : 47) : (lines.length === 2 ? 36 : 43);
    card.append(element("text",{class:"board-node-label",x:12,y:ordinate + index*14},line));
  }
  card.append(element("text",{class:"board-node-id",x:12,y:h-6},entry.id));
  for (const cx of [0,w]) card.append(element("circle",{class:"board-port",cx,cy:h/2,r:4.7}));
  const result = {entry,card,w,h,x,y,originalX:x,originalY:y};
  place(result,x,y);
  return result;
}

function place(card,x,y) {
  card.x = x;
  card.y = y;
  card.card.setAttribute("transform",`translate(${x} ${y})`);
}

function curve(first,second) {
  const sameFlow = first.x+first.w/2 <= second.x+second.w/2;
  const sign = sameFlow ? 1 : -1;
  const x = first.x + (sameFlow ? first.w : 0) + sign*5;
  const y = first.y+first.h/2;
  const ex = second.x + (sameFlow ? 0 : second.w) - sign*7;
  const ey = second.y+second.h/2;
  const handle = Math.max(34,Math.min(260, Math.abs(ex-x)*.57 + Math.abs(ey-y)*.12));
  return {d:`M${x} ${y} C${x+handle*sign} ${y}, ${ex-handle*sign} ${ey}, ${ex} ${ey}`,
    midX:(x+ex)/2,midY:(y+ey)/2};
}

export function createNodeBoard({
  data, types, onSelect, onRole, language = document.documentElement.lang, typeGroups = {},
}) {
  const de = language.toLowerCase().startsWith("de");
  const t = (german, english) => de ? german : english;
  const number = new Intl.NumberFormat(language);
  const svg = $("map");
  const viewport = $("viewport");
  const scene = $("scene");
  const points = $("points");
  const center = data.center;
  center.assertions ??= [];
  const cards = new Map([[center.id,node(center,types[center.type] || center.type,370,328,true)]]);
  const regions = new Map();
  const camera = {x:0,y:0,scale:1};
  const frame = {w:1,h:1};
  const caption = $("wire-caption");
  const mapOutline = $("overview-window");
  const areaLinks = document.querySelector(".board-areas");
  let current = null, interaction = null, showAll = false, drawJob = 0, didSize = false;
  let direct = [], cross = [], moved = false;
  let labels = [];
  let visibleIDs = new Set();
  const linksByNode = new Map();

  function labelFor(row) {
    return row.roleLabel || row.role_term?.labels?.[language] || row.sourceRole || ({
      catalogue_link:t("Allgemeiner Verweis","General reference"),
      property_event_context:t("Ereignisbezug","Event context"),
      contribution:t("Mitwirkung","Contribution"),
    })[row.type] || t("Beziehung","Relationship");
  }

  function roleKey(row) {
    return row.role || row.role_term?.id || row.sourceRole || row.type;
  }

  function roleControl(caption, activate, widthLimit = Infinity) {
    const group = element("g",{class:"board-role",role:"button",tabindex:-1,"aria-label":caption});
    const shown = wrap(caption,widthLimit,"680 12px system-ui")[0];
    measuring.font = "680 12px system-ui";
    const width = Math.ceil(measuring.measureText(shown).width)+19;
    group.append(element("title",{},caption),element("rect",{width,height:23,rx:7}),
      element("text",{x:9,y:16},shown));
    group.addEventListener("click",activate);
    group.addEventListener("keydown",event => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      activate();
    });
    return {group,width};
  }

  function section(type, name, x, y, w, h, cohorts = []) {
    const group = element("g",{class:"node-region","data-type":type});
    const region = {group,type,name,x,y,w,h,cohorts};
    group.append(element("rect",{class:"node-region-frame",x,y,width:w,height:h,rx:14}));
    group.append(element("text",{class:"node-region-name",x:x+20,y:y+26},name));
    region.count = element("text",{class:"node-region-count",x:x+20,y:y+44});
    group.append(region.count);
    $("regions").append(group);
    return region;
  }

  function buildArea(type, entries, x, y, left = false) {
    const cohorts = new Map();
    for (const entry of entries) {
      const rows = new Map((entry.assertions || []).map(row => [roleKey(row),row]));
      const role = rows.size === 1 ? rows.keys().next().value : "";
      if (!cohorts.has(role)) cohorts.set(role,{role,label:role ? labelFor(rows.get(role)) :
        rows.size ? t("Mehrere Beziehungen","Multiple relationships") : t("Verbindungen","Connections"), entries:[]});
      cohorts.get(role).entries.push(entry);
    }
    const parts = [...cohorts.values()];
    // Small groups remain close to the anchor even when the main role has hundreds of cards.
    parts.sort((a,b) => a.entries.length-b.entries.length || a.label.localeCompare(b.label,language));
    let offset = 56;
    let width = 276;
    for (const part of parts) {
      const size = part.entries.length;
      const columns = left ? 1 : Math.min(size,Math.max(size <= 4 ? size : 3,Math.ceil(size/22)));
      const rows = Math.ceil(size/columns);
      const top = y+offset;
      part.x = x+20;
      part.y = top;
      part.w = columns*gap.x+28;
      part.h = cohortHeight+rows*gap.y;
      width = Math.max(width,part.w);
      offset += part.h+9;
      for (let index=0;index<size;index++) {
        const col = Math.floor(index/rows);
        const row = index%rows;
        const entry = part.entries[index];
        cards.set(entry.id,node(entry,types[type] || type,x+24+col*gap.x,top+cohortHeight+row*gap.y));
      }
    }
    const name = typeGroups[type] || types[type] || type;
    const area = section(type,name,x,y,width,offset+3,parts);
    for (const part of parts) {
      part.rule = element("path",{class:"node-cohort-rule",d:`M${part.x} ${part.y-7} H${x+width-20}`});
      const pick = () => {
        const chosen = part.entries.find(entry => visibleIDs.has(entry.id)
           && (entry.activeRows || []).some(row => roleKey(row) === part.role));
        if (!chosen) return;
        const row = chosen.activeRows.find(row => roleKey(row) === part.role);
        onRole?.(chosen,row);
      };
      if (part.role && onRole) {
        const chip = roleControl(part.label,pick,185);
        part.heading = chip.group;
        part.heading.setAttribute("transform",`translate(${part.x} ${part.y})`);
        part.labelWidth = chip.width;
      } else {
        part.heading = element("text",{class:"node-cohort-heading",x:part.x,y:part.y+17},part.label);
        measuring.font = "680 12px system-ui";
        part.labelWidth = Math.ceil(measuring.measureText(part.label).width);
      }
      part.countText = element("text",{class:"node-region-count",x:part.x+part.labelWidth+8,y:part.y+16});
      area.group.append(part.rule,part.heading,part.countText);
    }
    return area;
  }

  function buildLayout() {
    const entriesByType = new Map();
    for (const record of data.records) {
      if (!entriesByType.has(record.type)) entriesByType.set(record.type,[]);
      entriesByType.get(record.type).push(record);
    }
    const ordered = [...entriesByType.entries()].sort((a,b) => b[1].length-a[1].length);
    const left = ordered.slice(1).reverse().filter(([,entries]) => entries.length <= 6).slice(0,2);
    const leftTypes = new Set(left.map(([type]) => type));
    const showCenterType = !entriesByType.has(center.type);
    regions.set("center",section(center.type,showCenterType ? (types[center.type] || center.type) :
      t("Ausgangseintrag","Start record"),anchorArea.x,anchorArea.y,anchorArea.w,anchorArea.h));
    let leftY = 156;
    for (const [type,entries] of left) {
      const next = buildArea(type,entries,26,leftY,true);
      regions.set(type,next);
      leftY += next.h+32;
    }
    let rightY = 30;
    for (const [type,entries] of ordered) {
      if (leftTypes.has(type)) continue;
      const next = buildArea(type,entries,695,rightY);
      regions.set(type,next);
      rightY += next.h+32;
    }
    if (areaLinks) areaLinks.replaceChildren(...Array.from(regions,([key,area]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "node-type-key";
      button.dataset.jump = key;
      button.dataset.type = area.type;
      button.textContent = area.name;
      area.jump = button;
      return button;
    }));
  }

  buildLayout();
  const world = {
    right:Math.max(...Array.from(regions.values(),({x,w}) => x+w)),
    bottom:Math.max(...Array.from(regions.values(),({y,h}) => y+h)),
  };
  const mapScale = Math.min(120/world.right,72/world.bottom);
  const overviewRegions = $("overview-regions");
  for (const area of regions.values()) {
    const part = element("g",{class:"node-region","data-type":area.type});
    part.append(element("rect",{class:"node-region-frame",x:5+area.x*mapScale,y:5+area.y*mapScale,
      width:area.w*mapScale,height:area.h*mapScale,rx:2}));
    area.overview = part;
    overviewRegions.append(part);
  }

  function space(event, surface=svg) {
    return new DOMPoint(event.clientX,event.clientY).matrixTransform(surface.getScreenCTM().inverse());
  }

  function paintWire(wire) {
    wire.geometry = curve(wire.first, wire.second);
    wire.path.setAttribute("d",wire.geometry.d);
  }

  function addWire(first,second,{generic,highlight,type,related,row,entry}) {
    const path = element("path",{
      class:"board-wire" + (generic ? " untyped" : "") + (highlight ? " is-highlighted" : "") + (related ? " cross-wire" : ""),
      "data-type":type,
    });
    if (highlight && !related) path.setAttribute("marker-end","url(#arrow)");
    const wire = {first,second,path,row,entry};
    paintWire(wire);
    for (const card of [first,second]) {
      if (!linksByNode.has(card.entry.id)) linksByNode.set(card.entry.id,[]);
      linksByNode.get(card.entry.id).push(wire);
    }
    return wire;
  }

  function paintCaptions() {
    for (const [index,chip] of labels.entries()) {
      const {midX,midY} = chip.wire.geometry;
      chip.x = midX-chip.width/2;
      chip.y = midY-23-index*25;
      chip.group.setAttribute("transform",`translate(${chip.x} ${chip.y})`);
    }
  }

  function buildCaptions() {
    const seen = new Set();
    labels = [];
    if (onRole) {
      for (const wire of direct) {
        if (wire.entry.id !== current || seen.has(roleKey(wire.row))) continue;
        seen.add(roleKey(wire.row));
        const chip = roleControl(labelFor(wire.row),() => onRole(wire.entry,wire.row),220);
        labels.push({...chip,wire});
      }
    }
    caption.replaceChildren(...labels.map(chip => chip.group));
    caption.toggleAttribute("hidden",!labels.length);
    paintCaptions();
  }

  function rebuildWires(entries,crossLinks) {
    linksByNode.clear();
    const origin = cards.get(center.id);
    direct = entries.flatMap(entry => entry.activeRows.map(row => {
      const peer = cards.get(entry.id);
      const outgoing = row.subject === center.id;
      return addWire(outgoing ? origin : peer,outgoing ? peer : origin,
        {generic:row.type === "catalogue_link",type:entry.type,highlight:entry.id === current,row,entry});
    }));
    cross = crossLinks.map(pair => {
      const first = cards.get(pair.from),second = cards.get(pair.to);
      return addWire(first,second,{generic:[...pair.forward,...pair.reverse].every(kind => kind === "catalogue_link"),
        type:first.entry.type,highlight:current === pair.from || current === pair.to,related:true});
    });
    $("edges").replaceChildren(...direct.map(wire => wire.path));
    $("cross-edges").replaceChildren(...cross.map(wire => wire.path));
    buildCaptions();
  }

  function setPosition(card,x,y) {
    place(card,x,y);
    for (const wire of linksByNode.get(card.entry.id) || []) paintWire(wire);
    paintCaptions();
    moved = true;
    $("reset-layout").disabled = false;
  }

  function inView(card) {
    const x = card.x*camera.scale+camera.x, y = card.y*camera.scale+camera.y;
    return x+card.w*camera.scale >= 0 && x <= frame.w && y+card.h*camera.scale >= 0 && y <= frame.h;
  }

  function render() {
    drawJob = 0;
    scene.setAttribute("transform",`matrix(${camera.scale} 0 0 ${camera.scale} ${camera.x} ${camera.y})`);
    svg.classList.toggle("at-distance",camera.scale < .37);
    $("level").textContent = number.format(Math.round(camera.scale*100)) + " %";
    const closestColumn = new Map();
    for (const wire of direct) {
      const peer = wire.first.entry === center ? wire.second : wire.first;
      if (inView(peer)) closestColumn.set(peer.entry.type,Math.min(closestColumn.get(peer.entry.type) ?? Infinity,peer.x));
    }
    for (const wire of direct) {
      const featured = wire.path.classList.contains("is-highlighted");
      const peer = wire.first.entry === center ? wire.second : wire.first;
      const nearColumn = peer.x < closestColumn.get(peer.entry.type)+gap.x*.75;
      const auto = camera.scale >= .37 && nearColumn && inView(wire.first) && inView(wire.second);
      wire.path.toggleAttribute("hidden",!(showAll || featured || auto));
    }
    for (const region of regions.values()) {
      for (const part of region.cohorts) {
        if (part.role && onRole) part.heading.setAttribute("tabindex",
          camera.scale >= .37 && part.available && inView({x:part.x,y:part.y,w:part.labelWidth,h:23}) ? 0 : -1);
      }
    }
    for (const chip of labels) chip.group.setAttribute("tabindex",
      camera.scale >= .37 && inView({x:chip.x,y:chip.y,w:chip.width,h:23}) ? 0 : -1);
    const minX = Math.max(0,-camera.x/camera.scale), minY = Math.max(0,-camera.y/camera.scale);
    const maxX = Math.min(world.right,(frame.w-camera.x)/camera.scale);
    const maxY = Math.min(world.bottom,(frame.h-camera.y)/camera.scale);
    mapOutline.setAttribute("x",5+minX*mapScale);
    mapOutline.setAttribute("y",5+minY*mapScale);
    mapOutline.setAttribute("width",Math.max(0,maxX-minX)*mapScale);
    mapOutline.setAttribute("height",Math.max(0,maxY-minY)*mapScale);
  }

  function draw() {
    if (!drawJob) drawJob = requestAnimationFrame(render);
  }

  function focusPoint(x,y,scale) {
    Object.assign(camera,{scale,x:frame.w/2-x*scale,y:frame.h/2-y*scale});
    draw();
  }

  function jump(type) {
    const section = regions.get(type);
    const scale = Math.max(frame.w < 480 ? .66 : .79,camera.scale);
    const x = section.x+Math.min(section.w/2,frame.w*.35/scale);
    const y = section.y+Math.min(section.h/2,frame.h*.38/scale);
    focusPoint(x,y,scale);
  }

  function home() {
    if (frame.w < 480) {
      jump("center");
      return;
    }
    const scale = Math.min(1,frame.w/1240,frame.h/665);
    Object.assign(camera,{scale,x:(frame.w-1240*scale)/2,y:Math.max(8,(frame.h-620*scale)*.26)});
    draw();
  }

  function fit() {
    const active = [...cards.values()].filter(card => card.card.parentNode === points);
    const minX = Math.min(...active.map(card => card.x))-25, minY = Math.min(...active.map(card => card.y))-64;
    const maxX = Math.max(...active.map(card => card.x+card.w))+26, maxY = Math.max(...active.map(card => card.y+card.h))+25;
    const scale = Math.min(1,frame.w/(maxX-minX),frame.h/(maxY-minY));
    focusPoint((minX+maxX)/2,(minY+maxY)/2,scale);
  }

  function zoom(multiplier,x=frame.w/2,y=frame.h/2) {
    const scale = Math.min(3.5,Math.max(.055,camera.scale*multiplier));
    const ratio = scale/camera.scale;
    Object.assign(camera,{scale,x:x-(x-camera.x)*ratio,y:y-(y-camera.y)*ratio});
    draw();
  }

  function resetLayout() {
    if (!moved) return;
    for (const card of cards.values()) place(card,card.originalX,card.originalY);
    for (const wire of [...direct,...cross]) paintWire(wire);
    $("reset-layout").disabled = true;
    moved = false;
    paintCaptions();
    draw();
  }

  function update(entries,{selected,allWires,crossLinks}) {
    cards.get(current)?.card.classList.remove("is-selected");
    current = selected;
    cards.get(current)?.card.classList.add("is-selected");
    showAll = allWires;
    points.replaceChildren(...entries.map(entry => cards.get(entry.id).card),cards.get(center.id).card);
    visibleIDs = new Set(entries.map(entry => entry.id));
    for (const [key,region] of regions) {
      const count = key === "center" ? 1 : entries.filter(entry => entry.type === region.type).length;
      region.group.toggleAttribute("hidden",!count);
      region.overview.toggleAttribute("hidden",!count);
      region.count.textContent = number.format(count) + (count===1 ? t(" Eintrag"," record") : t(" Einträge"," records"));
      if (region.jump) region.jump.disabled = count === 0;
      for (const part of region.cohorts) {
        const shown = part.entries.filter(entry => visibleIDs.has(entry.id));
        const matches = part.role ? shown.filter(entry => (entry.activeRows || []).some(row => roleKey(row) === part.role)) : shown;
        const count = matches.length;
        part.available = count > 0;
        for (const element of [part.rule,part.heading,part.countText]) element.toggleAttribute("hidden",!part.available);
        part.countText.textContent = number.format(count);
      }
    }
    rebuildWires(entries,crossLinks);
    draw();
  }

  new ResizeObserver(() => {
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const x = (frame.w/2-camera.x)/camera.scale, y=(frame.h/2-camera.y)/camera.scale;
    frame.w = rect.width;
    frame.h = rect.height;
    svg.setAttribute("viewBox",`0 0 ${frame.w} ${frame.h}`);
    if (didSize) focusPoint(x,y,camera.scale);
    else { didSize = true; home(); }
  }).observe(svg);

  svg.addEventListener("pointerdown",event => {
    if (!event.isPrimary || (event.button !== 0 && event.button !== 1)) return;
    if (event.button === 0 && event.target.closest(".board-role")) return;
    if (event.button === 1) event.preventDefault();
    const {x,y} = space(event);
    const id = event.button === 0 ? event.target.closest(".board-node")?.dataset.id : null;
    const card = cards.get(id);
    interaction = {pointer:event.pointerId,x,y,began:false,card,
      startX:card ? card.x : camera.x,startY:card ? card.y : camera.y};
  });
  svg.addEventListener("pointermove",event => {
    const drag = interaction;
    if (!drag || drag.pointer !== event.pointerId) return;
    const {x,y} = space(event);
    const dx = x-drag.x,dy = y-drag.y;
    if (!drag.began && Math.hypot(dx,dy) < 5) return;
    if (!drag.began) {
      drag.began = true;
      svg.setPointerCapture(event.pointerId);
      svg.classList.add("is-dragging");
      if (drag.card) {
        points.append(drag.card.card);
        drag.card.card.classList.add("is-dragging");
      }
    }
    if (drag.card) setPosition(drag.card,drag.startX+dx/camera.scale,drag.startY+dy/camera.scale);
    else Object.assign(camera,{x:drag.startX+dx,y:drag.startY+dy});
    draw();
  });
  function end(event) {
    const drag = interaction;
    if (!drag || event.pointerId !== drag.pointer) return;
    interaction = null;
    svg.classList.remove("is-dragging");
    drag.card?.card.classList.remove("is-dragging");
    if (event.type === "pointerup" && !drag.began && drag.card) onSelect(drag.card.entry);
  }
  for (const event of ["pointerup","pointercancel","lostpointercapture","pointerleave"]) {
    svg.addEventListener(event,event => {if (event.type !== "pointerleave" || !interaction?.began) end(event);});
  }
  svg.addEventListener("wheel",event => {
    event.preventDefault();
    const {x,y} = space(event);
    const delta = event.deltaMode === 1 ? event.deltaY*16 : event.deltaY;
    zoom(Math.exp(-Math.max(-200,Math.min(200,delta))*.0025),x,y);
  },{passive:false});
  viewport.addEventListener("keydown",event => {
    if (event.target !== viewport) return;
    const movement = {ArrowLeft:[-32,0],ArrowRight:[32,0],ArrowUp:[0,-32],ArrowDown:[0,32]};
    if (Object.hasOwn(movement,event.key)) {
      const [x,y] = movement[event.key];
      const card = cards.get(current);
      if (event.shiftKey && card) setPosition(card,card.x+x/camera.scale,card.y+y/camera.scale);
      else {
        camera.x -= x;
        camera.y -= y;
      }
      draw();
    } else if (event.key === "+" || event.key === "=") zoom(1.25);
    else if (event.key === "-") zoom(.8);
    else if (event.key === "Home") home();
    else return;
    event.preventDefault();
  });
  $("map-overview").addEventListener("click",event => {
    const {x,y} = space(event,$("map-overview"));
    focusPoint((x-5)/mapScale,(y-5)/mapScale,Math.max(.63,camera.scale));
  });
  for (const button of document.querySelectorAll("[data-jump]")) button.addEventListener("click",() => jump(button.dataset.jump));
  $("zoom-in").addEventListener("click",() => zoom(1.25));
  $("zoom-out").addEventListener("click",() => zoom(.8));
  $("reset").addEventListener("click",home);
  $("fit").addEventListener("click",fit);
  $("reset-layout").addEventListener("click",resetLayout);

  return {update,home,fit,reveal(id) {
    const card = cards.get(id);
    if (card) focusPoint(card.x+card.w/2,card.y+card.h/2,Math.max(.9,camera.scale));
  }};
}
