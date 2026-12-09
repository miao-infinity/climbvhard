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
      grade:ref.grade, board:String(ref.board || '').slice(0,60), name:String(ref.name || '').slice(0,80), beta:String(ref.beta || '').slice(0,500),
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
    el.append(h('p',{class:'reference-meta'},ref.grade+' · '+fmtDate(ref.date)+' · '+result(ref)+(ref.board?' · '+ref.board:'')));
    const picture = climbPhotos.preview(ref.key,'Photo of '+title(ref));
    if (picture) el.append(picture);
    el.append(h('p',{class:'project-note'},ref.beta || 'No beta recorded for this visit.'));
    el.showModal();
  }

  function link(ref) {
    return h('button',{class:'reference-inline',onclick:() => recall(ref)},'@'+ref.token);
  }

  function renderMentions(text, refs, render) {
    if (!refs || !refs.length) return text;
    const byToken = new Map(refs.map(ref => [ref.token,ref]));
    const nodes = [];
    let start = 0;
    for (const match of text.matchAll(mentions)) {
      const ref = byToken.get(match[1]);
      if (!ref) continue;
      nodes.push(text.slice(start,match.index),render(ref));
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
        grade:kind === 'boulder' ? 'V'+climb.grade : SPORT[climb.grade], beta:climb.beta || '',board:climb.board || '',
        attempts:climb.attempts, sent:!!climb.sent
      }))));
  }

  function reserve(ref, text) {
    const draft = editable();
    const refs = draft.noteRefs || (draft.noteRefs=[]);
    const reserved = (draft.append ? findSession(curDate)?.noteRefs || [] : []).concat(refs);
    const sameVisit = reserved.find(r => r.id===ref.id && r.kind===ref.kind && r.date===ref.date);
    const base = title(ref).replace(/[\[\]\r\n]/g,' ').trim() || ref.grade;
    let token = sameVisit?.token || base;
    if (!sameVisit) {
      const taken = new Set(reserved.map(r => r.token));
      for (const match of text.matchAll(mentions)) taken.add(match[1]);
      let suffix = 2;
      while (taken.has(token)) token = base+' · '+suffix++;
    }
    if (!refs.some(r => r.token===token)) refs.push(sameVisit || {...ref,token});
    return token;
  }

  function atom(token) {
    return h('span',{class:'reference-inline',contentEditable:'false',tabIndex:0,
      role:'button','data-token':token},'@'+token);
  }

  // Browsers represent Enter with either a block or a line break. A final
  // <br> in an empty editable line only provides a place for the caret.
  function serialize(parent) {
    let text = '';
    let previousBlock = false;
    for (const node of parent.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) {
        if (previousBlock) text += '\n';
        text += node.data;
        previousBlock = false;
        continue;
      }
      if (node.nodeType !== Node.ELEMENT_NODE) continue;
      const block = node.tagName === 'DIV' || node.tagName === 'P';
      if ((block && node.previousSibling) || previousBlock) text += '\n';
      previousBlock = block;
      if (node.dataset.token) text += '[['+node.dataset.token+']]';
      else if (node.tagName === 'BR') text += node.nextSibling ? '\n' : '';
      else text += serialize(node);
    }
    return text.replace(/\u00a0/g,' ');
  }

  function editor(day, date) {
    const body = h('div',{id:'session-notes',class:'note-editor',contentEditable:'true',role:'textbox',
      'aria-label':'Session notes','aria-multiline':'true','aria-autocomplete':'list',
      'aria-controls':'climb-suggestions','data-placeholder':'What clicked today? Type @ to mention a climb.'},
      renderMentions(day?.notes || '',day?.noteRefs,ref => atom(ref.token)));
    const list = h('div',{id:'climb-suggestions',class:'mention-menu reference-list',role:'listbox',
      'aria-label':'Matching climbs',hidden:true});
    const paper = h('div',{class:'note-paper'},body,list);
    let climbs, found = [], active = 0, trigger = null;

    function save() {
      editable().notes = serialize(body);
      touch();
    }
    function close() {
      trigger = null;
      body.removeAttribute('aria-activedescendant');
      list.hidden = true;
      climbPhotos.releasePreviews(list);
      list.replaceChildren();
    }
    function choose(index) {
      if (!trigger || !found[index]) return;
      const range = trigger.cloneRange();
      const token = reserve(found[index],serialize(body));
      const tail = range.endContainer.textContent.slice(range.endOffset);
      close();
      body.focus({preventScroll:true});
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      // Inserting through the editing command keeps the mention in native undo history.
      const inserted = atom(token);
      inserted.id = 'mention-'+newId();
      document.execCommand('insertHTML',false,inserted.outerHTML + (tail ? '' : '&nbsp;'));
      const mention = document.getElementById(inserted.id);
      if (mention) {
        mention.removeAttribute('id');
        // Some engines leave the selection inside the non-editable mention.
        // Continue in the following text, including after a touch selection.
        body.focus({preventScroll:true});
        const next = mention.nextSibling;
        if (next?.nodeType===Node.TEXT_NODE) {
          selection.collapse(next, !tail && next.length ? 1 : 0);
        } else {
          range.setStartAfter(mention);
          range.collapse(true);
          selection.removeAllRanges();
          selection.addRange(range);
        }
      }
      close();
    }
    function highlight(index) {
      active = index;
      Array.from(list.children).forEach((el,i) => el.setAttribute('aria-selected',String(i===index)));
      const option = list.children[index];
      body.setAttribute('aria-activedescendant',option.id);
      list.scrollTop += Math.min(0,option.offsetTop-list.scrollTop) +
        Math.max(0,option.offsetTop+option.offsetHeight-list.scrollTop-list.clientHeight);
    }
    function suggest() {
      const sel = getSelection(), node = sel.anchorNode;
      if (!sel.isCollapsed || node?.nodeType!==Node.TEXT_NODE || !body.contains(node) ||
          node.parentElement.closest('[data-token]')) { close(); return; }
      const before = node.data.slice(0,sel.anchorOffset);
      const match = /(?:^|[\s([{])@([^@\n]*)$/.exec(before);
      if (!match) { close(); return; }
      const range = sel.getRangeAt(0).cloneRange();
      const rect = range.getBoundingClientRect();
      range.setStart(node,sel.anchorOffset-match[1].length-1);
      trigger = range;
      const query = match[1].trim().toLowerCase();
      climbs ||= candidates(date);
      found = climbs.filter(r => [r.name,r.grade,r.date,r.beta,r.board].join(' ').toLowerCase().includes(query));
      climbPhotos.releasePreviews(list);
      list.replaceChildren();
      found.forEach((ref,i) => {
        list.append(h('div',{role:'option',id:'climb-option-'+i,class:'project-pick',
          onmousedown:e => e.preventDefault(),onclick:() => choose(i)},
          climbPhotos.preview(ref.key,'',true),h('span',{class:'grade'},ref.grade),
          h('span',{class:'name'},title(ref),h('small',{},(ref.date===date?'This session':fmtDate(ref.date))+
            ' · '+result(ref)+(ref.board?' · '+ref.board:'')+(ref.beta?' · '+ref.beta:'')))));
      });
      if (!found.length) list.append(h('p',{class:'hint'},climbs.length?'No matching climbs.':'Log a climb to mention it here.'));
      list.hidden=false;
      list.style.left='0px';
      const box=paper.getBoundingClientRect();
      list.style.left=Math.max(0,Math.min(rect.left-box.left,box.width-list.offsetWidth))+'px';
      const viewport=window.visualViewport;
      const below=(viewport ? viewport.offsetTop+viewport.height : innerHeight)-rect.bottom;
      const above=rect.top-(viewport?.offsetTop || 0)-48;
      const showAbove=below<150 && above>below;
      list.style.maxHeight=Math.max(80,Math.min(230,(showAbove?above:below)-8))+'px';
      list.style.top=(showAbove?rect.top-box.top-list.offsetHeight-4:rect.bottom-box.top+4)+'px';
      list.scrollTop=0;
      if (found.length) highlight(0);
      else body.removeAttribute('aria-activedescendant');
    }

    body.oninput = e => { save(); if (!e.isComposing) suggest(); };
    body.oncompositionend = suggest;
    body.onblur = close;
    body.onpointerdown = close;
    body.onkeydown = e => {
      if (e.isComposing) return;
      const mention=e.target.closest('[data-token]');
      if (mention && ['Enter',' '].includes(e.key)) { e.preventDefault(); mention.click(); return; }
      if (!trigger) return;
      if (e.key==='Escape') { e.preventDefault(); close(); }
      else if (found.length && ['ArrowDown','ArrowUp','Enter'].includes(e.key)) {
        e.preventDefault();
        if (e.key==='Enter') choose(active);
        else highlight((active+(e.key==='ArrowDown'?1:-1)+found.length)%found.length);
      } else if (['ArrowLeft','ArrowRight','Home','End','Tab'].includes(e.key)) close();
    };
    body.onclick = e => {
      const token=e.target.closest('[data-token]')?.dataset.token;
      const ref=viewOf(date)?.noteRefs?.find(r => r.token===token);
      if (ref) recall(ref);
    };
    body.onpaste = e => {
      e.preventDefault();
      document.execCommand('insertText',false,e.clipboardData.getData('text/plain'));
    };
    body.ondrop = e => { e.preventDefault(); };
    function prompt(label) {
      const text=serialize(body), marker=label+': ';
      body.focus();
      if (text.startsWith(marker) || text.includes('\n'+marker)) return;
      getSelection().selectAllChildren(body);
      getSelection().collapseToEnd();
      document.execCommand('insertText',false,(text && !text.endsWith('\n')?'\n':'')+marker);
    }
    return {paper,prompt};
  }
  return {used,normalize,editor,
    journal:(text,refs) => renderMentions(text,refs,link),
    preview:(text,refs) => [].concat(renderMentions(text,refs,r => '@'+r.token)).join('')};
})();
