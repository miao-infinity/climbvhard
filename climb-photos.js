// Keep one reference photo per project. Session drafts stay small and the same
// project can be recognised across visits, even when its name changes.
const climbPhotos = (() => {
  const keys = new Set();
  const pending = new Map();
  let database;

  function open() {
    if (!database) {
      database = new Promise((resolve, reject) => {
        const request = indexedDB.open('cookie-climb-photos', 1);
        request.onupgradeneeded = () => request.result.createObjectStore('photos');
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      }).catch(error => { database = null; throw error; });
    }
    return database;
  }

  async function transaction(mode, action) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction('photos', mode);
      const request = action(tx.objectStore('photos'));
      tx.oncomplete = () => resolve(request && request.result);
      tx.onabort = () => reject(tx.error || new Error('Photo storage unavailable'));
    });
  }

  async function init() {
    const stored = await transaction('readonly', store => store.getAllKeys());
    stored.forEach(key => keys.add(key));
  }

  const read = key => transaction('readonly', store => store.get(key));

  async function prepare(file) {
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      const scale = Math.min(1, 1440 / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      const result = canvas.toDataURL('image/jpeg', 0.82);
      if (!result.startsWith('data:image/jpeg;base64,')) throw new Error('Could not convert photo');
      return result;
    } finally { URL.revokeObjectURL(url); }
  }

  async function remove(key) {
    if (!pending.has(key) && !keys.has(key)) return;
    pending.delete(key);
    await transaction('readwrite', store => store.delete(key));
    keys.delete(key);
  }

  async function clear() {
    pending.clear();
    await transaction('readwrite', store => store.clear());
    keys.clear();
  }

  async function backup(inUse) {
    const result = {};
    await Promise.all([...keys].filter(key => inUse.has(key)).map(async key => {
      const value = await read(key);
      if (value) result[key] = value;
    }));
    return result;
  }

  async function restore(photos, inUse) {
    const entries = Object.entries(photos || {}).filter(([key]) => inUse.has(key));
    if (!entries.length) return;
    for (const [,value] of entries) {
      if (typeof value !== 'string' || value.length > 4000000 ||
          !/^data:image\/jpeg;base64,\/9j\/[A-Za-z0-9+/]+=*$/.test(value)) throw new Error('Invalid photo');
    }
    await transaction('readwrite', store => {
      for (const [key, value] of entries) {
        const existing = store.getKey(key);
        existing.onsuccess = () => { if (existing.result === undefined) store.put(value, key); };
      }
    });
    entries.forEach(([key]) => keys.add(key));
  }

  function viewer(src, description) {
    const dialog = h('dialog', {class:'photo-viewer', 'aria-label':description});
    const close = h('button', {class:'btn ghost sm', onclick:() => dialog.close()}, 'Close');
    dialog.append(close, h('img', {src, alt:description}));
    dialog.onclose = () => dialog.remove();
    document.body.append(dialog);
    dialog.showModal();
  }

  // Load only visible photos, including when a closed beta disclosure opens.
  const lazy = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
      if (isIntersecting) { lazy.unobserve(target); target.loadPhoto(); }
    }
  });
  function preview(key, description, thumbnail = false) {
    if (!keys.has(key)) return null;
    const img = h('img', {class:thumbnail ? 'photo-thumb' : 'beta-image', alt:thumbnail ? '' : description});
    img.loadPhoto = async () => {
      try {
        const src = await read(key);
        if (src) img.src = src;
      } catch { img.alt = 'Photo unavailable'; }
    };
    lazy.observe(img);
    if (thumbnail) return img;
    return h('button', {class:'photo-open', 'aria-label':'Enlarge climb photo',
      onclick:async () => {
        if (!img.hasAttribute('src')) await img.loadPhoto();
        if (img.isConnected && img.hasAttribute('src')) viewer(img.src, description);
      }}, img);
  }
  function releasePreviews(root) {
    root.querySelectorAll('.photo-thumb,.beta-image').forEach(img => lazy.unobserve(img));
  }

  function editor(key, description) {
    const box = h('div', {class:'photo-editor'});
    const message = h('span', {class:'photo-status', role:'status'});
    function paint() {
      releasePreviews(box);
      const picker = h('input', {type:'file', accept:'image/*', hidden:true, 'aria-label':'Climb photo'});
      const choose = h('button', {class:'chip photo-action', onclick:() => picker.click()},
        ic('camera', 16), keys.has(key) ? 'Replace photo' : 'Add photo');
      const actions = h('div', {class:'photo-actions'}, choose, picker, message);
      if (keys.has(key)) actions.append(h('button', {class:'chip', onclick:async () => {
        try { await remove(key); message.textContent='Photo removed'; paint(); }
        catch { message.textContent='Couldn’t remove the photo. Try again.'; }
      }}, 'Remove photo'));
      box.replaceChildren();
      const image = preview(key, description);
      if (image) box.append(image);
      box.append(actions);
      picker.onchange = async () => {
        const file = picker.files[0];
        if (!file) return;
        const token = {};
        pending.set(key, token);
        message.textContent = 'Saving photo…';
        try {
          const src = await prepare(file);
          if (pending.get(key) !== token) return;
          await transaction('readwrite', store => store.put(src, key));
          keys.add(key);
          if (box.isConnected) {
            message.textContent = 'Photo saved';
            paint();
          } else {
            toast('Climb photo saved');
            if (['projects','journal','climb'].includes(tab) && !document.activeElement.matches('input,textarea')) renderView();
          }
        } catch {
          message.textContent = 'Couldn’t save this photo. Try a smaller JPEG or PNG.';
          if (!box.isConnected) toast(message.textContent);
        } finally {
          if (pending.get(key) === token) pending.delete(key);
          picker.value = '';
        }
      };
    }
    paint();
    return box;
  }
  return {init, has:key => keys.has(key), remove, clear, backup, restore, preview, editor, releasePreviews};
})();
