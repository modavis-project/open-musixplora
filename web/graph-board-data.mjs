import {loadTopology, TOPOLOGY_FAMILIES} from "./graph-topology.mjs";

const size = 500;
const generic = "catalogue_link";
const typed = new Set(["relationship", "contribution", "property_event_context"]);
const publicEdition = "https://musixplora.modavis.org/version/1";
const termPattern = /^\/vocab\/[a-z][a-z-]+\/[A-Za-z0-9._~%-]+$/u;

export function termID(term) {
  return typeof term?.id === "string" && termPattern.test(term.id) ? term.id : "";
}

export function evidenceID(value) {
  const match = String(value).match(/\/api\/v1\/evidence\/([^/#?]+)$/u);
  return match && decodeURIComponent(match[1]);
}

export function label(term, language) {
  return term?.labels?.[language] || term?.label || term?.source_label;
}

async function json(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("Graph data unavailable");
  return response.json();
}

export function graphAccess(root, language) {
  const {recordPin, selector, edition, localSource} = root.dataset;
  const local = Boolean(localSource);
  const portable = Boolean(recordPin);
  const editionPath = "/version/" + encodeURIComponent(selector);
  const server = local ? publicEdition : editionPath;
  const api = server + "/api/v1/";
  let reader, vocabulary;
  const cache = new Map();

  async function archive(id) {
    reader ??= import("./record-reader.mjs").then(({createRecordReader}) =>
      createRecordReader({pin:recordPin, t:(en,de) => language === "de" ? de : en, siteMode:true}));
    return (await (await reader).read("id",id)).obj;
  }

  function scoped(path, id) {
    if (portable) return "record.html?" + new URLSearchParams({lang:language,[path]:id});
    return server + "/" + language + "/" + path + "/" + encodeURIComponent(id);
  }

  function normalize(row) {
    const term = row.role_term || row.controlled_term || row.source_term || row.term;
    const category = label(row.controlled_term, language) || row.category;
    return {
      type:row.type, subject:row.subject?.id || row.subject, object:row.object?.id || row.object,
      role:termID(term) || row.role || row.type,
      roleLabel:label(term, language) || (language === "de" ? row.source_role || row.sourceRole : row.role),
      sourceRole:row.source_role || row.sourceRole,
      category, term,
      evidence:[...new Set((row.evidence || []).map(x => evidenceID(x) || (local ? x : "")).filter(Boolean))],
    };
  }

  function scope(params) {
    return {mode:params.get("links") === "typed" ? "typed" : "catalogue",
      families:TOPOLOGY_FAMILIES.includes(params.get("family")) ? [params.get("family")] : [],
      direction:["reverse","forward"].includes(params.get("direction")) ? params.get("direction") : "either",
      limit:100};
  }

  async function read(params) {
    if (local) {
      const fixture = await json(localSource);
      for (const entry of fixture.records) entry.assertions = entry.assertions.map(row => {
        const id = row.role ? "/vocab/relationship-role/" + row.role : "";
        return normalize({...row,term:id ? {id,labels:{de:row.sourceRole}} : undefined});
      });
      return {...fixture,total:fixture.records.length};
    }
    const focus = params.get("focus");
    if (!focus || focus.length > 250) throw new Error("An original identifier is required");
    const options = scope(params);
    const descriptor = JSON.parse(root.dataset.topology);
    const [topology, source] = await Promise.all([
      loadTopology(descriptor,edition),
      portable ? archive(focus) : json(api + "graph/board?" + new URLSearchParams({
        id:focus, mode:options.mode, family:options.families[0] || "", direction:options.direction, limit:size,
      })).then(data => {
        if (data.edition !== edition) throw new Error("The response belongs to another data edition");
        return data;
      }),
    ]);
    const result = topology.neighbors(focus,options);
    const neighbors = [];
    for (let offset=0;offset<Math.min(result.total,size);offset+=options.limit) {
      neighbors.push(...topology.neighbors(focus,{...options,offset}).neighbors);
    }
    const center = portable ? source.profile : source.focus;
    const indexed = new Map(neighbors.map(item => [item.id,item]));
    const records = new Map();
    function include(row, known) {
      const outgoing = row.subject.id === focus;
      const peer = known || (outgoing ? row.object : row.subject);
      const allowed = indexed.get(peer.id);
      if (!allowed || !(outgoing ? allowed.forward : allowed.reverse).includes(row.type)) return;
      if (!records.has(peer.id)) records.set(peer.id,{id:peer.id,label:peer.label || peer.id,
        type:allowed.family,assertions:[]});
      records.get(peer.id).assertions.push(normalize(row));
    }
    if (portable) for (const row of source.relationships) include(row);
    else for (const entry of source.records) for (const row of entry.assertions) include(row,entry);
    const missing = neighbors.filter(item => !records.has(item.id));
    if (portable && missing.length) {
      const {cardsForIDs} = await import("./search.mjs");
      const entries = new Map((await cardsForIDs(missing.map(item => item.id))).map(card => [card.id,card.label]));
      for (const item of missing) item.label = entries.get(item.id);
    } else if (missing.length && missing.length <= 18) {
      const response = await json(api + "graph/records?" + new URLSearchParams({ids:JSON.stringify(missing.map(item => item.id))})).catch(() => null);
      const entries = new Map((response?.items || []).map(card => [card.id,card.label]));
      for (const item of missing) item.label = entries.get(item.id);
    }
    for (const item of missing) {
      const directions = [[item.forward,focus,item.id],[item.reverse,item.id,focus]];
      records.set(item.id,{id:item.id,type:item.family,label:item.label || item.id,
        assertions:directions.flatMap(([kinds,subject,object]) => kinds.map(type => ({
          type,subject,object,role:type,evidence:[],topologyOnly:true,
        }))),
      });
    }
    return {center:{id:center.id,label:center.label,type:center.type},number:selector,edition,
      total:result.total,records:[...records.values()],topology};
  }

  function profile(id) {
    if (!cache.has(id)) {
      if (cache.size >= 24) cache.delete(cache.keys().next().value);
      const pending = portable ? archive(id).then(doc => doc.profile) : json(api + "entities/" + encodeURIComponent(id));
      cache.set(id,pending.catch(error => {cache.delete(id); throw error;}));
    }
    return cache.get(id);
  }

  return {read,profile,record:id => scoped("id",id), evidence:id => scoped("evidence",id),
    concept(id) {
      if (!termPattern.test(id)) return "";
      return portable ? "index.html?" + new URLSearchParams({lang:language,view:"vocabulary",concept:id}) :
        server + "/" + language + id;
    },
    term(id) {
      if (!termPattern.test(id)) return Promise.resolve(null);
      if (portable) {
        vocabulary ??= json("vocabulary.json").then(items => new Map(items.map(item => [item.id,item])));
        return vocabulary.then(items => items.get(id));
      }
      return json(api + id.slice(1));
    },
    editionLink:portable ? "index.html?" + new URLSearchParams({lang:language,view:"downloads"}) : server + "/" + language + "/downloads",
    compare(a,b) {
      const filters = new URLSearchParams({focus:a,target:b,links:"catalogue"});
      const route = portable ? "graph-" + language + ".html" : server + "/" + language + "/visualizations/graph";
      return route + "?" + filters;
    },
  };
}

export function crossLinks(data, entries) {
  const ids = new Set(entries.map(entry => entry.id));
  if (data.crossLinks) return data.crossLinks.filter(({from,to}) => ids.has(from) && ids.has(to));
  if (ids.size < 2) return [];
  const result = [];
  for (const from of ids) {
    let more = true;
    for (let offset=0;more;offset+=100) {
      const page = data.topology.neighbors(from,{mode:"catalogue",offset,limit:100});
      more = page.more;
      for (const {id:to,forward,reverse} of page.neighbors) {
        if (from < to && ids.has(to)) result.push({from,to,forward,reverse});
      }
    }
  }
  return result;
}

export function genericLabel(type, language) {
  const names = {
    catalogue_link:["Generic reference","Allgemeiner Verweis"],
    relationship:["Relationship","Beziehung"],
    contribution:["Contribution","Mitwirkung"],
    property_event_context:["Event context","Ereigniskontext"],
  };
  return (names[type] || names[generic])[language === "de" ? 1 : 0];
}
