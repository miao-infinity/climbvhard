// Each wiki-style mention points to a particular visit. Keep the beta as it
// was when linked so an older note still makes sense after a project changes.
const noteReferences = (() => {
  const mentions = /\[\[([^\[\]\n]+)\]\]/g;

  function used(text, refs) {
    const tokens = new Set(Array.from((text || '').matchAll(mentions), match => match[1]));
    return (refs || []).filter(ref => tokens.has(ref.token));
  }

  function normalize(raw) {
    if (!Array.isArray(raw)) return [];
    const seen = new Set();
    return raw.filter(ref => {
      if (!ref || !['boulder','route'].includes(ref.kind) || !isDateStr(ref.date) ||
          !['id','key','token','grade'].every(k => typeof ref[k] === 'string' && ref[k]) ||
          !ref.key.startsWith(ref.kind + '/') || seen.has(ref.token)) return false;
      seen.add(ref.token);
      return true;
    }).map(ref => ({kind:ref.kind, id:ref.id, key:ref.key, date:ref.date, token:ref.token,
      grade:ref.grade, name:String(ref.name || '').slice(0,80), beta:String(ref.beta || '').slice(0,500),
      attempts:Math.max(1,Math.round(Number(ref.attempts)) || 1), sent:ref.sent === true}));
  }

  function title(ref) { return ref.name || ref.grade + ' climb'; }
  function result(ref) {
    return ref.attempts + (ref.attempts === 1 ? ' try' : ' tries') + ' · ' + (ref.sent ? 'Sent' : 'Project');
  }

  function dialog(label) {
    const el = h('dialog',{class:'reference-dialog','aria-label':label});
    el.append(h('div',{class:'reference-head'}, h('h2',{},label),
      h('button',{class:'chip',onclick:() => el.close()},'Close')));
    el.onclose = () => { climbPhotos.releasePreviews(el); el.remove(); };
    document.body.append(el);
    return el;
  }

  function recall(ref) {
    const el = dialog(title(ref));
    el.append(h('p',{class:'reference-meta'},ref.grade+' · '+fmtDate(ref.date)+' · '+result(ref)));
    const picture = climbPhotos.preview(ref.key,'Photo of '+title(ref));
    if (picture) el.append(picture);
    el.append(h('p',{class:'project-note'},ref.beta || 'No beta recorded for this visit.'));
    el.showModal();
  }

  function link(ref, chip) {
    return h('button',{class:chip ? 'reference-chip' : 'reference-inline',
      onclick:() => recall(ref)},chip ? climbPhotos.preview(ref.key,'',true) : null,ref.token);
  }

  function journal(text, refs) {
    if (!refs || !refs.length) return text;
    const byToken = new Map(refs.map(ref => [ref.token,ref]));
    const nodes = [];
    let start = 0;
    for (const match of text.matchAll(mentions)) {
      const ref = byToken.get(match[1]);
      if (!ref) continue;
      nodes.push(text.slice(start,match.index),link(ref,false));
      start = match.index + match[0].length;
    }
    nodes.push(text.slice(start));
    return nodes;
  }

  function candidates(date) {
    const current = viewOf(date);
    const days = current ? [current] : [];
    // A post-finish draft appends to the same day; both sets of climbs belong here.
    if (current?.append || justSaved === date) {
      const saved = findSession(date);
      if (saved && saved !== current) days.push(saved);
    }
    days.push(...sessionsAsc().reverse().filter(day => day.date < date));
    return days.flatMap(day => ['boulder','route'].flatMap(kind =>
      (day[kind === 'boulder' ? 'boulders' : 'routes'] || []).map(climb => ({
        date:day.date, kind, id:climb.id, key:photoKey(kind,climb), name:(climb.name || '').trim(),
        grade:kind === 'boulder' ? 'V'+climb.grade : SPORT[climb.grade], beta:climb.beta || '',
        attempts:climb.attempts, sent:!!climb.sent
      }))));
  }

  function pick(date, select) {
    const climbs = candidates(date);
    const el = dialog('Link a climb');
    const search = h('input',{class:'inp',type:'search',placeholder:'Search by name or grade',
      'aria-label':'Search climbs',oninput:() => { limit=16; paint(); }});
    const list = h('div',{class:'reference-list'});
    let limit = 16;
    function paint() {
      climbPhotos.releasePreviews(list);
      list.replaceChildren();
      const query = search.value.toLowerCase().trim();
      const found = climbs.filter(ref => (ref.name+' '+ref.grade+' '+ref.date+' '+ref.beta).toLowerCase().includes(query));
      let lastGroup;
      for (const ref of found.slice(0,limit)) {
        const group = ref.date === date ? 'This session' : 'Earlier sessions';
        if (group !== lastGroup) list.append(h('h3',{class:'lbl'},group));
        lastGroup = group;
        list.append(h('button',{class:'project-pick',onclick:() => { el.close(); select(ref); }},
          climbPhotos.preview(ref.key,'',true),h('span',{class:'grade'},ref.grade),
          h('span',{class:'name'},title(ref),h('small',{},fmtDate(ref.date)+' · '+result(ref)+(ref.beta?' · '+ref.beta:'')))));
      }
      if (!found.length) list.append(h('p',{class:'hint'},climbs.length?'No matching climbs.':'Log a climb to reference it here.'));
      if (found.length>limit) list.append(h('button',{class:'chip',onclick:() => { limit+=16; paint(); }},'Show more climbs'));
    }
    el.append(search,list);
    paint(); el.showModal();
  }

  function insert(ref, ta) {
    const draft = editable();
    const refs = draft.noteRefs || (draft.noteRefs=[]);
    const reserved = (draft.append ? findSession(curDate)?.noteRefs || [] : []).concat(refs);
    const sameVisit = reserved.find(r => r.id===ref.id && r.kind===ref.kind && r.date===ref.date);
    const base = title(ref).replace(/[\[\]\r\n]/g,' ').trim() || ref.grade;
    let token = sameVisit?.token || base;
    if (!sameVisit) {
      const taken = new Set(reserved.map(r => r.token));
      for (const match of ta.value.matchAll(mentions)) taken.add(match[1]);
      let suffix = 2;
      while (taken.has(token)) token = base+' · '+suffix++;
    }
    if (!refs.some(r => r.token===token)) refs.push(sameVisit || {...ref,token});
    ta.setRangeText('[['+token+']]',ta.selectionStart,ta.selectionEnd,'end');
    ta.dispatchEvent(new Event('input'));
    ta.focus();
  }
  return {used,normalize,journal,link,pick,insert};
})();
