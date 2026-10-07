(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, ch => ESCAPES[ch]);
  const safeText = value => String(value ?? '').trim();
  const profileId = document.body.dataset.profileId || '';
  const siteRoot = new URL(profileId ? '../' : './', window.location.href);
  const siteUrl = path => new URL(String(path || '').replace(/^\/+/, ''), siteRoot).toString();
  const siteAssetUrl = path => {
    const value = String(path || '');
    if (/^(?:https?:|data:|blob:)/i.test(value)) return value;
    return siteUrl(value);
  };
  const isTreePage = Boolean($('#treeRoot'));
  let state = null;
  let canEdit = false;
  let selectedPersonId = '';
  let treeVisiblePersonIds = null;
  let isEditing = localStorage.getItem('family-tree-edit-mode') === '1';
  let toastTimeout = null;
  let currentZoom = 1;
  let searchQuery = '';
  let profileDirty = false;
  let treeRenderContext = null;
  let treeDragState = null;
  let suppressTreeClickUntil = 0;
  let layoutSaveTimer = 0;
  let layoutRevision = 0;
  let layoutSavedRevision = 0;
  let layoutSaveInFlight = false;
  let pendingTreeLayoutDraft = null;

  function makeId(prefix = 'id') {
    const random = (globalThis.crypto && crypto.randomUUID)
      ? crypto.randomUUID().replaceAll('-', '').slice(0, 9)
      : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
    return `${prefix}-${random}`;
  }

  function personById(id) { return state?.people?.[id] || null; }
  function allPeople() { return Object.values(state?.people || {}); }
  function allFamilies() { return Object.values(state?.families || {}); }
  const finiteLayoutNumber = value => {
    if (value === '' || value === null || value === undefined || typeof value === 'boolean') return null;
    const number = Number(value);
    return Number.isFinite(number) ? Math.round(number * 100) / 100 : null;
  };
  function normalizeTreeLayout() {
    if (!state || !state.treeLayout || typeof state.treeLayout !== 'object') return;
    const raw = state.treeLayout;
    const positions = {};
    for (const [personId, position] of Object.entries(raw.positions || {})) {
      if (!personById(personId) || !position || typeof position !== 'object') continue;
      const x = finiteLayoutNumber(position.x);
      const y = finiteLayoutNumber(position.y);
      if (x === null || y === null) continue;
      positions[personId] = { x: Math.max(-50000, Math.min(50000, x)), y: Math.max(-50000, Math.min(50000, y)) };
    }
    const familyIds = new Set(allFamilies().map(family => family.id));
    const routes = {};
    for (const [familyId, point] of Object.entries(raw.routes || {})) {
      if (!familyIds.has(familyId) || !point || typeof point !== 'object') continue;
      const x = finiteLayoutNumber(point.x);
      const y = finiteLayoutNumber(point.y);
      if (x === null || y === null) continue;
      routes[familyId] = { x: Math.max(-50000, Math.min(50000, x)), y: Math.max(-50000, Math.min(50000, y)) };
    }
    state.treeLayout = { version: 1, positions, routes };
  }
  function ensureTreeLayout() {
    if (!state) return { version: 1, positions: {}, routes: {} };
    if (!state.treeLayout || typeof state.treeLayout !== 'object') state.treeLayout = { version: 1, positions: {}, routes: {} };
    if (!state.treeLayout.positions || typeof state.treeLayout.positions !== 'object') state.treeLayout.positions = {};
    if (!state.treeLayout.routes || typeof state.treeLayout.routes !== 'object') state.treeLayout.routes = {};
    state.treeLayout.version = 1;
    return state.treeLayout;
  }
  function treeLayoutPosition(personId) {
    const position = state?.treeLayout?.positions?.[personId];
    const x = finiteLayoutNumber(position?.x);
    const y = finiteLayoutNumber(position?.y);
    return { x: x === null ? 0 : x, y: y === null ? 0 : y };
  }
  function treeLayoutRoute(familyId) {
    const point = state?.treeLayout?.routes?.[familyId];
    const x = finiteLayoutNumber(point?.x);
    const y = finiteLayoutNumber(point?.y);
    return x === null || y === null ? null : { x, y };
  }
  function setTreeLayoutPosition(personId, position) {
    if (!personById(personId)) return;
    const x = finiteLayoutNumber(position?.x);
    const y = finiteLayoutNumber(position?.y);
    if (x === null || y === null) return;
    ensureTreeLayout().positions[personId] = { x: Math.max(-50000, Math.min(50000, x)), y: Math.max(-50000, Math.min(50000, y)) };
  }
  function setTreeLayoutRoute(familyId, point) {
    if (!state?.families?.[familyId]) return;
    const x = finiteLayoutNumber(point?.x);
    const y = finiteLayoutNumber(point?.y);
    if (x === null || y === null) return;
    ensureTreeLayout().routes[familyId] = { x: Math.max(-50000, Math.min(50000, x)), y: Math.max(-50000, Math.min(50000, y)) };
  }
  function clearTreeLayoutRoute(familyId) {
    if (state?.treeLayout?.routes) delete state.treeLayout.routes[familyId];
  }
  function canonicalPair(a, b) { return [String(a), String(b)].sort((x, y) => x.localeCompare(y, 'en')); }
  function roleFromGender(gender) { return gender === 'female' ? 'mother' : gender === 'male' ? 'father' : 'parent'; }
  function getParentEdges(childId) { return (state?.relationships?.parents || []).filter(edge => edge.childId === childId); }
  function getParentIds(childId) { return [...new Set(getParentEdges(childId).map(edge => edge.parentId).filter(id => personById(id)))]; }
  function getChildIds(parentId) { return [...new Set((state?.relationships?.parents || []).filter(edge => edge.parentId === parentId).map(edge => edge.childId).filter(id => personById(id)))]; }
  function getSpouseIds(personId) {
    return [...new Set((state?.relationships?.spouses || []).filter(edge => edge.personA === personId || edge.personB === personId).map(edge => edge.personA === personId ? edge.personB : edge.personA).filter(id => personById(id)))];
  }
  function getSiblingIds(personId) {
    const ids = new Set((state?.relationships?.siblings || []).filter(edge => edge.personA === personId || edge.personB === personId).map(edge => edge.personA === personId ? edge.personB : edge.personA));
    const parents = new Set(getParentIds(personId));
    if (parents.size) {
      for (const person of allPeople()) {
        if (person.id !== personId && getParentIds(person.id).some(parentId => parents.has(parentId))) ids.add(person.id);
      }
    }
    return [...ids].filter(id => personById(id));
  }
  function stableFamilyId(prefix, ids) {
    const text = JSON.stringify([...ids].map(String).sort());
    let hash = 2166136261;
    for (let i = 0; i < text.length; i += 1) hash = Math.imul(hash ^ text.charCodeAt(i), 16777619);
    return `${prefix}-${(hash >>> 0).toString(36)}`;
  }
  function normalizeRelationshipModel() {
    if (!state || !state.people) return;
    const oldFamilies = state.families || {};
    const hadModel = state.relationships?.version === 1;
    const model = { version: 1, parents: [], spouses: [], siblings: [] };
    const parentKeys = new Set(), spouseKeys = new Set(), siblingKeys = new Set();
    const addParent = (parentId, childId, role = 'parent') => {
      parentId = String(parentId || ''); childId = String(childId || '');
      if (!parentId || !childId || parentId === childId || !state.people[parentId] || !state.people[childId]) return;
      if (!['mother', 'father', 'parent'].includes(role)) role = 'parent';
      const key = `${parentId}|${childId}|${role}`;
      if (!parentKeys.has(key)) { parentKeys.add(key); model.parents.push({ parentId, childId, role }); }
    };
    const addSpouse = (a, b) => {
      if (!a || !b || a === b || !state.people[a] || !state.people[b]) return;
      const [personA, personB] = canonicalPair(a, b);
      const key = `${personA}|${personB}`;
      if (!spouseKeys.has(key)) { spouseKeys.add(key); model.spouses.push({ personA, personB }); }
    };
    const addSibling = (a, b) => {
      if (!a || !b || a === b || !state.people[a] || !state.people[b]) return;
      const [personA, personB] = canonicalPair(a, b);
      const key = `${personA}|${personB}`;
      if (!siblingKeys.has(key)) { siblingKeys.add(key); model.siblings.push({ personA, personB }); }
    };
    if (hadModel) {
      for (const edge of state.relationships.parents || []) addParent(edge.parentId, edge.childId, edge.role);
      for (const edge of state.relationships.spouses || []) addSpouse(edge.personA, edge.personB);
      for (const edge of state.relationships.siblings || []) addSibling(edge.personA, edge.personB);
    } else {
      // One-time migration from the earlier family-based format.
      for (const family of Object.values(oldFamilies)) {
        const parents = [...new Set((family?.parentIds || []).map(String).filter(id => state.people[id]))];
        const children = [...new Set((family?.children || []).map(String).filter(id => state.people[id]))];
        for (const childId of children) {
          for (const parentId of parents) addParent(parentId, childId, roleFromGender(state.people[parentId].gender));
          for (let i = 0; i < parents.length; i += 1) for (let j = i + 1; j < parents.length; j += 1) addSpouse(parents[i], parents[j]);
          for (let i = 0; i < children.length; i += 1) for (let j = i + 1; j < children.length; j += 1) addSibling(children[i], children[j]);
        }
        for (let i = 0; i < parents.length; i += 1) for (let j = i + 1; j < parents.length; j += 1) addSpouse(parents[i], parents[j]);
      }
    }
    state.relationships = model;
    rebuildFamilyIndex();
    normalizeTreeLayout();
  }
  function rebuildFamilyIndex() {
    if (!state) return;
    const families = { 'fam-root': { id: 'fam-root', parentIds: [], children: [], kind: 'root' } };
    const groups = new Map();
    const ensureFamily = parentIds => {
      const ids = [...new Set(parentIds)].map(String).filter(id => personById(id)).sort((a, b) => a.localeCompare(b, 'en'));
      if (!ids.length) return null;
      const key = JSON.stringify(ids);
      if (!groups.has(key)) {
        const id = stableFamilyId('relfam', ids);
        const family = { id, parentIds: ids, children: [], kind: 'family' };
        groups.set(key, family);
        families[id] = family;
      }
      return groups.get(key);
    };
    for (const person of allPeople()) {
      const parentIds = getParentIds(person.id);
      if (parentIds.length) {
        const family = ensureFamily(parentIds);
        if (!family.children.includes(person.id)) family.children.push(person.id);
      }
    }
    for (const edge of state.relationships?.spouses || []) ensureFamily([edge.personA, edge.personB]);

    // Explicit siblings with no known parents are shown as a parentless sibling group.
    const parented = new Set((state.relationships?.parents || []).map(edge => edge.childId));
    const siblingGraph = new Map();
    for (const edge of state.relationships?.siblings || []) {
      if (parented.has(edge.personA) || parented.has(edge.personB)) continue;
      if (!siblingGraph.has(edge.personA)) siblingGraph.set(edge.personA, new Set());
      if (!siblingGraph.has(edge.personB)) siblingGraph.set(edge.personB, new Set());
      siblingGraph.get(edge.personA).add(edge.personB);
      siblingGraph.get(edge.personB).add(edge.personA);
    }
    const visited = new Set();
    for (const personId of siblingGraph.keys()) {
      if (visited.has(personId)) continue;
      const stack = [personId], members = [];
      visited.add(personId);
      while (stack.length) {
        const id = stack.pop(); members.push(id);
        for (const siblingId of siblingGraph.get(id) || []) if (!visited.has(siblingId)) { visited.add(siblingId); stack.push(siblingId); }
      }
      if (members.length < 2) continue;
      const id = stableFamilyId('relsib', members);
      families[id] = { id, parentIds: [], children: members, kind: 'siblings' };
    }
    state.families = families;
    state.rootFamilyId = 'fam-root';
    for (const person of allPeople()) {
      const family = allFamilies().find(item => item.kind !== 'root' && (item.children || []).includes(person.id));
      if (family) person.parentFamilyId = family.id;
      else delete person.parentFamilyId;
    }
  }
  function familyAsChild(personId) {
    const person = personById(personId);
    if (person?.parentFamilyId && state?.families?.[person.parentFamilyId]) return state.families[person.parentFamilyId];
    return allFamilies().find(family => family.kind !== 'root' && (family.children || []).includes(personId)) || null;
  }
  function familiesForParent(personId) {
    return allFamilies().filter(family => family.kind !== 'root' && (family.parentIds || []).includes(personId));
  }
  function fullFamilyHasContinuation(family, personId) {
    return (family.children || []).some(id => personById(id)) ||
      (family.parentIds || []).some(id => id !== personId && personById(id));
  }
  function isTreePersonVisible(personId) {
    return !treeVisiblePersonIds || treeVisiblePersonIds.has(personId);
  }
  function familyHasContinuation(family, personId) {
    return (family.children || []).some(id => personById(id) && isTreePersonVisible(id)) ||
      (family.parentIds || []).some(id => id !== personId && personById(id) && isTreePersonVisible(id));
  }
  function ancestorsIncluding(personId) {
    const kept = new Set();
    const stack = [personId];
    while (stack.length) {
      const id = stack.pop();
      if (!id || kept.has(id) || !personById(id)) continue;
      kept.add(id);
      for (const parentId of getParentIds(id)) stack.push(parentId);
    }
    return kept;
  }
  function visibleTreePeople() {
    // The complete connected tree stays on screen while manual composition is available.
    return new Set(allPeople().map(person => person.id));
  }
  function personHref(person) {
    if (!person?.slug) return '#';
    return siteUrl(`people/${encodeURIComponent(person.slug)}.html`);
  }
  function initials(name) {
    const parts = safeText(name).split(/\s+/).filter(Boolean);
    return (parts.length > 1 ? parts[0][0] + parts[1][0] : (parts[0] || '?').slice(0, 2)).toLocaleUpperCase('ru-RU');
  }
  function yearOf(value) {
    const match = String(value || '').match(/(?:^|\D)(\d{4})(?:\D|$)/);
    return match ? match[1] : '';
  }
  function formatDate(value) {
    const raw = safeText(value);
    if (!raw) return '';
    const match = raw.match(/^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?/);
    if (!match) return raw;
    if (!match[2]) return match[1];
    const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3] || 1), 12);
    if (Number.isNaN(date.getTime())) return raw;
    return new Intl.DateTimeFormat('ru-RU', { day: match[3] ? 'numeric' : undefined, month: 'long', year: 'numeric' }).format(date);
  }
  function dateSpan(person) {
    const birth = yearOf(person?.birth) || '?';
    const death = yearOf(person?.death);
    return `${birth} — ${death || (person?.death ? '?' : 'н. в.')}`;
  }
  function genderClass(gender) {
    return ['female', 'male'].includes(gender) ? gender : 'unknown';
  }
  function genderLabel(gender) {
    if (gender === 'female') return 'Женский';
    if (gender === 'male') return 'Мужской';
    return 'Не указан';
  }
  function generationMap() {
    const generations = new Map();
    const queue = [];
    for (const person of allPeople()) {
      if (!getParentIds(person.id).length && !generations.has(person.id)) {
        generations.set(person.id, 0);
        queue.push(person.id);
      }
    }
    while (queue.length) {
      const id = queue.shift();
      const level = generations.get(id) ?? 0;
      for (const family of familiesForParent(id)) {
        for (const partnerId of family.parentIds || []) {
          if (!generations.has(partnerId)) { generations.set(partnerId, level); queue.push(partnerId); }
        }
        for (const childId of family.children || []) {
          if (!generations.has(childId)) { generations.set(childId, level + 1); queue.push(childId); }
        }
      }
    }
    for (const person of allPeople()) if (!generations.has(person.id)) generations.set(person.id, 0);
    return generations;
  }
  function lineageFor(personId) {
    const people = new Set();
    const families = new Set();
    const ancestorVisited = new Set();
    const descendantVisited = new Set();
    function walkAncestors(id) {
      if (!id || ancestorVisited.has(id)) return;
      ancestorVisited.add(id);
      people.add(id);
      const family = familyAsChild(id);
      if (!family || family.kind === 'siblings') return;
      if (family.parentIds?.length) families.add(family.id);
      for (const parentId of family.parentIds || []) walkAncestors(parentId);
    }
    function walkDescendants(id) {
      if (!id || descendantVisited.has(id)) return;
      descendantVisited.add(id);
      people.add(id);
      for (const family of familiesForParent(id)) {
        const children = family.children || [];
        if (!children.length) continue;
        families.add(family.id);
        for (const childId of children) walkDescendants(childId);
      }
    }
    walkAncestors(personId);
    walkDescendants(personId);
    return { people, families };
  }
  function branchList(personId) {
    const path = lineageFor(personId);
    const generations = generationMap();
    return [...path.people].filter(id => personById(id)).sort((a, b) => (generations.get(a) ?? 0) - (generations.get(b) ?? 0));
  }
  function siblingIds(personId) { return getSiblingIds(personId).filter(id => id !== personId); }

  async function getState() {
    try {
      const apiResponse = await fetch(siteUrl('api/state'), { headers: { 'Accept': 'application/json' } });
      if (apiResponse.ok) {
        const payload = await apiResponse.json();
        canEdit = true;
        return payload.state || payload;
      }
    } catch (_) {
      // GitHub Pages has no API; read the committed JSON file below.
    }
    const fileResponse = await fetch(siteUrl('data/family.json'), { headers: { 'Accept': 'application/json' }, cache: 'no-store' });
    if (!fileResponse.ok) throw new Error('Не удалось загрузить data/family.json.');
    const payload = await fileResponse.json();
    canEdit = false;
    return payload.state || payload;
  }
  async function saveState() {
    if (!canEdit) throw new Error('Запустите локальную версию через python3 server.py, чтобы сохранять изменения.');
    rebuildFamilyIndex();
    setSaveStatus('saving', 'Сохраняем…');
    try {
      const response = await fetch(siteUrl('api/state'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(state)
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || 'Не удалось сохранить изменения.');
      state = payload.state || state;
      if (state.relationships?.version === 1) rebuildFamilyIndex();
      normalizeTreeLayout();
      profileDirty = false;
      setSaveStatus('saved', 'Сохранено');
      return state;
    } catch (error) {
      setSaveStatus('unsaved', 'Не удалось сохранить');
      throw error;
    }
  }
  function treeLayoutSnapshot(layout = state?.treeLayout) {
    if (!layout || typeof layout !== 'object') return null;
    const positions = {};
    for (const [personId, point] of Object.entries(layout.positions || {})) {
      const x = finiteLayoutNumber(point?.x);
      const y = finiteLayoutNumber(point?.y);
      if (x !== null && y !== null) positions[personId] = { x, y };
    }
    const routes = {};
    for (const [familyId, point] of Object.entries(layout.routes || {})) {
      const x = finiteLayoutNumber(point?.x);
      const y = finiteLayoutNumber(point?.y);
      if (x !== null && y !== null) routes[familyId] = { x, y };
    }
    return { version: 1, positions, routes };
  }
  function queueTreeLayoutSave() {
    if (!canEdit || !state) return;
    // Keep a separate latest snapshot: saveState replaces `state` with the server
    // response, so a second drag made while the first POST is in flight must not vanish.
    pendingTreeLayoutDraft = treeLayoutSnapshot(ensureTreeLayout());
    layoutRevision += 1;
    setSaveStatus('unsaved', 'Есть несохранённые изменения');
    clearTimeout(layoutSaveTimer);
    layoutSaveTimer = setTimeout(() => flushTreeLayoutSave(), 360);
  }
  async function flushTreeLayoutSave() {
    if (!canEdit || layoutSaveInFlight || layoutSavedRevision >= layoutRevision) return;
    layoutSaveInFlight = true;
    try {
      while (layoutSavedRevision < layoutRevision) {
        const revision = layoutRevision;
        const draft = treeLayoutSnapshot(pendingTreeLayoutDraft);
        if (draft && state) state.treeLayout = draft;
        await saveState();
        layoutSavedRevision = revision;
        // A later drag may have happened during the request. Restore that local draft
        // before the next loop iteration instead of retaining the older server payload.
        if (layoutRevision > revision && pendingTreeLayoutDraft && state) {
          state.treeLayout = treeLayoutSnapshot(pendingTreeLayoutDraft);
        }
      }
      pendingTreeLayoutDraft = null;
      showToast('Раскладка древа сохранена');
    } catch (error) {
      setSaveStatus('unsaved', 'Не удалось сохранить раскладку');
      showToast(error.message || 'Не удалось сохранить раскладку.', true);
    } finally {
      layoutSaveInFlight = false;
    }
  }
  function setSaveStatus(status, label) {
    const target = $('#saveState');
    if (!target) return;
    target.classList.toggle('is-saving', status === 'saving');
    target.classList.toggle('is-unsaved', status === 'unsaved');
    target.innerHTML = `<i></i> ${escapeHtml(label)}`;
  }
  function markProfileDirty() {
    profileDirty = true;
    setSaveStatus('unsaved', 'Есть несохранённые изменения');
  }
  function showToast(message, isError = false) {
    const toast = $('#toast');
    if (!toast) return;
    toast.textContent = message;
    toast.classList.toggle('is-error', isError);
    toast.classList.add('is-visible');
    clearTimeout(toastTimeout);
    toastTimeout = setTimeout(() => toast.classList.remove('is-visible'), 3200);
  }
  function applyEditMode() {
    document.body.classList.toggle('edit-mode', isEditing);
    const toggle = $('#modeToggle');
    if (toggle) {
      toggle.hidden = !canEdit;
      toggle.disabled = !canEdit;
      toggle.setAttribute('aria-pressed', String(isEditing));
      const label = toggle.querySelector('span');
      if (label) label.textContent = isEditing ? 'Режим редактирования' : 'Режим просмотра';
      toggle.title = isEditing ? 'Нажмите, чтобы вернуться к просмотру' : 'Нажмите, чтобы включить редактирование';
    }
    const hint = $('#editHint');
    if (hint) hint.hidden = !isEditing;
    if ($('#profileRoot') && state) renderProfile();
    else if ($('#treeRoot') && state) renderTree();
  }

  // Family tree
  function renderPersonCard(personId, path, branchOwner = false, activeFamilyIds = [], togglePersonId = personId, branchOpenOverride = null) {
    const person = personById(personId);
    if (!person || !isTreePersonVisible(personId)) return '';
    const selected = personId === selectedPersonId;
    const related = path.people.has(personId) && !selected;
    const detail = person.occupation || person.birthPlace || '';
    if (treeRenderContext?.renderedPeople.has(personId)) {
      return `<div class="person-card-reference ${selected ? 'is-selected' : ''} ${related ? 'is-lineage-person' : ''}" data-person-id="${escapeHtml(personId)}" data-select-person="${escapeHtml(personId)}" tabindex="0" title="Эта карточка уже показана в другом месте древа" aria-label="${escapeHtml(person.name)} — карточка уже показана в другом месте древа"><span class="person-reference-icon" aria-hidden="true">↗</span><span class="person-reference-label">Уже есть на древе</span></div>`;
    }
    treeRenderContext?.renderedPeople.add(personId);
    return `<article class="person-card ${selected ? 'is-selected' : ''} ${related ? 'is-lineage-person' : ''}" data-person-id="${escapeHtml(personId)}" tabindex="0" aria-label="${escapeHtml(person.name)}">
      <span class="person-avatar ${genderClass(person.gender)}" aria-hidden="true">${escapeHtml(initials(person.name))}</span>
      <div class="person-card-copy">
        <a class="person-name" data-person-link href="${escapeHtml(personHref(person))}">${escapeHtml(person.name)}</a>
        <span class="person-years">${escapeHtml(dateSpan(person))}</span>
        ${detail ? `<span class="person-detail">${escapeHtml(detail)}</span>` : ''}
        <div class="card-bottom-row"><button class="card-select" type="button" data-select-person="${escapeHtml(personId)}" aria-pressed="${selected}">${selected ? 'Выбран' : 'Выбрать'}</button></div>
      </div>
    </article>`;
  }
  function renderPersonWithInlineParents(personId, path, branchOwner = false, activeFamilyIds = [], togglePersonId = personId, currentFamilyId = '') {
    const basicCard = () => renderPersonCard(personId, path, branchOwner, activeFamilyIds, togglePersonId);
    const parentFamily = familyAsChild(personId);
    if (!treeRenderContext || !parentFamily || parentFamily.kind === 'siblings' || parentFamily.id === currentFamilyId ||
      treeRenderContext.renderedFamilies.has(parentFamily.id) || treeRenderContext.renderedPeople.has(personId)) return basicCard();
    const parentIds = (parentFamily.parentIds || []).filter(id => personById(id) && isTreePersonVisible(id));
    if (!parentIds.length || parentIds.every(id => treeRenderContext.renderedPeople.has(id))) return basicCard();
    // A partner's parents belong in the same visible component: render their compact
    // ancestral row directly above the partner card instead of creating a detached root.
    treeRenderContext.renderedFamilies.add(parentFamily.id);
    const parentCards = parentIds.map(id => renderPersonCard(id, path)).join('');
    const personCard = renderPersonCard(personId, path, branchOwner, activeFamilyIds, togglePersonId);
    return `<div class="inline-ancestor-family" data-inline-ancestor-family-id="${escapeHtml(parentFamily.id)}" data-inline-ancestor-child-id="${escapeHtml(personId)}">
      <div class="inline-ancestor-parents">${parentCards}</div>
      <div class="inline-ancestor-child">${personCard}</div>
    </div>`;
  }
  function renderBranch(personId, path, familyTrail = new Set()) {
    if (!isTreePersonVisible(personId)) return '';
    const unions = familiesForParent(personId).filter(family => !familyTrail.has(family.id));
    const fullUnions = unions.filter(family => fullFamilyHasContinuation(family, personId));
    const visibleUnions = fullUnions.filter(family => familyHasContinuation(family, personId));
    const availableUnions = treeRenderContext
      ? visibleUnions.filter(family => !treeRenderContext.renderedFamilies.has(family.id))
      : visibleUnions;
    if (!fullUnions.length) return renderPersonCard(personId, path);
    if (!visibleUnions.length || !availableUnions.length) return renderPersonCard(personId, path, true);
    if (availableUnions.length > 1) return renderMultiUnion(personId, availableUnions, path, familyTrail);
    return renderFamily(availableUnions[0].id, path, new Set([...familyTrail, availableUnions[0].id]), personId);
  }
  function renderMultiUnion(personId, unions, path, familyTrail) {
    if (treeRenderContext) for (const family of unions) treeRenderContext.renderedFamilies.add(family.id);
    const specs = unions.map(family => ({
      family,
      partners: (family.parentIds || []).filter(id => id !== personId && personById(id) && isTreePersonVisible(id))
    }));
    const partneredFamilies = specs.filter(spec => spec.partners.length);
    const sideCount = Math.ceil(partneredFamilies.length / 2);
    const columnCount = sideCount * 2 + 1;
    const ownerColumn = sideCount + 1;
    const partnerColumns = new Map();
    partneredFamilies.forEach((spec, index) => {
      const distance = Math.floor(index / 2) + 1;
      partnerColumns.set(spec.family.id, index % 2 === 0 ? ownerColumn - distance : ownerColumn + distance);
    });
    const partnerMarkup = partneredFamilies.map(spec => {
      const column = partnerColumns.get(spec.family.id);
      return `<div class="multi-union-partners" data-family-id="${escapeHtml(spec.family.id)}" data-partner-column="${column}" style="grid-column:${column};grid-row:1">${spec.partners.map(id => renderPersonWithInlineParents(id, path, true, [spec.family.id], id, spec.family.id)).join('')}</div>`;
    }).join('');
    const childSets = specs.map(({ family }) => {
      const children = (family.children || []).filter(id => personById(id) && isTreePersonVisible(id));
      const childTrail = new Set([...familyTrail, family.id]);
      const liMarkup = children.map(childId => {
        const childPath = path.people.has(childId);
        return `<li class="tree-child ${childPath ? 'is-lineage' : ''}" data-child-id="${escapeHtml(childId)}">${renderBranch(childId, path, childTrail)}</li>`;
      }).join('');
      const familyLineage = path.families.has(family.id);
      const column = partnerColumns.get(family.id) || ownerColumn;
      return `<div class="multi-union-childset ${familyLineage ? 'is-lineage' : ''}" data-family-id="${escapeHtml(family.id)}" data-partner-column="${column}" style="grid-column:${column};grid-row:2">${children.length ? `<ul class="tree-children">${liMarkup}</ul>` : '<div class="multi-union-empty">Дети не указаны</div>'}</div>`;
    }).join('');
    return `<div class="multi-union-tree" data-multi-union-owner="${escapeHtml(personId)}" data-owner-column="${ownerColumn}" style="grid-template-columns:repeat(${columnCount},max-content)">
      <div class="multi-union-owner" data-owner-column="${ownerColumn}" style="grid-column:${ownerColumn};grid-row:1">${renderPersonCard(personId, path, true, unions.map(family => family.id), personId)}</div>
      ${partnerMarkup}
      ${childSets}
    </div>`;
  }
  function renderFamily(familyId, path, familyTrail = new Set(), branchOwnerId = '', expandBranchOwner = false) {
    const family = state?.families?.[familyId];
    if (!family || treeRenderContext?.renderedFamilies.has(familyId)) return '';
    treeRenderContext?.renderedFamilies.add(familyId);
    const parents = (family.parentIds || []).filter(id => personById(id) && isTreePersonVisible(id));
    const children = (family.children || []).filter(id => personById(id) && isTreePersonVisible(id));
    const hasChildren = children.length > 0;
    const familyLineage = path.families.has(familyId);
    const parentTrail = new Set([...familyTrail, familyId]);
    const parentCards = parents.map(id => expandBranchOwner && id === branchOwnerId
      ? renderBranch(id, path, parentTrail)
      : id === branchOwnerId
        ? renderPersonCard(id, path, Boolean(branchOwnerId), branchOwnerId ? [family.id] : [], id)
        : renderPersonWithInlineParents(id, path, Boolean(branchOwnerId), branchOwnerId ? [family.id] : [], id, family.id)).join('');
    const childTrail = parentTrail;
    const liMarkup = children.map(childId => {
      const childPath = path.people.has(childId);
      return `<li class="tree-child ${childPath ? 'is-lineage' : ''}" data-child-id="${escapeHtml(childId)}">${renderBranch(childId, path, childTrail)}</li>`;
    }).join('');
    return `<div class="family-node tree-family ${familyLineage ? 'is-lineage' : ''}" data-family-id="${escapeHtml(familyId)}">
      <div class="tree-parents ${parents.length < 2 ? 'single' : ''} ${hasChildren ? '' : 'no-connector'}">${parentCards}</div>
      ${hasChildren ? `<ul class="tree-children">${liMarkup}</ul>` : ''}
    </div>`;
  }
  function rootForestItems() {
    const visiblePeople = allPeople().filter(person => isTreePersonVisible(person.id));
    const visibleIds = new Set(visiblePeople.map(person => person.id));
    const visibleChildren = family => (family.children || []).filter(id => visibleIds.has(id));
    const siblingGroups = allFamilies()
      .filter(family => family.kind === 'siblings' && visibleChildren(family).length > 1)
      .map(family => ({ family, children: visibleChildren(family) }));
    const inSiblingGroup = new Set(siblingGroups.flatMap(group => group.children));
    const parentlessPeople = visiblePeople.filter(person =>
      !getParentIds(person.id).some(parentId => visibleIds.has(parentId)) && !inSiblingGroup.has(person.id)
    );
    const parentlessIds = new Set(parentlessPeople.map(person => person.id));
    // The featured person's blood line is the stable entry point to the main component.
    // It deliberately does not change when another card is selected.
    const featuredAncestors = state?.featuredPersonId ? ancestorsIncluding(state.featuredPersonId) : new Set();
    // A parentless spouse of someone who already belongs to an older generation is rendered in that union,
    // not again as a separate tree root. Keep a featured-line person as an entry point, however:
    // this lets its partner's newly entered parents be placed above the partner in that same tree.
    const nestedPartners = new Set();
    for (const family of allFamilies()) {
      const parentIds = (family.parentIds || []).filter(id => visibleIds.has(id));
      if (!parentIds.some(id => !parentlessIds.has(id))) continue;
      for (const id of parentIds) if (parentlessIds.has(id)) nestedPartners.add(id);
    }
    // Root grouping is data-driven and must not change when the highlighted person changes.
    const rootPeople = parentlessPeople.filter(person => !nestedPartners.has(person.id) || featuredAncestors.has(person.id));
    const rootIds = new Set(rootPeople.map(person => person.id));
    const adjacent = new Map();
    for (const id of rootIds) adjacent.set(id, new Set());
    const connectRoots = ids => {
      const roots = [...new Set(ids)].filter(id => rootIds.has(id));
      for (let i = 0; i < roots.length; i += 1) {
        for (let j = i + 1; j < roots.length; j += 1) {
          adjacent.get(roots[i]).add(roots[j]);
          adjacent.get(roots[j]).add(roots[i]);
        }
      }
    };
    for (const edge of state.relationships?.spouses || []) connectRoots([edge.personA, edge.personB]);
    for (const family of allFamilies()) connectRoots((family.parentIds || []).filter(id => visibleIds.has(id)));
    const items = siblingGroups.map(group => ({ kind: 'siblings', family: group.family, children: group.children }));
    const visited = new Set();
    const generations = generationMap();
    for (const person of rootPeople) {
      if (visited.has(person.id)) continue;
      const stack = [person.id], component = [];
      visited.add(person.id);
      while (stack.length) {
        const id = stack.pop(); component.push(id);
        for (const next of adjacent.get(id) || []) if (!visited.has(next)) { visited.add(next); stack.push(next); }
      }
      component.sort((a, b) => (generations.get(a) ?? 0) - (generations.get(b) ?? 0) || a.localeCompare(b));
      const representative = component[0];
      items.push({ kind: 'person', personId: representative });
    }
    const graph = new Map(visiblePeople.map(person => [person.id, new Set()]));
    const connectGraph = (a, b) => {
      if (!graph.has(a) || !graph.has(b) || a === b) return;
      graph.get(a).add(b); graph.get(b).add(a);
    };
    for (const edge of state.relationships?.parents || []) connectGraph(edge.parentId, edge.childId);
    for (const edge of state.relationships?.spouses || []) connectGraph(edge.personA, edge.personB);
    for (const edge of state.relationships?.siblings || []) connectGraph(edge.personA, edge.personB);
    const covered = new Set();
    const markConnected = startId => {
      const stack = [startId];
      while (stack.length) {
        const id = stack.pop();
        if (covered.has(id)) continue;
        covered.add(id);
        for (const next of graph.get(id) || []) if (!covered.has(next)) stack.push(next);
      }
    };
    for (const group of siblingGroups) for (const id of group.children) markConnected(id);
    for (const item of items.filter(entry => entry.kind === 'person')) markConnected(item.personId);
    // Recover gracefully from malformed cyclic parent data with no parentless people.
    for (const person of visiblePeople) {
      if (!covered.has(person.id)) {
        items.push({ kind: 'person', personId: person.id });
        markConnected(person.id);
      }
    }
    // Render the stable featured person's blood ancestors first. This is not affected by
    // clicking a card, but lets a spouse's newly added parents be pulled into that same
    // main component instead of claiming an isolated root before their child is reached.
    const priority = item => item.kind === 'person'
      ? (featuredAncestors.has(item.personId) ? 0 : 1)
      : ((item.children || []).some(id => featuredAncestors.has(id)) ? 0 : 1);
    return items.map((item, index) => ({ item, index })).sort((a, b) => priority(a.item) - priority(b.item) || a.index - b.index).map(entry => entry.item);
  }
  function relationshipComponentsForTree() {
    const people = allPeople().filter(person => isTreePersonVisible(person.id));
    const visibleIds = new Set(people.map(person => person.id));
    const order = new Map(people.map((person, index) => [person.id, index]));
    const adjacent = new Map(people.map(person => [person.id, new Set()]));
    const connect = (a, b) => {
      if (!a || !b || a === b || !visibleIds.has(a) || !visibleIds.has(b)) return;
      adjacent.get(a).add(b);
      adjacent.get(b).add(a);
    };
    for (const edge of state?.relationships?.parents || []) connect(edge.parentId, edge.childId);
    for (const edge of state?.relationships?.spouses || []) connect(edge.personA, edge.personB);
    for (const edge of state?.relationships?.siblings || []) connect(edge.personA, edge.personB);
    // Keep imported or incomplete relationship data connected as well: the generated
    // family index is an equally valid source of parent and co-parent links.
    for (const family of allFamilies()) {
      const parents = (family.parentIds || []).filter(id => visibleIds.has(id));
      const children = (family.children || []).filter(id => visibleIds.has(id));
      for (const parentId of parents) for (const childId of children) connect(parentId, childId);
      for (let index = 0; index < parents.length - 1; index += 1) connect(parents[index], parents[index + 1]);
      if (family.kind === 'siblings') {
        for (let index = 0; index < children.length - 1; index += 1) connect(children[index], children[index + 1]);
      }
    }
    const components = [];
    const seen = new Set();
    for (const person of people) {
      if (seen.has(person.id)) continue;
      const stack = [person.id];
      const component = [];
      seen.add(person.id);
      while (stack.length) {
        const personId = stack.pop();
        component.push(personId);
        for (const nextId of adjacent.get(personId) || []) {
          if (!seen.has(nextId)) {
            seen.add(nextId);
            stack.push(nextId);
          }
        }
      }
      component.sort((a, b) => (order.get(a) || 0) - (order.get(b) || 0));
      components.push(component);
    }
    const featuredId = state?.featuredPersonId;
    return components.map((component, index) => ({ component, index })).sort((a, b) => {
      const aFeatured = a.component.includes(featuredId);
      const bFeatured = b.component.includes(featuredId);
      if (aFeatured !== bFeatured) return aFeatured ? -1 : 1;
      return a.index - b.index;
    }).map(entry => entry.component);
  }
  function unifiedRowsForComponent(component) {
    const ids = new Set(component);
    const insertionOrder = new Map(allPeople().map((person, index) => [person.id, index]));
    const parentEdges = new Map();
    const parentsByChild = new Map(component.map(id => [id, new Set()]));
    const equalLevelPairs = new Map();
    const addParentEdge = (parentId, childId) => {
      if (!ids.has(parentId) || !ids.has(childId) || parentId === childId) return;
      const key = `${parentId}\u0000${childId}`;
      if (parentEdges.has(key)) return;
      parentEdges.set(key, [parentId, childId]);
      parentsByChild.get(childId)?.add(parentId);
    };
    const addEqualLevelPair = (personA, personB) => {
      if (!ids.has(personA) || !ids.has(personB) || personA === personB) return;
      const key = [personA, personB].sort((a, b) => a.localeCompare(b, 'en')).join('\u0000');
      equalLevelPairs.set(key, [personA, personB]);
    };
    for (const edge of state?.relationships?.parents || []) addParentEdge(edge.parentId, edge.childId);
    for (const edge of state?.relationships?.spouses || []) addEqualLevelPair(edge.personA, edge.personB);
    for (const family of allFamilies()) {
      const parents = (family.parentIds || []).filter(id => ids.has(id));
      const children = (family.children || []).filter(id => ids.has(id));
      for (const parentId of parents) for (const childId of children) addParentEdge(parentId, childId);
      for (let index = 0; index < parents.length - 1; index += 1) addEqualLevelPair(parents[index], parents[index + 1]);
    }
    const level = new Map(component.map(id => [id, 0]));
    // Every child belongs below each known parent; co-parents remain on one generation.
    // The bounded loop keeps malformed circular imports from locking the interface.
    const limit = Math.max(8, component.length * component.length * 2);
    let levelsStabilized = false;
    for (let iteration = 0; iteration < limit; iteration += 1) {
      let changed = false;
      for (const [parentId, childId] of parentEdges.values()) {
        const nextLevel = (level.get(parentId) || 0) + 1;
        if (nextLevel > (level.get(childId) || 0)) {
          level.set(childId, nextLevel);
          changed = true;
        }
      }
      for (const [personA, personB] of equalLevelPairs.values()) {
        const sharedLevel = Math.max(level.get(personA) || 0, level.get(personB) || 0);
        if ((level.get(personA) || 0) !== sharedLevel) { level.set(personA, sharedLevel); changed = true; }
        if ((level.get(personB) || 0) !== sharedLevel) { level.set(personB, sharedLevel); changed = true; }
      }
      // If a marriage has lifted a child into a later generation, bring that
      // child's ancestry forward too. Direct parents therefore stay in the row
      // immediately above their child instead of being left several rows away.
      for (const [parentId, childId] of parentEdges.values()) {
        const desiredParentLevel = Math.max(0, (level.get(childId) || 0) - 1);
        if (desiredParentLevel > (level.get(parentId) || 0)) {
          level.set(parentId, desiredParentLevel);
          changed = true;
        }
      }
      if (!changed) {
        levelsStabilized = true;
        break;
      }
    }
    // A malformed import can contain an ancestry cycle. Keep every card visible and
    // compact in that case rather than allocating thousands of empty generation rows.
    if (!levelsStabilized) {
      const usedLevels = [...new Set(component.map(id => level.get(id) || 0))].sort((a, b) => a - b);
      const compactLevel = new Map(usedLevels.map((value, index) => [value, index]));
      for (const personId of component) level.set(personId, compactLevel.get(level.get(personId) || 0) || 0);
    }
    const minLevel = Math.min(...component.map(id => level.get(id) || 0));
    if (minLevel > 0) for (const personId of component) level.set(personId, (level.get(personId) || 0) - minLevel);
    const byLevel = new Map();
    for (const personId of component) {
      const personLevel = level.get(personId) || 0;
      if (!byLevel.has(personLevel)) byLevel.set(personLevel, []);
      byLevel.get(personLevel).push(personId);
    }
    const maxLevel = Math.max(0, ...byLevel.keys());
    const featuredAncestors = state?.featuredPersonId ? ancestorsIncluding(state.featuredPersonId) : new Set();
    const rows = [];
    let previousPositions = new Map();
    const average = values => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : Number.POSITIVE_INFINITY;
    for (let personLevel = 0; personLevel <= maxLevel; personLevel += 1) {
      const members = byLevel.get(personLevel) || [];
      const parentPositionScore = personId => average([...parentsByChild.get(personId) || []]
        .map(parentId => previousPositions.get(parentId)).filter(Number.isFinite));
      const linked = new Map(members.map(personId => [personId, new Set()]));
      for (const [personA, personB] of equalLevelPairs.values()) {
        if (level.get(personA) !== personLevel || level.get(personB) !== personLevel) continue;
        linked.get(personA)?.add(personB);
        linked.get(personB)?.add(personA);
      }
      const groups = [];
      const grouped = new Set();
      for (const personId of members) {
        if (grouped.has(personId)) continue;
        const stack = [personId];
        const group = [];
        grouped.add(personId);
        while (stack.length) {
          const current = stack.pop();
          group.push(current);
          for (const nextId of linked.get(current) || []) {
            if (!grouped.has(nextId)) { grouped.add(nextId); stack.push(nextId); }
          }
        }
        group.sort((a, b) => {
          const scoreA = parentPositionScore(a);
          const scoreB = parentPositionScore(b);
          if (scoreA !== scoreB && (Number.isFinite(scoreA) || Number.isFinite(scoreB))) return scoreA - scoreB;
          return (insertionOrder.get(a) || 0) - (insertionOrder.get(b) || 0);
        });
        const scores = group.map(parentPositionScore).filter(Number.isFinite);
        groups.push({
          members: group,
          score: average(scores),
          featured: group.some(id => featuredAncestors.has(id)),
          order: Math.min(...group.map(id => insertionOrder.get(id) || 0))
        });
      }
      groups.sort((a, b) => {
        if (a.score !== b.score && (Number.isFinite(a.score) || Number.isFinite(b.score))) return a.score - b.score;
        if (a.featured !== b.featured) return a.featured ? -1 : 1;
        return a.order - b.order;
      });
      const row = groups.flatMap(group => group.members);
      previousPositions = new Map(row.map((personId, index) => [personId, index]));
      rows.push(row);
    }
    return rows;
  }
  function renderUnifiedForest(path) {
    const components = relationshipComponentsForTree();
    return components.map((component, componentIndex) => {
      const rows = unifiedRowsForComponent(component);
      const columnCount = Math.max(1, ...rows.map(row => row.length));
      const rowMarkup = rows.map((row, generation) => `<div class="unified-generation" data-unified-generation="${generation}">
        ${row.map((personId, column) => {
          const position = treeLayoutPosition(personId);
          return `<div class="unified-person" data-unified-person-id="${escapeHtml(personId)}" style="grid-column:${column + 1};grid-row:${generation + 1};--layout-x:${position.x}px;--layout-y:${position.y}px">${renderPersonCard(personId, path, true, [], personId)}</div>`;
        }).join('')}
      </div>`).join('');
      return `<section class="unified-tree" data-unified-tree="${componentIndex}" style="--unified-columns:${columnCount}" aria-label="Связанная часть родословного древа">${rowMarkup}</section>`;
    }).join('');
  }
  function renderTree() {
    const root = $('#treeRoot');
    if (!root || !state) return;
    if (!allPeople().length) {
      treeVisiblePersonIds = new Set();
      const emptyHelp = canEdit
        ? 'Включите редактирование и нажмите «Добавить человека», чтобы начать.'
        : 'Чтобы добавить первого родственника, откройте проект на компьютере и запустите python3 server.py. Подробная инструкция — в README.md.';
      root.innerHTML = `<div class="empty-tree-state"><span aria-hidden="true">✦</span><h3>Родословная пока пуста</h3><p>${escapeHtml(emptyHelp)}</p></div>`;
      updateCounts();
      updateInspector();
      updateAddButton();
      applySearchHighlight();
      scheduleTreeConnectors();
      return;
    }
    // The selection never changes the layout. Every person in each connected component
    // remains visible; this set only scopes card and connector highlighting.
    treeVisiblePersonIds = visibleTreePeople();
    const path = selectedPersonId ? lineageFor(selectedPersonId) : { people: new Set(), families: new Set() };
    const previousContext = treeRenderContext;
    treeRenderContext = { renderedPeople: new Set(), renderedFamilies: new Set() };
    let forestMarkup = '';
    try {
      // A connected relationship graph is drawn as one generation-based component.
      // Unlike root-only recursion, this never drops a spouse's ancestors, siblings or
      // another parental line into a detached mini-tree.
      forestMarkup = renderUnifiedForest(path);
    } finally {
      treeRenderContext = previousContext;
    }
    root.innerHTML = `<div class="tree-forest unified-forest">${forestMarkup}</div>`;
    updateCounts();
    updateInspector();
    updateAddButton();
    applySearchHighlight();
    scheduleTreeConnectors();
  }
  let connectorFrame = 0;
  function scheduleTreeConnectors() {
    if (connectorFrame) cancelAnimationFrame(connectorFrame);
    connectorFrame = requestAnimationFrame(() => {
      connectorFrame = 0;
      drawTreeConnectors();
    });
  }
  function drawTreeConnectors() {
    const svg = $('#treeConnectors');
    const world = $('#treeWorld');
    const root = $('#treeRoot');
    if (!svg || !world || !root || !state) return;
    const zoom = Number.parseFloat(world.style.zoom || '1') || 1;
    const worldRect = world.getBoundingClientRect();
    const toX = rect => (rect.left - worldRect.left + rect.width / 2) / zoom;
    const toLeft = rect => (rect.left - worldRect.left) / zoom;
    const toRight = rect => (rect.right - worldRect.left) / zoom;
    const toTop = rect => (rect.top - worldRect.top) / zoom;
    const toBottom = rect => (rect.bottom - worldRect.top) / zoom;
    const toCenterY = rect => ((rect.top + rect.bottom) / 2 - worldRect.top) / zoom;
    let width = Math.max(root.scrollWidth, root.offsetWidth, root.getBoundingClientRect().width / zoom, 1);
    let height = Math.max(root.scrollHeight, root.offsetHeight, root.getBoundingClientRect().height / zoom, 1);

    const selectedPath = selectedPersonId ? lineageFor(selectedPersonId) : { people: new Set(), families: new Set() };
    const personNodeSelector = '.person-card[data-person-id], .person-card-reference[data-person-id]';
    // Keep a small clearance from unrelated cards while preserving narrow spouse gaps.
    const routeClearance = 5;
    const portDistance = 8;
    const epsilon = .05;
    const normalPaths = new Set();
    const highlightedPaths = new Set();
    const layoutHandles = [];
    const cardObstacles = $$(personNodeSelector, root).map(node => {
      const rect = node.getBoundingClientRect();
      let radius = 9;
      try {
        const style = typeof window.getComputedStyle === 'function' ? window.getComputedStyle(node) : null;
        radius = Math.max(4, (Number.parseFloat(style?.borderTopLeftRadius) || radius) / zoom);
      } catch (_) {
        // The fallback radius is only used by the protective SVG mask.
      }
      return {
        node,
        id: node.dataset.personId || '',
        left: toLeft(rect), right: toRight(rect), top: toTop(rect), bottom: toBottom(rect),
        centerX: toX(rect), centerY: toCenterY(rect), radius
      };
    });
    const obstacleByNode = new Map(cardObstacles.map(obstacle => [obstacle.node, obstacle]));
    // CSS transforms used by manual placement do not always contribute to scrollWidth.
    // Grow the SVG to the live card bounds so moved cards and their connectors stay visible.
    width = Math.max(width, ...cardObstacles.map(card => card.right + 56));
    height = Math.max(height, ...cardObstacles.map(card => card.bottom + 56));
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.setAttribute('width', String(width));
    svg.setAttribute('height', String(height));
    svg.style.width = `${width}px`;
    svg.style.height = `${height}px`;
    const close = (a, b) => Math.abs(a - b) < epsilon;
    const samePoint = (a, b) => close(a.x, b.x) && close(a.y, b.y);
    const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
    const rounded = value => Number(Number(value).toFixed(2));
    const cleanPolyline = points => {
      const clean = [];
      for (const point of points || []) {
        if (!point || !Number.isFinite(point.x) || !Number.isFinite(point.y)) continue;
        const copy = { x: point.x, y: point.y };
        if (!clean.length || !samePoint(clean.at(-1), copy)) clean.push(copy);
      }
      return clean;
    };
    const pathD = points => {
      const clean = cleanPolyline(points);
      if (clean.length < 2) return '';
      return `M ${rounded(clean[0].x)} ${rounded(clean[0].y)}${clean.slice(1).map(point => ` L ${rounded(point.x)} ${rounded(point.y)}`).join('')}`;
    };
    const addNormalPath = points => {
      const d = pathD(points);
      if (d) normalPaths.add(d);
    };
    const addHighlightedPath = points => {
      const d = pathD(points);
      if (d) highlightedPaths.add(d);
    };
    const padded = (obstacle, padding = routeClearance) => ({
      left: obstacle.left - padding, right: obstacle.right + padding,
      top: obstacle.top - padding, bottom: obstacle.bottom + padding
    });
    const pointInsideCard = (point, obstacle, padding = routeClearance) => {
      const rect = padded(obstacle, padding);
      return point.x > rect.left + epsilon && point.x < rect.right - epsilon &&
        point.y > rect.top + epsilon && point.y < rect.bottom - epsilon;
    };
    const rangesOverlap = (a, b, c, d) => Math.max(Math.min(a, b), Math.min(c, d)) < Math.min(Math.max(a, b), Math.max(c, d)) - epsilon;
    const segmentHitsCard = (from, to, obstacle, padding = routeClearance) => {
      const rect = padded(obstacle, padding);
      if (close(from.x, to.x)) {
        return from.x > rect.left + epsilon && from.x < rect.right - epsilon &&
          rangesOverlap(from.y, to.y, rect.top, rect.bottom);
      }
      if (close(from.y, to.y)) {
        return from.y > rect.top + epsilon && from.y < rect.right - epsilon &&
          rangesOverlap(from.x, to.x, rect.left, rect.right);
      }
      // All routes created below are orthogonal. Treat an unexpected diagonal as unsafe
      // whenever its bounding box overlaps a card corridor.
      return rangesOverlap(from.x, to.x, rect.left, rect.right) && rangesOverlap(from.y, to.y, rect.top, rect.bottom);
    };
    const pathHitsCards = (points, startNode = null, endNode = null) => {
      const clean = cleanPolyline(points);
      if (clean.length < 2) return false;
      for (let index = 0; index < clean.length; index += 1) {
        for (const obstacle of cardObstacles) {
          const allowedStart = index === 0 && obstacle.node === startNode;
          const allowedEnd = index === clean.length - 1 && obstacle.node === endNode;
          if (!allowedStart && !allowedEnd && pointInsideCard(clean[index], obstacle)) return true;
        }
      }
      for (let index = 0; index < clean.length - 1; index += 1) {
        for (const obstacle of cardObstacles) {
          // A connector may start or end on the exact frame of its own card, but it can
          // never enter a different card or return through the source/target later.
          if (index === 0 && obstacle.node === startNode) continue;
          if (index === clean.length - 2 && obstacle.node === endNode) continue;
          if (segmentHitsCard(clean[index], clean[index + 1], obstacle)) return true;
        }
      }
      return false;
    };
    const pathCost = points => {
      const clean = cleanPolyline(points);
      let cost = Math.max(0, clean.length - 2) * 10;
      for (let index = 0; index < clean.length - 1; index += 1) {
        cost += Math.abs(clean[index + 1].x - clean[index].x) + Math.abs(clean[index + 1].y - clean[index].y);
      }
      return cost;
    };
    const uniqueNumbers = values => [...new Set(values.map(value => rounded(value)))];
    const pointWithinRoutingBounds = (point, bounds = null) => {
      if (!bounds) return true;
      if (Number.isFinite(bounds.minY) && point.y < bounds.minY - epsilon) return false;
      if (Number.isFinite(bounds.maxY) && point.y > bounds.maxY + epsilon) return false;
      return true;
    };
    const gridRoute = (start, end, bounds = null) => {
      // Candidate rails cover the usual tree. When a dense, irregular arrangement blocks
      // all of them, use an orthogonal visibility grid as the final routing pass.
      const minX = 1, maxX = Math.max(1, width - 1);
      const minY = 1, maxY = Math.max(1, height - 1);
      const xLanes = [start.x, end.x, minX, maxX];
      const yLanes = [start.y, end.y, minY, maxY];
      for (const obstacle of cardObstacles) {
        xLanes.push(clamp(obstacle.left - portDistance, minX, maxX), clamp(obstacle.right + portDistance, minX, maxX));
        yLanes.push(clamp(obstacle.top - portDistance, minY, maxY), clamp(obstacle.bottom + portDistance, minY, maxY));
      }
      const limitAxes = (values, anchors) => {
        const unique = uniqueNumbers(values).sort((a, b) => a - b);
        if (unique.length <= 140) return unique;
        const important = new Set(anchors.map(rounded));
        const middle = anchors.reduce((sum, value) => sum + value, 0) / Math.max(1, anchors.length);
        const nearby = [...unique].sort((a, b) => Math.abs(a - middle) - Math.abs(b - middle));
        for (const value of nearby) {
          if (important.size >= 140) break;
          important.add(value);
        }
        return [...important].sort((a, b) => a - b);
      };
      const xs = limitAxes(xLanes, [start.x, end.x, (start.x + end.x) / 2]);
      const ys = limitAxes(yLanes, [start.y, end.y, (start.y + end.y) / 2]);
      const nodeAt = Array.from({ length: xs.length }, () => Array(ys.length).fill(-1));
      const nodes = [];
      for (let xIndex = 0; xIndex < xs.length; xIndex += 1) {
        for (let yIndex = 0; yIndex < ys.length; yIndex += 1) {
          const point = { x: xs[xIndex], y: ys[yIndex] };
          if (!pointWithinRoutingBounds(point, bounds) || cardObstacles.some(obstacle => pointInsideCard(point, obstacle))) continue;
          nodeAt[xIndex][yIndex] = nodes.length;
          nodes.push({ x: point.x, y: point.y, xIndex, yIndex });
        }
      }
      const findNode = point => {
        const xIndex = xs.findIndex(value => close(value, point.x));
        const yIndex = ys.findIndex(value => close(value, point.y));
        return xIndex < 0 || yIndex < 0 ? -1 : nodeAt[xIndex][yIndex];
      };
      const startIndex = findNode(start);
      const endIndex = findNode(end);
      if (startIndex < 0 || endIndex < 0) return null;
      const heap = [];
      const heapPush = item => {
        heap.push(item);
        let index = heap.length - 1;
        while (index > 0) {
          const parent = Math.floor((index - 1) / 2);
          if (heap[parent].priority <= item.priority) break;
          heap[index] = heap[parent];
          index = parent;
        }
        heap[index] = item;
      };
      const heapPop = () => {
        if (!heap.length) return null;
        const first = heap[0];
        const last = heap.pop();
        if (heap.length && last) {
          let index = 0;
          while (index * 2 + 1 < heap.length) {
            let child = index * 2 + 1;
            if (child + 1 < heap.length && heap[child + 1].priority < heap[child].priority) child += 1;
            if (heap[child].priority >= last.priority) break;
            heap[index] = heap[child];
            index = child;
          }
          heap[index] = last;
        }
        return first;
      };
      const stateKey = (nodeIndex, direction) => nodeIndex * 3 + direction;
      const costs = new Map();
      const previous = new Map();
      const startState = stateKey(startIndex, 0);
      costs.set(startState, 0);
      heapPush({ state: startState, nodeIndex: startIndex, direction: 0, cost: 0, priority: Math.abs(start.x - end.x) + Math.abs(start.y - end.y) });
      let finishState = -1;
      while (heap.length) {
        const current = heapPop();
        if (!current || costs.get(current.state) !== current.cost) continue;
        if (current.nodeIndex === endIndex) { finishState = current.state; break; }
        const node = nodes[current.nodeIndex];
        const neighbours = [
          [node.xIndex - 1, node.yIndex, 1], [node.xIndex + 1, node.yIndex, 1],
          [node.xIndex, node.yIndex - 1, 2], [node.xIndex, node.yIndex + 1, 2]
        ];
        for (const [xIndex, yIndex, direction] of neighbours) {
          if (xIndex < 0 || yIndex < 0 || xIndex >= xs.length || yIndex >= ys.length) continue;
          const nextIndex = nodeAt[xIndex][yIndex];
          if (nextIndex < 0) continue;
          const next = nodes[nextIndex];
          if (pathHitsCards([node, next])) continue;
          const distance = Math.abs(next.x - node.x) + Math.abs(next.y - node.y);
          const turnCost = current.direction && current.direction !== direction ? 10 : 0;
          const cost = current.cost + distance + turnCost;
          const nextState = stateKey(nextIndex, direction);
          if (cost >= (costs.get(nextState) ?? Infinity)) continue;
          costs.set(nextState, cost);
          previous.set(nextState, current.state);
          const heuristic = Math.abs(next.x - end.x) + Math.abs(next.y - end.y);
          heapPush({ state: nextState, nodeIndex: nextIndex, direction, cost, priority: cost + heuristic });
        }
      }
      if (finishState < 0) return null;
      const route = [];
      let stateKeyCursor = finishState;
      while (true) {
        const nodeIndex = Math.floor(stateKeyCursor / 3);
        route.push({ x: nodes[nodeIndex].x, y: nodes[nodeIndex].y });
        const parent = previous.get(stateKeyCursor);
        if (parent === undefined) break;
        stateKeyCursor = parent;
      }
      return cleanPolyline(route.reverse());
    };
    const routeFreePoints = (start, end, bounds = null) => {
      if (!start || !end) return null;
      let best = null;
      const tried = new Set();
      const consider = points => {
        const clean = cleanPolyline(points);
        if (clean.length < 2 || clean.some(point => !pointWithinRoutingBounds(point, bounds))) return;
        const key = clean.map(point => `${rounded(point.x)},${rounded(point.y)}`).join(';');
        if (tried.has(key)) return;
        tried.add(key);
        if (pathHitsCards(clean)) return;
        const candidate = { points: clean, cost: pathCost(clean) };
        if (!best || candidate.cost < best.cost) best = candidate;
      };
      if (close(start.x, end.x) || close(start.y, end.y)) consider([start, end]);
      consider([start, { x: end.x, y: start.y }, end]);
      consider([start, { x: start.x, y: end.y }, end]);
      const minX = 1, maxX = Math.max(1, width - 1);
      const minY = 1, maxY = Math.max(1, height - 1);
      const xLanes = [start.x, end.x, minX, maxX];
      const yLanes = [start.y, end.y, minY, maxY];
      for (const obstacle of cardObstacles) {
        xLanes.push(clamp(obstacle.left - portDistance, minX, maxX), clamp(obstacle.right + portDistance, minX, maxX));
        yLanes.push(clamp(obstacle.top - portDistance, minY, maxY), clamp(obstacle.bottom + portDistance, minY, maxY));
      }
      const xs = uniqueNumbers(xLanes);
      const ys = uniqueNumbers(yLanes);
      for (const y of ys) consider([start, { x: start.x, y }, { x: end.x, y }, end]);
      for (const x of xs) consider([start, { x, y: start.y }, { x, y: end.y }, end]);
      const middleX = (start.x + end.x) / 2;
      const middleY = (start.y + end.y) / 2;
      const nearXs = [...xs].sort((a, b) => Math.abs(a - middleX) - Math.abs(b - middleX)).slice(0, 14);
      const nearYs = [...ys].sort((a, b) => Math.abs(a - middleY) - Math.abs(b - middleY)).slice(0, 14);
      for (const y of nearYs) {
        for (const x of nearXs) {
          consider([start, { x: start.x, y }, { x, y }, { x, y: end.y }, end]);
          consider([start, { x, y: start.y }, { x, y }, { x: end.x, y }, end]);
        }
      }
      return best?.points || gridRoute(start, end, bounds);
    };
    const endpointFor = (obstacle, side) => {
      if (side === 'left') return { x: obstacle.left, y: obstacle.centerY };
      if (side === 'right') return { x: obstacle.right, y: obstacle.centerY };
      if (side === 'top') return { x: obstacle.centerX, y: obstacle.top };
      return { x: obstacle.centerX, y: obstacle.bottom };
    };
    const portFor = (point, side) => {
      if (side === 'left') return { x: point.x - portDistance, y: point.y };
      if (side === 'right') return { x: point.x + portDistance, y: point.y };
      if (side === 'top') return { x: point.x, y: point.y - portDistance };
      return { x: point.x, y: point.y + portDistance };
    };
    const combinePolylines = (...parts) => cleanPolyline(parts.flat());
    const nearestFreeJunction = point => {
      if (!cardObstacles.some(obstacle => pointInsideCard(point, obstacle))) return point;
      const choices = [];
      for (const obstacle of cardObstacles) {
        choices.push(
          { x: point.x, y: obstacle.top - portDistance }, { x: point.x, y: obstacle.bottom + portDistance },
          { x: obstacle.left - portDistance, y: point.y }, { x: obstacle.right + portDistance, y: point.y }
        );
      }
      return choices.filter(candidate => !cardObstacles.some(obstacle => pointInsideCard(candidate, obstacle)))
        .sort((a, b) => Math.hypot(a.x - point.x, a.y - point.y) - Math.hypot(b.x - point.x, b.y - point.y))[0] || point;
    };
    const leavesCardOutward = (points, node, side, fromStart = true) => {
      if (!node || !side) return true;
      const clean = cleanPolyline(points);
      const endpoint = fromStart ? clean[0] : clean.at(-1);
      const sequence = fromStart ? clean.slice(1) : clean.slice(0, -1).reverse();
      for (const point of sequence) {
        if (side === 'right') {
          if (close(point.x, endpoint.x)) continue;
          return point.x > endpoint.x + epsilon;
        }
        if (side === 'left') {
          if (close(point.x, endpoint.x)) continue;
          return point.x < endpoint.x - epsilon;
        }
        if (side === 'top') {
          if (close(point.y, endpoint.y)) continue;
          return point.y < endpoint.y - epsilon;
        }
        if (side === 'bottom') {
          if (close(point.y, endpoint.y)) continue;
          return point.y > endpoint.y + epsilon;
        }
      }
      return true;
    };
    const safeConnector = ({ start, startNode = null, startSide = '', end, endNode = null, endSide = '', natural, via = null, routingBounds = null }) => {
      const direct = cleanPolyline(natural || [start, end]);
      const directLeavesCards = leavesCardOutward(direct, startNode, startSide, true) &&
        leavesCardOutward(direct, endNode, endSide, false);
      if (direct.length >= 2 && direct.every(point => pointWithinRoutingBounds(point, routingBounds)) && directLeavesCards && !pathHitsCards(direct, startNode, endNode)) return direct;
      const startPort = startNode && startSide ? portFor(start, startSide) : start;
      const endPort = endNode && endSide ? portFor(end, endSide) : end;
      const freeVia = via && !cardObstacles.some(obstacle => pointInsideCard(via, obstacle)) ? via : null;
      if (freeVia) {
        const first = routeFreePoints(startPort, freeVia, routingBounds);
        const second = routeFreePoints(freeVia, endPort, routingBounds);
        if (first && second) {
          const routed = combinePolylines([start], first, second, [end]);
          if (!pathHitsCards(routed, startNode, endNode)) return routed;
        }
      }
      const middle = routeFreePoints(startPort, endPort, routingBounds);
      if (middle) {
        const routed = combinePolylines([start], middle, [end]);
        if (!pathHitsCards(routed, startNode, endNode)) return routed;
      }
      // The SVG mask below still prevents an impossible/overlapping layout from drawing
      // through a card. In normal layouts the route above always supplies a clear corridor.
      return direct;
    };
    const childBranchPoints = childrenRow => Array.from(childrenRow.children)
      .filter(branch => branch.classList.contains('tree-child'))
      .map(branch => {
        // A child branch may contain that person's spouse card before the child card.
        // Target the actual child ID, never the first card nested in the family row.
        const childId = branch.dataset.childId;
        const node = $$(personNodeSelector, branch).find(candidate => candidate.dataset.personId === childId);
        const obstacle = node && obstacleByNode.get(node);
        if (!obstacle) return null;
        return { id: childId, node, obstacle, x: obstacle.centerX, y: obstacle.top };
      }).filter(Boolean);
    const personPointsForIds = (scope, personIds) => personIds.map(personId => {
      const node = $$(personNodeSelector, scope).find(candidate => candidate.dataset.personId === personId);
      const obstacle = node && obstacleByNode.get(node);
      if (!obstacle) return null;
      return { id: personId, node, obstacle, x: obstacle.centerX, y: obstacle.top };
    }).filter(Boolean);
    const drawChildBranch = (origin, points, options = {}) => {
      if (!origin?.point || !points.length) return;
      const originPoint = origin.point;
      const closestChildY = Math.min(...points.map(point => point.y));
      const verticalGap = closestChildY - originPoint.y;
      const preferredRailY = Math.abs(verticalGap) < 10
        ? originPoint.y + (verticalGap >= 0 ? 3 : -3)
        : originPoint.y + verticalGap / 2;
      const maxRailY = closestChildY - routeClearance;
      const requestedMinRailY = Number.isFinite(options.minRailY) ? options.minRailY : originPoint.y + 2;
      const minRailY = Math.max(originPoint.y + 2, requestedMinRailY);
      const hasDownwardCorridor = verticalGap > 0 && minRailY <= maxRailY;
      const branchY = hasDownwardCorridor
        ? clamp(preferredRailY, minRailY, maxRailY)
        : preferredRailY;
      const childXs = points.map(point => point.x);
      const leftX = Math.min(originPoint.x, ...childXs);
      const rightX = Math.max(originPoint.x, ...childXs);
      const trunk = [originPoint, { x: originPoint.x, y: branchY }];
      const rail = [{ x: leftX, y: branchY }, { x: rightX, y: branchY }];
      const leaves = points.map(point => [{ x: point.x, y: branchY }, { x: point.x, y: point.y }]);
      const exitsSource = !origin.node || origin.side !== 'bottom' || branchY >= originPoint.y - epsilon;
      const entersChildren = points.every(point => branchY <= point.y + epsilon);
      const networkIsClear = exitsSource && entersChildren &&
        !pathHitsCards(trunk, origin.node || null, null) && !pathHitsCards(rail) &&
        leaves.every((leaf, index) => !pathHitsCards(leaf, null, points[index].node));
      if (networkIsClear) {
        addNormalPath(trunk);
        addNormalPath(rail);
        leaves.forEach(addNormalPath);
        points.forEach(point => {
          if (selectedPath.people.has(point.id)) {
            addHighlightedPath([originPoint, { x: originPoint.x, y: branchY }, { x: point.x, y: branchY }, { x: point.x, y: point.y }]);
          }
        });
        return;
      }
      // A non-hierarchical or multi-union placement can put a card in the usual horizontal
      // corridor. Route every affected child independently through an empty lane instead.
      for (const point of points) {
        const natural = [originPoint, { x: originPoint.x, y: branchY }, { x: point.x, y: branchY }, { x: point.x, y: point.y }];
        const route = safeConnector({
          start: originPoint, startNode: origin.node || null, startSide: origin.side || '',
          end: { x: point.x, y: point.y }, endNode: point.node, endSide: 'top', natural,
          via: nearestFreeJunction({ x: point.x, y: branchY }),
          routingBounds: hasDownwardCorridor && point.y > originPoint.y
            ? { minY: originPoint.y, maxY: point.y }
            : null
        });
        addNormalPath(route);
        if (selectedPath.people.has(point.id)) addHighlightedPath(route);
      }
    };

    const usesUnifiedLayout = Boolean(root.querySelector('.unified-tree'));
    if (usesUnifiedLayout) {
      // Each person is placed only once in a generation row. Draw every normalized
      // family directly from those unique cards, so all branches in one connected
      // relationship graph remain one connected visual tree.
      for (const family of allFamilies()) {
        if (!family || family.kind === 'root' || family.kind === 'siblings') continue;
        const parentIds = (family.parentIds || []).filter(id => personById(id) && isTreePersonVisible(id));
        const childIds = (family.children || []).filter(id => personById(id) && isTreePersonVisible(id));
        const parentCards = parentIds.map(personId => {
          const node = $$(personNodeSelector, root).find(candidate => candidate.dataset.personId === personId);
          return node && obstacleByNode.get(node);
        }).filter(Boolean).sort((a, b) => a.left - b.left);
        if (!parentCards.length) continue;
        const childPoints = personPointsForIds(root, childIds);
        const savedRoute = treeLayoutRoute(family.id);
        let unionAnchor;
        let controlPoint;
        if (parentCards.length >= 2) {
          const unionY = parentCards.reduce((sum, card) => sum + card.centerY, 0) / parentCards.length;
          const middleGap = Math.floor((parentCards.length - 1) / 2);
          let middleHub = null;
          for (let index = 0; index < parentCards.length - 1; index += 1) {
            const leftCard = parentCards[index];
            const rightCard = parentCards[index + 1];
            const start = endpointFor(leftCard, 'right');
            const end = endpointFor(rightCard, 'left');
            const naturalHub = nearestFreeJunction({ x: (start.x + end.x) / 2, y: unionY });
            const hub = savedRoute || naturalHub;
            if (index === middleGap) middleHub = hub;
            const route = savedRoute
              ? safeConnector({
                start, startNode: leftCard.node, startSide: 'right', end, endNode: rightCard.node, endSide: 'left',
                natural: [start, hub, end], via: hub
              })
              : safeConnector({
                start, startNode: leftCard.node, startSide: 'right', end, endNode: rightCard.node, endSide: 'left',
                natural: [start, { x: start.x, y: unionY }, { x: end.x, y: unionY }, end], via: hub
              });
            addNormalPath(route);
            if (selectedPath.families.has(family.id)) addHighlightedPath(route);
          }
          controlPoint = middleHub || nearestFreeJunction({
            x: (parentCards[middleGap].right + parentCards[middleGap + 1].left) / 2,
            y: unionY
          });
          unionAnchor = { point: controlPoint };
        } else {
          const card = parentCards[0];
          const source = { point: endpointFor(card, 'bottom'), node: card.node, side: 'bottom' };
          const defaultControl = childPoints.length
            ? { x: source.point.x, y: source.point.y + Math.min(18, Math.max(8, (Math.min(...childPoints.map(point => point.y)) - source.point.y) / 3)) }
            : source.point;
          controlPoint = savedRoute || defaultControl;
          if (!samePoint(source.point, controlPoint)) {
            const route = safeConnector({
              start: source.point, startNode: source.node, startSide: source.side,
              end: controlPoint, natural: [source.point, controlPoint], via: controlPoint
            });
            addNormalPath(route);
            if (selectedPath.families.has(family.id)) addHighlightedPath(route);
          }
          unionAnchor = savedRoute ? { point: controlPoint } : { point: controlPoint };
        }
        // One movable control point belongs to a family relationship, never to the
        // relationship data itself. Dragging it only changes SVG routing on screen.
        if (parentCards.length >= 2 || childPoints.length) {
          layoutHandles.push({ familyId: family.id, point: controlPoint, manual: Boolean(savedRoute) });
        }
        if (childPoints.length) {
          drawChildBranch(unionAnchor, childPoints, {
            minRailY: Math.max(...parentCards.map(card => card.bottom)) + routeClearance
          });
        }
      }
    } else {
      // A conventional family row: the child branch begins at the exact midpoint of the
      // spouse connector. Each segment is checked against every visible card before drawing.
      for (const familyNode of $$('.tree-family', root)) {
      const parentRow = Array.from(familyNode.children).find(el => el.classList.contains('tree-parents'));
      if (!parentRow) continue;
      const childrenRow = Array.from(familyNode.children).find(el => el.classList.contains('tree-children'));
      const familyId = familyNode.dataset.familyId;
      const expectedParentIds = state.families?.[familyId]?.parentIds || [];
      const parentNodes = expectedParentIds.length
        ? expectedParentIds.map(personId => $$(personNodeSelector, parentRow).find(node => node.dataset.personId === personId)).filter(Boolean)
        : Array.from(parentRow.children).filter(el => el.classList.contains('person-card') || el.classList.contains('person-card-reference'));
      const parentCards = parentNodes.map(node => obstacleByNode.get(node)).filter(Boolean).sort((a, b) => a.left - b.left);
      if (!parentCards.length) continue;
      let unionAnchor;
      if (parentCards.length >= 2) {
        const unionY = parentCards.reduce((sum, card) => sum + card.centerY, 0) / parentCards.length;
        const middleGap = Math.floor((parentCards.length - 1) / 2);
        let middleHub = null;
        for (let index = 0; index < parentCards.length - 1; index += 1) {
          const leftCard = parentCards[index];
          const rightCard = parentCards[index + 1];
          const start = endpointFor(leftCard, 'right');
          const end = endpointFor(rightCard, 'left');
          const hub = nearestFreeJunction({ x: (start.x + end.x) / 2, y: unionY });
          if (index === middleGap) middleHub = hub;
          const route = safeConnector({
            start, startNode: leftCard.node, startSide: 'right', end, endNode: rightCard.node, endSide: 'left',
            natural: [start, { x: start.x, y: unionY }, { x: end.x, y: unionY }, end], via: hub
          });
          addNormalPath(route);
          if (selectedPath.families.has(familyId)) addHighlightedPath(route);
        }
        unionAnchor = {
          point: middleHub || nearestFreeJunction({
            x: (parentCards[middleGap].right + parentCards[middleGap + 1].left) / 2,
            y: unionY
          })
        };
      } else {
        const card = parentCards[0];
        unionAnchor = { point: endpointFor(card, 'bottom'), node: card.node, side: 'bottom' };
      }
      if (childrenRow) {
        drawChildBranch(unionAnchor, childBranchPoints(childrenRow), {
          minRailY: Math.max(...parentCards.map(card => card.bottom)) + routeClearance
        });
      }
    }

    // Parents pulled in above a spouse use the same family geometry, but are drawn inside
    // that spouse's column so they remain part of the one common tree component.
    for (const inlineFamily of $$('.inline-ancestor-family', root)) {
      const familyId = inlineFamily.dataset.inlineAncestorFamilyId;
      const family = state.families?.[familyId];
      if (!family) continue;
      const parentIds = (family.parentIds || []).filter(id => personById(id) && isTreePersonVisible(id));
      const childId = inlineFamily.dataset.inlineAncestorChildId;
      const parentCards = parentIds.map(personId => $$(personNodeSelector, inlineFamily)
        .find(node => node.dataset.personId === personId))
        .map(node => obstacleByNode.get(node)).filter(Boolean).sort((a, b) => a.left - b.left);
      const childPoints = personPointsForIds(inlineFamily, childId ? [childId] : []);
      if (!parentCards.length || !childPoints.length) continue;
      let unionAnchor;
      if (parentCards.length >= 2) {
        const unionY = parentCards.reduce((sum, card) => sum + card.centerY, 0) / parentCards.length;
        for (let index = 0; index < parentCards.length - 1; index += 1) {
          const leftCard = parentCards[index];
          const rightCard = parentCards[index + 1];
          const start = endpointFor(leftCard, 'right');
          const end = endpointFor(rightCard, 'left');
          const hub = nearestFreeJunction({ x: (start.x + end.x) / 2, y: unionY });
          const route = safeConnector({
            start, startNode: leftCard.node, startSide: 'right', end, endNode: rightCard.node, endSide: 'left',
            natural: [start, { x: start.x, y: unionY }, { x: end.x, y: unionY }, end], via: hub
          });
          addNormalPath(route);
          if (selectedPath.families.has(familyId)) addHighlightedPath(route);
        }
        const middle = Math.floor((parentCards.length - 1) / 2);
        unionAnchor = {
          point: nearestFreeJunction({
            x: (parentCards[middle].right + parentCards[middle + 1].left) / 2,
            y: unionY
          })
        };
      } else {
        const card = parentCards[0];
        unionAnchor = { point: endpointFor(card, 'bottom'), node: card.node, side: 'bottom' };
      }
      drawChildBranch(unionAnchor, childPoints, {
        minRailY: Math.max(...parentCards.map(card => card.bottom)) + routeClearance
      });
    }

    // Multi-union rows: partners may be separated by other cards. Their spouse and child
    // connectors use the same obstacle-aware router rather than travelling through a card.
    for (const group of $$('.multi-union-tree', root)) {
      const ownerId = group.dataset.multiUnionOwner;
      const ownerCell = Array.from(group.children).find(el => el.classList.contains('multi-union-owner'));
      const ownerNode = ownerCell && $$(personNodeSelector, ownerCell).find(node => node.dataset.personId === ownerId);
      const owner = ownerNode && obstacleByNode.get(ownerNode);
      if (!owner) continue;
      const ownerColumn = Number(group.dataset.ownerColumn || 0);
      const partnerCells = Array.from(group.children).filter(el => el.classList.contains('multi-union-partners'));
      const connectedPartnerFamilies = new Set();
      for (let index = 0; index < partnerCells.length; index += 1) {
        const partnerCell = partnerCells[index];
        const familyId = partnerCell.dataset.familyId;
        const family = state.families?.[familyId];
        const partnerIds = (family?.parentIds || []).filter(id => id !== ownerId);
        const partnerNode = $$(personNodeSelector, partnerCell).find(node => partnerIds.includes(node.dataset.personId));
        const partner = partnerNode && obstacleByNode.get(partnerNode);
        if (!partner) continue;
        connectedPartnerFamilies.add(familyId);
        const partnerColumn = Number(partnerCell.dataset.partnerColumn || 0);
        let start;
        let end;
        let hub;
        let natural;
        if (Math.abs(partnerColumn - ownerColumn) <= 1) {
          const ownerSide = partner.centerX < owner.centerX ? 'left' : 'right';
          const partnerSide = partner.centerX < owner.centerX ? 'right' : 'left';
          start = endpointFor(owner, ownerSide);
          end = endpointFor(partner, partnerSide);
          hub = nearestFreeJunction({ x: (start.x + end.x) / 2, y: (owner.centerY + partner.centerY) / 2 });
          natural = [start, { x: start.x, y: hub.y }, { x: end.x, y: hub.y }, end];
          const route = safeConnector({
            start, startNode: owner.node, startSide: ownerSide, end, endNode: partner.node, endSide: partnerSide,
            natural, via: hub
          });
          addNormalPath(route);
          if (selectedPath.families.has(familyId)) addHighlightedPath(route);
        } else {
          start = endpointFor(owner, 'top');
          end = endpointFor(partner, 'top');
          const spanLeft = Math.min(start.x, end.x);
          const spanRight = Math.max(start.x, end.x);
          const blockers = cardObstacles.filter(card => card.right > spanLeft && card.left < spanRight);
          const topRail = Math.min(...blockers.map(card => card.top)) - portDistance - index * 3;
          const bottomRail = Math.max(...blockers.map(card => card.bottom)) + portDistance + index * 3;
          const railY = topRail > 1 ? topRail : bottomRail;
          hub = nearestFreeJunction({ x: (start.x + end.x) / 2, y: railY });
          natural = [start, { x: start.x, y: hub.y }, { x: end.x, y: hub.y }, end];
          const route = safeConnector({
            start, startNode: owner.node, startSide: 'top', end, endNode: partner.node, endSide: 'top',
            natural, via: hub
          });
          addNormalPath(route);
          if (selectedPath.families.has(familyId)) addHighlightedPath(route);
        }
        const childSet = Array.from(group.children).find(el =>
          el.classList.contains('multi-union-childset') && el.dataset.familyId === familyId
        );
        const childrenRow = childSet && Array.from(childSet.children).find(el => el.classList.contains('tree-children'));
        if (childrenRow) {
          drawChildBranch({ point: hub }, childBranchPoints(childrenRow), {
            minRailY: Math.max(owner.bottom, partner.bottom) + routeClearance
          });
        }
      }
      for (const childSet of Array.from(group.children).filter(el =>
        el.classList.contains('multi-union-childset') && !connectedPartnerFamilies.has(el.dataset.familyId)
      )) {
        const childrenRow = Array.from(childSet.children).find(el => el.classList.contains('tree-children'));
        if (childrenRow) {
          drawChildBranch({ point: endpointFor(owner, 'bottom'), node: owner.node, side: 'bottom' }, childBranchPoints(childrenRow), {
            minRailY: owner.bottom + routeClearance
          });
        }
      }
    }
    }
    const maskId = 'tree-card-obstacle-mask';
    const maskCards = cardObstacles.map(card => `<rect x="${rounded(card.left - .25)}" y="${rounded(card.top - .25)}" width="${rounded(card.right - card.left + .5)}" height="${rounded(card.bottom - card.top + .5)}" rx="${rounded(card.radius)}" fill="#000"/>`).join('');
    const routeHandles = canArrangeTree() ? `<g class="tree-route-handles">${layoutHandles.map(handle => `<g class="tree-route-handle ${handle.manual ? 'is-manual' : ''}" data-route-handle="${escapeHtml(handle.familyId)}" data-route-x="${rounded(handle.point.x)}" data-route-y="${rounded(handle.point.y)}" role="button" tabindex="0" aria-label="Переместить точку линии семейной связи" title="Перетащите точку линии. Двойной щелчок — вернуть автоматическую трассировку."><circle class="tree-route-hit" cx="${rounded(handle.point.x)}" cy="${rounded(handle.point.y)}" r="14"/><circle class="tree-route-dot" cx="${rounded(handle.point.x)}" cy="${rounded(handle.point.y)}" r="5"/></g>`).join('')}</g>` : '';
    svg.innerHTML = `<defs><mask id="${maskId}" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" mask-type="luminance" x="0" y="0" width="${rounded(width)}" height="${rounded(height)}"><rect x="0" y="0" width="${rounded(width)}" height="${rounded(height)}" fill="#fff"/>${maskCards}</mask></defs><g class="edge-normal" mask="url(#${maskId})">${[...normalPaths].map(d => `<path d="${d}"/>`).join('')}</g><g class="edge-highlight" mask="url(#${maskId})">${[...highlightedPaths].map(d => `<path d="${d}"/>`).join('')}</g>${routeHandles}`;
  }
  function updateCounts() {
    const peopleEl = $('#peopleCount');
    if (peopleEl) peopleEl.textContent = String(allPeople().length);
    const gensEl = $('#generationCount');
    if (gensEl) {
      const levels = generationMap();
      const max = Math.max(0, ...levels.values());
      gensEl.textContent = allPeople().length ? String(max + 1) : '0';
    }
  }
  function updateAddButton() {
    const button = $('#addRelativeButton');
    if (button) button.disabled = !canEdit || !isEditing;
  }
  function updateInspector() {
    const target = $('#inspectorContent');
    if (!target || !state) return;
    const person = personById(selectedPersonId);
    if (!person) {
      target.innerHTML = !allPeople().length
        ? `<div class="empty-inspector"><span class="empty-branch">✳</span><h3>Начните родословную</h3><p>${isEditing ? 'Нажмите «Добавить человека» в панели над древом.' : 'На опубликованном шаблоне пока нет записей. Заполните локальную версию и отправьте её в GitHub.'}</p></div>`
        : '<div class="empty-inspector"><span class="empty-branch">✳</span><h3>Выберите человека</h3><p>Выделение покажет прямых предков и потомков. Структура древа не меняется; в режиме редактирования можно вручную настроить расположение карточек и линий.</p></div>';
      return;
    }
    const generations = generationMap();
    const personGeneration = (generations.get(person.id) ?? 0) + 1;
    const siblings = siblingIds(person.id);
    const ancestors = branchList(person.id);
    const city = person.residence || person.birthPlace || 'Место не указано';
    const branchMarkup = ancestors.map(id => {
      const relative = personById(id);
      if (!relative) return '';
      return `<div class="branch-person ${id === person.id ? 'current' : ''}"><span class="branch-dot"></span><span>${escapeHtml(relative.name)}</span></div>`;
    }).join('');
    target.innerHTML = `<div class="inspector-person">
        <span class="inspector-avatar ${genderClass(person.gender)}">${escapeHtml(initials(person.name))}</span>
        <div><h3>${escapeHtml(person.name)}</h3><p>${escapeHtml(dateSpan(person))}</p></div>
      </div>
      <div class="inspector-facts">
        <div class="inspector-fact"><span class="inspector-fact-icon">⌖</span><span><b>Место</b><br>${escapeHtml(city)}</span></div>
        <div class="inspector-fact"><span class="inspector-fact-icon">✦</span><span><b>Поколение</b><br>${personGeneration}-е · ${siblings.length ? `${siblings.length} ${russianCount(siblings.length, 'брат или сестра', 'брата или сестры', 'братьев и сестёр')}` : 'данные о сиблингах не указаны'}</span></div>
        ${person.occupation ? `<div class="inspector-fact"><span class="inspector-fact-icon">✎</span><span><b>Занятие</b><br>${escapeHtml(person.occupation)}</span></div>` : ''}
      </div>
      <div class="inspector-branch"><p class="inspector-branch-title">ПРЯМАЯ ВЕТВЬ · ПРЕДКИ И ПОТОМКИ</p>${branchMarkup}</div>
      <div class="inspector-buttons">
        <a class="inspector-link" href="${escapeHtml(personHref(person))}">Открыть карточку <span aria-hidden="true">↗</span></a>
        ${isEditing ? '<button class="inspector-add" type="button" id="inspectorEditRelationships">↔ Редактировать родственные связи</button>' : ''}
      </div>`;
    const relationshipsButton = $('#inspectorEditRelationships', target);
    if (relationshipsButton) relationshipsButton.addEventListener('click', () => openRelationshipsDialog(person.id));
  }
  function russianCount(count, one, few, many) {
    const n = Math.abs(count) % 100;
    const n1 = n % 10;
    if (n > 10 && n < 20) return many;
    if (n1 > 1 && n1 < 5) return few;
    if (n1 === 1) return one;
    return many;
  }
  function refreshTreeSelection() {
    const root = $('#treeRoot');
    if (!root || !state) return;
    const path = selectedPersonId ? lineageFor(selectedPersonId) : { people: new Set(), families: new Set() };
    $$('.person-card, .person-card-reference', root).forEach(card => {
      const personId = card.dataset.personId;
      const selected = personId === selectedPersonId;
      card.classList.toggle('is-selected', selected);
      card.classList.toggle('is-lineage-person', Boolean(path.people.has(personId) && !selected));
      const selectButton = $('[data-select-person]', card);
      if (selectButton) {
        selectButton.setAttribute('aria-pressed', String(selected));
        selectButton.textContent = selected ? 'Выбран' : 'Выбрать';
      }
    });
    updateInspector();
    applySearchHighlight();
    scheduleTreeConnectors();
  }
  function selectPerson(personId, shouldScroll = false) {
    if (!personById(personId)) return;
    selectedPersonId = personId;
    // Do not recreate the canvas just to select a card: manual coordinates and route
    // handles stay exactly where the editor placed them.
    refreshTreeSelection();
    if (shouldScroll) {
      requestAnimationFrame(() => {
        const card = document.querySelector(`.person-card[data-person-id="${CSS.escape(personId)}"], .person-card-reference[data-person-id="${CSS.escape(personId)}"]`);
        card?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
      });
    }
  }
  function applySearchHighlight() {
    if (!isTreePage) return;
    const query = searchQuery.trim().toLocaleLowerCase('ru-RU');
    $$('.person-card', $('#treeRoot')).forEach(card => {
      const person = personById(card.dataset.personId);
      const match = query && person?.name?.toLocaleLowerCase('ru-RU').includes(query);
      card.classList.toggle('search-match', Boolean(match));
      card.classList.toggle('search-muted', Boolean(query && !match));
    });
  }
  function renderSearchResults(value) {
    const results = $('#searchResults');
    if (!results) return;
    const query = safeText(value).toLocaleLowerCase('ru-RU');
    searchQuery = query;
    applySearchHighlight();
    if (!query) { results.hidden = true; results.innerHTML = ''; return; }
    const matches = allPeople().filter(person => person.name?.toLocaleLowerCase('ru-RU').includes(query)).slice(0, 8);
    results.innerHTML = matches.length ? matches.map(person => `<button class="search-result" type="button" data-search-person="${escapeHtml(person.id)}"><span class="result-avatar">${escapeHtml(initials(person.name))}</span><span><strong>${escapeHtml(person.name)}</strong><small>${escapeHtml(dateSpan(person))}</small></span></button>`).join('') : '<div class="search-empty">Никого не нашли. Проверьте написание имени.</div>';
    results.hidden = false;
  }

  // Add people and manage their nearest relationships separately.
  function openAddDialog(personId = selectedPersonId) {
    const dialog = $('#addDialog');
    const person = personById(personId);
    if (!dialog || !isEditing || !canEdit) return;
    const founderMode = allPeople().length === 0;
    const form = $('#addPersonForm');
    form.reset();
    $('#newPersonName').value = '';
    $('#newPersonBirth').value = '';
    $('#newPersonDeath').value = '';
    $('#newPersonGender').value = 'unknown';
    $('#addDialogTitle').textContent = founderMode ? 'Первый человек в родословной' : 'Добавить человека';
    $('#modalContext').textContent = founderMode
      ? 'Создайте первую карточку. Когда добавите ещё людей, выберите человека на древе и задайте связи в панели «Навигатор».'
      : person
        ? `Карточка «${person.name}» останется без новой связи, пока вы отдельно не укажете ближайших родственников.`
        : 'Сначала создайте карточку без обязательной родственной связи. После сохранения можно сразу указать родственников.';
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
    setTimeout(() => $('#newPersonName')?.focus(), 40);
  }
  let editingRelationshipsPersonId = '';
  let relationshipDraft = null;
  function relationshipSelections(personId) {
    const parentEdges = getParentEdges(personId);
    const mothers = parentEdges.filter(edge => edge.role === 'mother' || (edge.role === 'parent' && roleFromGender(personById(edge.parentId)?.gender) === 'mother')).map(edge => edge.parentId);
    const fathers = parentEdges.filter(edge => edge.role === 'father' || (edge.role === 'parent' && roleFromGender(personById(edge.parentId)?.gender) === 'father')).map(edge => edge.parentId);
    const unique = ids => [...new Set(ids.filter(id => personById(id)))];
    return {
      mothers: unique(mothers).slice(0, 1),
      fathers: unique(fathers).slice(0, 1),
      spouses: unique(getSpouseIds(personId)),
      siblings: unique(siblingIds(personId)),
      children: unique(getChildIds(personId))
    };
  }
  function renderPickedRelationships(key) {
    const target = $(`[data-picked-relationships="${key}"]`);
    if (!target || !relationshipDraft) return;
    const ids = relationshipDraft[key] || [];
    target.innerHTML = ids.length ? ids.map((id, index) => {
      const person = personById(id);
      if (!person) return '';
      const comma = index < ids.length - 1 ? '<span class="relationship-comma">, </span>' : '';
      return `<span class="relationship-picked-value"><span>${escapeHtml(person.name || 'Без имени')}</span><button type="button" data-remove-relationship="${escapeHtml(key)}" data-remove-person="${escapeHtml(id)}" aria-label="Убрать ${escapeHtml(person.name)} из списка">×</button></span>${comma}`;
    }).join('') : '<span class="relationship-placeholder">Не выбрано</span>';
  }
  function closeRelationshipSuggestions(exceptKey = '') {
    const groups = $('#relationshipPickerGroups');
    if (!groups) return;
    for (const input of $$('[data-relationship-search]', groups)) {
      if (input.dataset.relationshipSearch === exceptKey) continue;
      input.setAttribute('aria-expanded', 'false');
      const suggestions = $(`[data-relationship-suggestions="${input.dataset.relationshipSearch}"]`, groups);
      if (suggestions) suggestions.hidden = true;
    }
  }
  function renderRelationshipSuggestions(key, value) {
    const groups = $('#relationshipPickerGroups');
    const input = groups && $(`[data-relationship-search="${key}"]`, groups);
    const suggestions = groups && $(`[data-relationship-suggestions="${key}"]`, groups);
    if (!groups || !input || !suggestions || !relationshipDraft) return;
    const query = safeText(value).toLocaleLowerCase('ru-RU');
    closeRelationshipSuggestions(key);
    if (!query) {
      suggestions.hidden = true;
      suggestions.innerHTML = '';
      input.setAttribute('aria-expanded', 'false');
      return;
    }
    const multiple = input.closest('.relationship-picker-group')?.dataset.multiple === 'true';
    const chosen = new Set(relationshipDraft[key] || []);
    const matches = allPeople().filter(person => {
      if (person.id === editingRelationshipsPersonId) return false;
      if (multiple && chosen.has(person.id)) return false;
      return String(person.name || '').toLocaleLowerCase('ru-RU').includes(query);
    }).sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ru')).slice(0, 10);
    suggestions.innerHTML = matches.length ? matches.map(person => `<button class="relationship-suggestion" type="button" role="option" data-choose-relationship="${escapeHtml(key)}" data-person-id="${escapeHtml(person.id)}">
      <span class="relationship-suggestion-copy"><strong>${escapeHtml(person.name || 'Без имени')}</strong><small>${escapeHtml(dateSpan(person))}${person.occupation ? ` · ${escapeHtml(person.occupation)}` : ''}</small></span><span class="relationship-suggestion-add" aria-hidden="true">＋</span>
    </button>`).join('') : '<div class="relationship-no-match">Совпадений не найдено.</div>';
    suggestions.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }
  function renderRelationshipPicker(personId) {
    const groups = $('#relationshipPickerGroups');
    if (!groups) return;
    relationshipDraft = relationshipSelections(personId);
    for (const group of $$('.relationship-picker-group', groups)) {
      const key = group.dataset.relationGroup;
      const input = $(`[data-relationship-search="${key}"]`, group);
      const suggestions = $(`[data-relationship-suggestions="${key}"]`, group);
      if (input) { input.value = ''; input.setAttribute('aria-expanded', 'false'); }
      if (suggestions) { suggestions.hidden = true; suggestions.innerHTML = ''; }
      renderPickedRelationships(key);
    }
  }
  function openRelationshipsDialog(personId) {
    const dialog = $('#relationshipsDialog');
    const person = personById(personId);
    if (!dialog || !person || !isEditing || !canEdit) return;
    editingRelationshipsPersonId = person.id;
    const hasUnknownParent = getParentEdges(person.id).some(edge => edge.role === 'parent' && roleFromGender(personById(edge.parentId)?.gender) === 'parent');
    $('#relationshipsContext').textContent = `Редактирование связей для «${person.name}». Мать и отец выбираются по одному человеку; супругов, братьев и сестёр и детей можно указать несколько.${hasUnknownParent ? ' Сохранится также прежняя родительская связь с неуточнённой ролью.' : ''}`;
    renderRelationshipPicker(person.id);
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
  }
  async function handleRelationshipsSave(event) {
    event.preventDefault();
    const person = personById(editingRelationshipsPersonId);
    if (!person || !state.relationships || !relationshipDraft) return;
    const selections = {
      mothers: (relationshipDraft.mothers || []).slice(0, 1),
      fathers: (relationshipDraft.fathers || []).slice(0, 1),
      spouses: [...new Set(relationshipDraft.spouses || [])],
      siblings: [...new Set(relationshipDraft.siblings || [])],
      children: [...new Set(relationshipDraft.children || [])]
    };
    const relationships = state.relationships;
    const preserveUnknownParents = (relationships.parents || []).filter(edge => edge.childId === person.id && edge.role === 'parent' && roleFromGender(personById(edge.parentId)?.gender) === 'parent' && !selections.mothers.includes(edge.parentId) && !selections.fathers.includes(edge.parentId));
    relationships.parents = (relationships.parents || []).filter(edge => edge.childId !== person.id && edge.parentId !== person.id);
    relationships.parents.push(...preserveUnknownParents);
    relationships.spouses = (relationships.spouses || []).filter(edge => edge.personA !== person.id && edge.personB !== person.id);
    relationships.siblings = (relationships.siblings || []).filter(edge => edge.personA !== person.id && edge.personB !== person.id);
    const addParent = (parentId, childId, role) => relationships.parents.push({ parentId, childId, role });
    selections.mothers.forEach(parentId => addParent(parentId, person.id, 'mother'));
    selections.fathers.forEach(parentId => addParent(parentId, person.id, 'father'));
    selections.children.forEach(childId => addParent(person.id, childId, roleFromGender(person.gender)));
    selections.spouses.forEach(spouseId => {
      const [personA, personB] = canonicalPair(person.id, spouseId);
      relationships.spouses.push({ personA, personB });
    });
    selections.siblings.forEach(siblingId => {
      const [personA, personB] = canonicalPair(person.id, siblingId);
      relationships.siblings.push({ personA, personB });
    });
    normalizeRelationshipModel();
    try {
      await saveState();
      $('#relationshipsDialog')?.close?.();
      selectedPersonId = person.id;
      renderTree();
      showToast('Ближайшие родственные связи сохранены.');
    } catch (error) {
      showToast(error.message || 'Не удалось сохранить родственные связи.', true);
    }
  }
  async function handleAddPerson(event) {
    event.preventDefault();
    const name = safeText($('#newPersonName').value);
    if (!name || !canEdit || !state) return;
    const id = makeId('p');
    const person = {
      id, slug: '', name, gender: $('#newPersonGender').value || 'unknown',
      birth: safeText($('#newPersonBirth').value), death: safeText($('#newPersonDeath').value),
      birthPlace: '', deathPlace: '', residence: '', occupation: '', education: '', educationLevel: 'unknown',
      rank: '', awards: '', burialPlace: '', biography: '', stories: '', customFacts: [],
      facts: [], archives: [], photos: [], documents: []
    };
    state.people[id] = person;
    try {
      await saveState();
      $('#addDialog')?.close?.();
      if ($('#searchInput')) $('#searchInput').value = '';
      searchQuery = '';
      selectedPersonId = id;
      renderTree();
      if (allPeople().length > 1) openRelationshipsDialog(id);
      else showToast(`Карточка «${name}» создана. Добавьте ещё людей, затем укажите ближайшие связи.`);
    } catch (error) {
      showToast(error.message || 'Не удалось сохранить новую запись.', true);
    }
  }

  // Profile page
  function parentAncestors(personId) {
    const levels = new Map();
    const visited = new Set([personId]);
    let current = [personId];
    let depth = 1;
    while (current.length && depth <= 8) {
      const next = [];
      for (const id of current) {
        const family = familyAsChild(id);
        for (const parentId of family?.parentIds || []) {
          if (!visited.has(parentId) && personById(parentId)) {
            visited.add(parentId);
            next.push(parentId);
          }
        }
      }
      if (next.length) levels.set(depth, [...new Set(next)]);
      current = [...new Set(next)];
      depth += 1;
    }
    return levels;
  }
  function excerptLabel(depth) {
    if (depth === 1) return 'Родители';
    if (depth === 2) return 'Бабушки и дедушки';
    if (depth === 3) return 'Прабабушки и прадедушки';
    return `Прямые предки · уровень −${depth}`;
  }
  function renderProfileExcerpt(person) {
    const ancestors = parentAncestors(person.id);
    const levels = [...ancestors.keys()].sort((a, b) => b - a);
    const rows = levels.map(depth => {
      const cards = ancestors.get(depth).map(id => {
        const relative = personById(id);
        return `<a class="excerpt-person ancestor" href="${escapeHtml(personHref(relative))}">${escapeHtml(relative.name)}</a>`;
      }).join('');
      return `<div class="excerpt-generation"><span class="excerpt-generation-label">${escapeHtml(excerptLabel(depth))}</span>${cards}</div><div class="excerpt-arrow" aria-hidden="true">↓</div>`;
    }).join('');
    const siblings = [...new Set([person.id, ...siblingIds(person.id)])].filter(id => personById(id));
    const siblingCards = siblings.map(id => {
      const relative = personById(id);
      return `<a class="excerpt-person ${id === person.id ? 'current' : ''}" href="${escapeHtml(personHref(relative))}">${escapeHtml(relative.name)}</a>`;
    }).join('');
    const children = [...new Set(familiesForParent(person.id).flatMap(family => family.children || []))].filter(id => personById(id));
    const grandchildren = [...new Set(children.flatMap(childId => familiesForParent(childId).flatMap(family => family.children || [])))].filter(id => personById(id));
    const childRow = children.length ? `<div class="excerpt-arrow" aria-hidden="true">↓</div><div class="excerpt-generation"><span class="excerpt-generation-label">Дети</span>${children.map(id => { const relative = personById(id); return `<a class="excerpt-person descendant" href="${escapeHtml(personHref(relative))}">${escapeHtml(relative.name)}</a>`; }).join('')}</div>` : '';
    const grandchildRow = grandchildren.length ? `<div class="excerpt-arrow" aria-hidden="true">↓</div><div class="excerpt-generation"><span class="excerpt-generation-label">Внуки</span>${grandchildren.map(id => { const relative = personById(id); return `<a class="excerpt-person descendant" href="${escapeHtml(personHref(relative))}">${escapeHtml(relative.name)}</a>`; }).join('')}</div>` : '';
    return `<div class="excerpt-tree">${rows}<div class="excerpt-generation"><span class="excerpt-generation-label">${siblings.length > 1 ? 'Братья и сёстры' : 'Человек в древе'}</span>${siblingCards}</div>${childRow}${grandchildRow}</div>`;
  }
  function displayLocation(person) {
    return person.residence || person.birthPlace || '';
  }
  function renderHero(person) {
    const dates = [formatDate(person.birth), person.death ? formatDate(person.death) : ''].filter(Boolean).join(' — ') || 'Даты пока не указаны';
    const subtitle = [person.occupation, displayLocation(person)].filter(Boolean).join(' · ') || 'Семейная карточка';
    return `<section class="profile-hero profile-title-hero">
      <div class="profile-hero-copy"><div class="profile-eyebrow">ЧЕЛОВЕК · СЕМЕЙНЫЙ АРХИВ</div><h1>${escapeHtml(person.name)}</h1><div class="profile-dates">${escapeHtml(dates)}</div><div class="profile-subtitle">${escapeHtml(subtitle)}</div></div>
      <div class="profile-hero-actions"><div class="profile-hero-badge">Семейная карточка</div>${isEditing ? '<a class="profile-edit-jump" href="#profileEditForm">Остальные поля карточки ↓</a>' : ''}</div>
    </section>`;
  }
  function educationLevelLabel(level) {
    const labels = {
      unknown: 'Неизвестно', absent: 'Отсутствует', primary: 'Начальное', secondary: 'Среднее',
      complete_secondary: 'Полное среднее', vocational: 'Среднее профессиональное', higher: 'Высшее'
    };
    return labels[level] || labels.unknown;
  }
  function renderMainFacts(person) {
    const entries = [
      ['Пол', genderLabel(person.gender)], ['Дата рождения', formatDate(person.birth)], ['Место рождения', person.birthPlace],
      ['Дата смерти', formatDate(person.death)], ['Место смерти', person.deathPlace], ['Проживание', person.residence],
      ['Занятие', person.occupation], ['Уровень образования', educationLevelLabel(person.educationLevel)],
      ['Учебное заведение', person.education], ['Звание (воинское / учёное)', person.rank],
      ['Награды', person.awards], ['Место захоронения', person.burialPlace],
      ...(Array.isArray(person.customFacts) ? person.customFacts.filter(item => safeText(item.label) && safeText(item.value)).map(item => [item.label, item.value]) : [])
    ].filter(([, value]) => safeText(value));
    if (!entries.length) return '<div class="empty-materials">Основные сведения пока не заполнены.</div>';
    return `<dl class="facts-grid">${entries.map(([label, value]) => `<div class="fact-item"><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join('')}</dl>`;
  }
  function renderTimeline(person) {
    const facts = Array.isArray(person.facts) ? person.facts.filter(item => item.title || item.date || item.description) : [];
    if (!facts.length) return '<div class="empty-materials">Вехи жизни пока не добавлены. Их можно внести в режиме редактирования.</div>';
    return `<div class="life-timeline">${facts.map(item => `<article class="timeline-item"><div class="timeline-date">${escapeHtml(item.date || 'ДАТА НЕ УКАЗАНА')}</div><h3>${escapeHtml(item.title || 'Событие')}</h3>${item.description ? `<p>${escapeHtml(item.description)}</p>` : ''}</article>`).join('')}</div>`;
  }
  function renderArchives(person) {
    const archives = Array.isArray(person.archives)
      ? person.archives.filter(item => item.title || item.archive || item.summary || item.transcription || item.scan?.url)
      : [];
    if (!archives.length) return '<div class="empty-materials">Архивные записи не добавлены.</div>';
    return `<div class="archive-list">${archives.map(item => `<article class="archive-card"><div class="archive-icon" aria-hidden="true">▤</div><div><h3>${escapeHtml(item.title || 'Архивный источник')}</h3><div class="archive-meta">${[item.date, item.archive].filter(Boolean).map(escapeHtml).join(' · ') || 'Источник не указан'}</div>${item.scan?.url ? `<a class="archive-scan-link" href="${escapeHtml(siteAssetUrl(item.scan.url))}" target="_blank" rel="noopener" download>↗ Открыть скан: ${escapeHtml(item.scan.name || 'файл')}</a>` : ''}${item.summary ? `<p class="archive-summary">${escapeHtml(item.summary)}</p>` : ''}${item.transcription ? `<details class="archive-transcription"><summary>Расшифровка документа</summary><p>${escapeHtml(item.transcription)}</p></details>` : ''}</div></article>`).join('')}</div><p class="archive-disclaimer">Архивные источники, сканы и расшифровки добавляются в режиме редактирования.</p>`;
  }
  function renderAttachmentUploader(type) {
    if (!isEditing) return '';
    const isPhoto = type === 'photos';
    const inputId = isPhoto ? 'profilePhotoUpload' : 'profileDocumentUpload';
    const title = isPhoto ? 'Прикрепить фотографии' : 'Прикрепить файлы и документы';
    const hint = isPhoto
      ? 'JPG, PNG, WebP и другие изображения · до 16 МБ на файл. Первое фото станет портретом.'
      : 'PDF, сканы и любые другие файлы · до 16 МБ на файл.';
    return `<div class="upload-box profile-attachment-uploader"><strong>${title}</strong><p>${hint}</p><input id="${inputId}" type="file" ${isPhoto ? 'accept="image/*"' : ''} multiple aria-label="${title}"></div>`;
  }
  function renderAttachmentRemove(type, index, name) {
    if (!isEditing) return '';
    return `<button class="attachment-remove" type="button" data-remove-upload="${type}" data-upload-index="${index}" aria-label="Убрать файл: ${escapeHtml(name || 'вложение')}" title="Убрать вложение">×</button>`;
  }
  function renderPhotos(person) {
    const photos = (person.photos || []).map((file, index) => ({ file, index })).filter(item => item.file.url);
    const uploader = renderAttachmentUploader('photos');
    if (!photos.length) return `${uploader}<div class="empty-materials">Фотографий пока нет. Прикрепите изображения прямо здесь.</div>`;
    return `${uploader}<div class="photo-grid">${photos.map(({ file, index }) => `<figure class="photo-tile"><a href="${escapeHtml(siteAssetUrl(file.url))}" target="_blank" rel="noopener"><img src="${escapeHtml(siteAssetUrl(file.url))}" alt="${escapeHtml(file.name || person.name)}" loading="lazy"></a><figcaption><span>${escapeHtml(file.name || 'Фотография')}</span>${renderAttachmentRemove('photos', index, file.name)}</figcaption></figure>`).join('')}</div>`;
  }
  function renderDocuments(person) {
    const files = (person.documents || []).map((file, index) => ({ file, index })).filter(item => item.file.url);
    const uploader = renderAttachmentUploader('documents');
    if (!files.length) return `${uploader}<div class="empty-materials">Файлы и сканы документов не прикреплены. Добавьте их прямо здесь.</div>`;
    return `${uploader}<div class="file-list">${files.map(({ file, index }) => `<div class="file-row"><a class="file-row-link" href="${escapeHtml(siteAssetUrl(file.url))}" target="_blank" rel="noopener" download><span class="file-icon">↗</span><span class="file-row-copy"><strong>${escapeHtml(file.name || 'Вложение')}</strong><small>${escapeHtml(file.mimeType || 'Файл')} · ${formatBytes(file.size || 0)}</small></span></a>${renderAttachmentRemove('documents', index, file.name)}</div>`).join('')}</div>`;
  }
  function renderProfileTreeAside(person) {
    return `<aside class="profile-tree-column"><section class="profile-section profile-tree-card"><div class="section-head"><div><div class="section-label">СЕМЕЙНЫЕ СВЯЗИ</div><h2>Фрагмент древа</h2></div></div>${renderProfileExcerpt(person)}<p class="profile-side-note">Только прямые предки, братья и сёстры, дети и внуки; боковые ветви не включены.</p></section></aside>`;
  }
  function renderProfileRight(person) {
    const photo = (person.photos || []).find(file => file.url && String(file.mimeType || '').startsWith('image/'));
    const portrait = photo
      ? `<img src="${escapeHtml(siteAssetUrl(photo.url))}" alt="Портрет: ${escapeHtml(person.name)}">`
      : `<span class="profile-photo-initials">${escapeHtml(initials(person.name))}</span>`;
    return `<aside class="profile-right-column">
      <section class="profile-section profile-photo-panel"><div class="profile-photo-frame">${portrait}</div>${!photo ? '<p class="profile-side-note">Фотографию можно добавить в режиме редактирования.</p>' : ''}${isEditing ? '<a class="profile-upload-jump" href="#profilePhotos">＋ Добавить фото</a>' : ''}</section>
      <section class="profile-section profile-data-panel"><div class="section-head"><div><div class="section-label">АНКЕТА</div><h2>Основные данные</h2></div></div>${renderMainFacts(person)}${isEditing ? '<button class="add-custom-fact-link" id="addCustomFactShortcut" type="button">＋ Добавить графу</button>' : ''}</section>
      <section class="profile-section profile-timeline-panel"><div class="section-head"><div><div class="section-label">ХРОНОЛОГИЯ</div><h2>Вехи жизни</h2></div>${isEditing ? '<button class="timeline-add-button" id="addTimelineFactShortcut" type="button">＋ Событие</button>' : ''}</div>${renderTimeline(person)}</section>
    </aside>`;
  }
  function renderProfileView(person) {
    return `<div class="profile-layout">${renderProfileRight(person)}<div class="profile-content">
      <section class="profile-section"><div class="section-head"><div><div class="section-label">ИСТОРИЯ ЧЕЛОВЕКА</div><h2>Биография</h2></div></div>${isEditing ? `<div class="editor-field profile-inline-editor"><label for="profileBiographyInput">Текст биографии</label><textarea class="editor-control profile-inline-textarea" id="profileBiographyInput" data-inline-profile-field="biography" placeholder="Связный рассказ: жизнь, занятия, важные периоды и обстоятельства…">${escapeHtml(person.biography || '')}</textarea></div>` : `<p class="biography-text">${escapeHtml(person.biography || 'Биография пока не добавлена.')}</p>`}</section>
      <section class="profile-section"><div class="section-head"><div><div class="section-label">СЕМЕЙНАЯ ПАМЯТЬ</div><h2>Интересные факты и истории</h2></div></div>${isEditing ? `<div class="editor-field profile-inline-editor"><label for="profileStoriesInput">Текст семейных историй</label><textarea class="editor-control profile-inline-textarea" id="profileStoriesInput" data-inline-profile-field="stories" placeholder="Семейные предания, характерные истории, детали быта, необычные факты…">${escapeHtml(person.stories || '')}</textarea></div>` : `<p class="biography-text">${escapeHtml(person.stories || 'Факты и истории пока не добавлены.')}</p>`}</section>
      <section class="profile-section" id="profileArchives"><div class="section-head"><div><div class="section-label">ИСТОЧНИКИ</div><h2>Архивные записи</h2></div>${isEditing ? '<button class="timeline-add-button" id="addArchiveShortcut" type="button">＋ Источник</button>' : `<span class="section-count">${(person.archives || []).length} документов</span>`}</div>${renderArchives(person)}</section>
      <section class="profile-section" id="profilePhotos"><div class="section-head"><div><div class="section-label">СЕМЕЙНЫЙ АЛЬБОМ</div><h2>Дополнительные фотографии</h2></div></div>${renderPhotos(person)}</section>
      <section class="profile-section"><div class="section-head"><div><div class="section-label">СКАНЫ И ВЛОЖЕНИЯ</div><h2>Файлы</h2></div></div>${renderDocuments(person)}</section>
    </div>${renderProfileTreeAside(person)}</div>`;
  }
  function renderCustomFactEditor(fields = []) {
    if (!fields.length) return '<div class="custom-facts-empty">Дополнительных граф пока нет. Нажмите «Добавить графу», чтобы создать собственную пару «название — значение».</div>';
    return fields.map((item, index) => `<div class="archive-edit-row custom-fact-row" data-custom-fact-row>
      <button class="archive-remove" type="button" data-remove-custom-fact="${index}" aria-label="Удалить дополнительную графу">×</button>
      <div class="archive-edit-grid">
        <div class="editor-field"><label>Название графы</label><input class="editor-control" data-custom-fact-field="label" value="${escapeHtml(item.label || '')}" placeholder="Например, вероисповедание"></div>
        <div class="editor-field"><label>Значение</label><input class="editor-control" data-custom-fact-field="value" value="${escapeHtml(item.value || '')}" placeholder="Введите значение"></div>
      </div>
    </div>`).join('');
  }
  function renderArchiveEditor(archives = []) {
    if (!archives.length) archives = [{}];
    return archives.map((item, index) => {
      const archiveId = item.id || makeId('archive');
      const scan = item.scan?.url ? item.scan : null;
      return `<div class="archive-edit-row" data-archive-row data-archive-id="${escapeHtml(archiveId)}">
        <button class="archive-remove" type="button" data-remove-archive="${index}" aria-label="Удалить архивный источник">×</button>
        <div class="archive-edit-grid">
          <div class="editor-field"><label>Название источника / документа</label><input class="editor-control" data-archive-field="title" value="${escapeHtml(item.title || '')}" placeholder="Например, метрическая книга о рождении"></div>
          <div class="editor-field"><label>Дата или год</label><input class="editor-control" data-archive-field="date" value="${escapeHtml(item.date || '')}" placeholder="ГГГГ или точная дата"></div>
          <div class="editor-field full"><label>Архив, коллекция и шифр</label><input class="editor-control" data-archive-field="archive" value="${escapeHtml(item.archive || '')}" placeholder="Название архива · фонд · опись · дело · лист"></div>
          <div class="editor-field full archive-scan-field"><label for="archiveScanInput-${escapeHtml(archiveId)}">Скан источника</label>
            ${scan ? `<div class="archive-scan-current"><a href="${escapeHtml(siteAssetUrl(scan.url))}" target="_blank" rel="noopener" download>↗ ${escapeHtml(scan.name || 'Открыть скан')}</a><button class="archive-scan-remove" type="button" data-remove-archive-scan="${escapeHtml(archiveId)}">Убрать скан</button></div>` : '<p class="archive-scan-empty">Скан не прикреплён.</p>'}
            <input type="hidden" data-archive-scan-meta value="${escapeHtml(JSON.stringify(scan))}">
            <input class="archive-scan-input" id="archiveScanInput-${escapeHtml(archiveId)}" type="file" data-archive-scan-upload="${escapeHtml(archiveId)}" accept="image/*,.pdf,application/pdf" aria-label="Прикрепить скан архивного источника">
          </div>
          <div class="editor-field full"><label>Расшифровка документа</label><textarea class="editor-control archive-transcription-input" data-archive-field="transcription" placeholder="Введите расшифровку текста документа…">${escapeHtml(item.transcription || '')}</textarea></div>
          <div class="editor-field full"><label>Краткое описание / что подтверждает источник</label><textarea class="editor-control" data-archive-field="summary" placeholder="Необязательная заметка к источнику…">${escapeHtml(item.summary || '')}</textarea></div>
        </div>
      </div>`;
    }).join('');
  }
  function renderFactEditor(facts = []) {
    if (!facts.length) facts = [{}];
    return facts.map((item, index) => `<div class="archive-edit-row fact-edit-row" data-fact-row>
      <button class="archive-remove" type="button" data-remove-fact="${index}" aria-label="Удалить событие">×</button>
      <div class="archive-edit-grid">
        <div class="editor-field"><label>Дата / год</label><input class="editor-control" data-fact-field="date" value="${escapeHtml(item.date || '')}" placeholder="ГГГГ"></div>
        <div class="editor-field"><label>Событие</label><input class="editor-control" data-fact-field="title" value="${escapeHtml(item.title || '')}" placeholder="Например, переезд"></div>
        <div class="editor-field full"><label>Описание</label><textarea class="editor-control" data-fact-field="description" placeholder="Дополнительные подробности…">${escapeHtml(item.description || '')}</textarea></div>
      </div>
    </div>`).join('');
  }
  function renderProfileEditor(person) {
    return `<form class="profile-editor" id="profileEditForm">
      <div class="editor-title-row"><div><div class="section-label">РЕДАКТИРОВАНИЕ КАРТОЧКИ</div><h2>Редактировать карточку</h2><p>Биография и истории редактируются в разделах выше; события добавляются в «Вехи жизни». Название источника, скан и расшифровку вносите в архивные записи. Фотографии и файлы прикрепляются в своих разделах. Текстовые изменения сохраните кнопкой ниже.</p></div><span class="profile-hero-badge" style="color:#667b68;border-color:#cfdbce">ID · ${escapeHtml(person.id)}</span></div>
      <div class="editor-grid">
        <div class="editor-field full"><label for="editName">Полное имя</label><input class="editor-control" id="editName" name="name" required maxlength="140" value="${escapeHtml(person.name || '')}"></div>
        <div class="editor-field"><label for="editGender">Пол</label><select class="editor-control" id="editGender" name="gender"><option value="unknown" ${person.gender === 'unknown' || !person.gender ? 'selected' : ''}>Не указан</option><option value="female" ${person.gender === 'female' ? 'selected' : ''}>Женский</option><option value="male" ${person.gender === 'male' ? 'selected' : ''}>Мужской</option></select></div>
        <div class="editor-field"><label for="editBirth">Дата рождения</label><input class="editor-control" id="editBirth" name="birth" value="${escapeHtml(person.birth || '')}" placeholder="ГГГГ-ММ-ДД или только год"></div>
        <div class="editor-field"><label for="editDeath">Дата смерти</label><input class="editor-control" id="editDeath" name="death" value="${escapeHtml(person.death || '')}" placeholder="Оставьте пустым, если жив(а)"></div>
        <div class="editor-field"><label for="editBirthPlace">Место рождения</label><input class="editor-control" id="editBirthPlace" name="birthPlace" value="${escapeHtml(person.birthPlace || '')}"></div>
        <div class="editor-field"><label for="editDeathPlace">Место смерти</label><input class="editor-control" id="editDeathPlace" name="deathPlace" value="${escapeHtml(person.deathPlace || '')}"></div>
        <div class="editor-field"><label for="editResidence">Где жил(а)</label><input class="editor-control" id="editResidence" name="residence" value="${escapeHtml(person.residence || '')}"></div>
        <div class="editor-field"><label for="editOccupation">Профессия / занятие</label><input class="editor-control" id="editOccupation" name="occupation" value="${escapeHtml(person.occupation || '')}"></div>
        <div class="editor-field"><label for="editEducationLevel">Уровень образования</label><select class="editor-control" id="editEducationLevel" name="educationLevel">
          <option value="unknown" ${(person.educationLevel || 'unknown') === 'unknown' ? 'selected' : ''}>Неизвестно</option>
          <option value="absent" ${person.educationLevel === 'absent' ? 'selected' : ''}>Отсутствует</option>
          <option value="primary" ${person.educationLevel === 'primary' ? 'selected' : ''}>Начальное</option>
          <option value="secondary" ${person.educationLevel === 'secondary' ? 'selected' : ''}>Среднее</option>
          <option value="complete_secondary" ${person.educationLevel === 'complete_secondary' ? 'selected' : ''}>Полное среднее</option>
          <option value="vocational" ${person.educationLevel === 'vocational' ? 'selected' : ''}>Среднее профессиональное</option>
          <option value="higher" ${person.educationLevel === 'higher' ? 'selected' : ''}>Высшее</option>
        </select></div>
        <div class="editor-field"><label for="editEducation">Учебное заведение / специальность</label><input class="editor-control" id="editEducation" name="education" value="${escapeHtml(person.education || '')}" placeholder="Например, институт, училище"></div>
        <div class="editor-field"><label for="editRank">Звание (воинское или учёное)</label><input class="editor-control" id="editRank" name="rank" value="${escapeHtml(person.rank || '')}" placeholder="Необязательное поле"></div>
        <div class="editor-field"><label for="editBurialPlace">Место захоронения</label><input class="editor-control" id="editBurialPlace" name="burialPlace" value="${escapeHtml(person.burialPlace || '')}" placeholder="Кладбище, город, участок"></div>
        <div class="editor-field full"><label for="editAwards">Награды</label><textarea class="editor-control" id="editAwards" name="awards" placeholder="Перечислите награды и даты, если известны">${escapeHtml(person.awards || '')}</textarea></div>
      </div>
      <div class="editor-subsection" id="customFactsEditor">
        <div class="editor-subsection-head"><div><h3>Дополнительные графы основных данных</h3><p>Добавьте собственные поля и значения — они появятся в блоке «Основные данные».</p></div><button class="button-outline" type="button" data-add-custom-fact>＋ Добавить графу</button></div>
        <div class="archive-edit-list" id="customFactsList">${renderCustomFactEditor(person.customFacts || [])}</div>
      </div>
      <div class="editor-subsection">
        <div class="editor-subsection-head"><div><h3>События жизни</h3><p>Хронология: переезды, учёба, брак, служба, работа и другие даты.</p></div><button class="button-outline" type="button" data-add-fact>＋ Событие</button></div>
        <div class="archive-edit-list" id="factEditorList">${renderFactEditor(person.facts || [])}</div>
      </div>
      <div class="editor-subsection">
        <div class="editor-subsection-head"><div><h3>Архивные записи</h3><p>Название и дата источника, шифр, скан (изображение или PDF), расшифровка и необязательная заметка.</p></div><button class="button-outline" type="button" data-add-archive>＋ Запись</button></div>
        <div class="archive-edit-list" id="archiveEditorList">${renderArchiveEditor(person.archives || [])}</div>
      </div>
      <div class="editor-actions"><button class="button-secondary" type="button" data-cancel-profile-edit>Отменить несохранённое</button><button class="button-primary" type="submit">Сохранить карточку <span>✓</span></button></div>
    </form>`;
  }
  function renderProfile() {
    const root = $('#profileRoot');
    if (!root || !state) return;
    const person = personById(profileId);
    if (!person) {
      root.innerHTML = '<div class="empty-materials">Не удалось найти запись об этом человеке. Вернитесь к семейному древу.</div>';
      return;
    }
    document.title = `${person.name} · Семейная летопись`;
    root.innerHTML = `<div class="profile-crumb"><a href="${escapeHtml(siteUrl('index.html'))}">Семейная летопись</a><span>›</span><span>Карточка человека</span></div>${renderHero(person)}${renderProfileView(person)}${isEditing ? renderProfileEditor(person) : ''}`;
    if (isEditing) {
      $('#addCustomFactShortcut')?.addEventListener('click', addCustomFactRow);
      $('#addTimelineFactShortcut')?.addEventListener('click', addLifeEventRow);
      $('#addArchiveShortcut')?.addEventListener('click', addArchiveRow);
      bindProfileEditor();
    }
  }
  function collectProfileEditor() {
    const form = $('#profileEditForm');
    const person = personById(profileId);
    if (!form || !person) return;
    const get = name => {
      const inlineControl = $(`[data-inline-profile-field="${name}"]`, $('#profileRoot'));
      const formControl = form.elements.namedItem(name);
      return safeText(inlineControl?.value ?? formControl?.value);
    };
    person.name = get('name');
    person.gender = get('gender') || 'unknown';
    person.birth = get('birth');
    person.death = get('death');
    person.birthPlace = get('birthPlace');
    person.deathPlace = get('deathPlace');
    person.residence = get('residence');
    person.occupation = get('occupation');
    person.education = get('education');
    person.educationLevel = get('educationLevel') || 'unknown';
    person.rank = get('rank');
    person.awards = get('awards');
    person.burialPlace = get('burialPlace');
    person.biography = get('biography');
    person.stories = get('stories');
    person.customFacts = $$('[data-custom-fact-row]', form).map(row => ({
      label: safeText($('[data-custom-fact-field="label"]', row)?.value),
      value: safeText($('[data-custom-fact-field="value"]', row)?.value)
    })).filter(item => item.label && item.value);
    person.facts = $$('[data-fact-row]', form).map(row => ({
      date: safeText($('[data-fact-field="date"]', row)?.value),
      title: safeText($('[data-fact-field="title"]', row)?.value),
      description: safeText($('[data-fact-field="description"]', row)?.value)
    })).filter(item => item.date || item.title || item.description);
    person.archives = $$('[data-archive-row]', form).map(row => {
      let scan = null;
      try { scan = JSON.parse($('[data-archive-scan-meta]', row)?.value || 'null'); } catch { scan = null; }
      const pendingScan = Boolean($('[data-archive-scan-upload]', row)?.files?.length);
      return {
        id: row.dataset.archiveId || makeId('archive'),
        title: safeText($('[data-archive-field="title"]', row)?.value),
        date: safeText($('[data-archive-field="date"]', row)?.value),
        archive: safeText($('[data-archive-field="archive"]', row)?.value),
        transcription: safeText($('[data-archive-field="transcription"]', row)?.value),
        summary: safeText($('[data-archive-field="summary"]', row)?.value),
        scan,
        pendingScan
      };
    }).filter(item => item.title || item.date || item.archive || item.summary || item.transcription || item.scan?.url || item.pendingScan)
      .map(({ pendingScan, ...item }) => item);
  }
  function addCustomFactRow() {
    collectProfileEditor();
    const person = personById(profileId);
    if (!person) return;
    person.customFacts ||= [];
    person.customFacts.push({ label: '', value: '' });
    markProfileDirty();
    renderProfile();
    requestAnimationFrame(() => $('#customFactsEditor')?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
  }
  function addLifeEventRow() {
    collectProfileEditor();
    const person = personById(profileId);
    if (!person) return;
    person.facts ||= [];
    person.facts.push({});
    markProfileDirty();
    renderProfile();
    requestAnimationFrame(() => {
      const row = $$('[data-fact-row]').at(-1);
      if (!row) return;
      row.scrollIntoView({ behavior: 'smooth', block: 'center' });
      $('[data-fact-field="date"]', row)?.focus({ preventScroll: true });
    });
  }
  function addArchiveRow() {
    collectProfileEditor();
    const person = personById(profileId);
    if (!person) return;
    person.archives ||= [];
    person.archives.push({ id: makeId('archive') });
    markProfileDirty();
    renderProfile();
    requestAnimationFrame(() => {
      const row = $$('[data-archive-row]').at(-1);
      if (!row) return;
      row.scrollIntoView({ behavior: 'smooth', block: 'center' });
      $('[data-archive-field="title"]', row)?.focus({ preventScroll: true });
    });
  }
  function bindProfileAttachmentActions() {
    const root = $('#profileRoot');
    if (!root || root.dataset.attachmentActionsBound) return;
    root.dataset.attachmentActionsBound = 'true';
    root.addEventListener('click', async event => {
      const removeButton = event.target.closest('[data-remove-upload]');
      if (!removeButton || !root.contains(removeButton) || !isEditing) return;
      event.preventDefault();
      const type = removeButton.dataset.removeUpload;
      const index = Number(removeButton.dataset.uploadIndex);
      if (!['photos', 'documents'].includes(type)) return;
      collectProfileEditor();
      const person = personById(profileId);
      const files = person?.[type];
      if (!Array.isArray(files) || !files[index]) return;
      const [removed] = files.splice(index, 1);
      markProfileDirty();
      try {
        await saveState();
        renderProfile();
        showToast('Вложение убрано из карточки.');
      } catch (error) {
        files.splice(index, 0, removed);
        markProfileDirty();
        renderProfile();
        showToast(error.message || 'Не удалось сохранить удаление.', true);
      }
    });
  }
  function bindProfileEditor() {
    const form = $('#profileEditForm');
    if (!form) return;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      collectProfileEditor();
      try {
        await saveState();
        renderProfile();
        showToast('Карточка сохранена, HTML-страница обновлена.');
      } catch (error) {
        showToast(error.message || 'Не удалось сохранить карточку.', true);
      }
    });
    form.addEventListener('click', async event => {
      const addCustomFact = event.target.closest('[data-add-custom-fact]');
      if (addCustomFact) {
        addCustomFactRow();
        return;
      }
      const removeCustomFact = event.target.closest('[data-remove-custom-fact]');
      if (removeCustomFact) {
        collectProfileEditor();
        const index = Number(removeCustomFact.dataset.removeCustomFact);
        personById(profileId).customFacts.splice(index, 1);
        markProfileDirty();
        renderProfile();
        $('#customFactsEditor')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
      }
      const addArchive = event.target.closest('[data-add-archive]');
      if (addArchive) {
        addArchiveRow();
        return;
      }
      const removeArchive = event.target.closest('[data-remove-archive]');
      if (removeArchive) {
        collectProfileEditor();
        const index = Number(removeArchive.dataset.removeArchive);
        personById(profileId).archives.splice(index, 1);
        markProfileDirty();
        renderProfile();
        return;
      }
      const removeArchiveScan = event.target.closest('[data-remove-archive-scan]');
      if (removeArchiveScan) {
        collectProfileEditor();
        const archiveId = removeArchiveScan.dataset.removeArchiveScan;
        const archive = personById(profileId).archives.find(item => item.id === archiveId);
        if (archive) {
          archive.scan = null;
          markProfileDirty();
          renderProfile();
        }
        return;
      }
      const addFact = event.target.closest('[data-add-fact]');
      if (addFact) {
        addLifeEventRow();
        return;
      }
      const removeFact = event.target.closest('[data-remove-fact]');
      if (removeFact) {
        collectProfileEditor();
        const index = Number(removeFact.dataset.removeFact);
        personById(profileId).facts.splice(index, 1);
        markProfileDirty();
        renderProfile();
        return;
      }
      if (event.target.closest('[data-cancel-profile-edit]')) {
        try {
          state = await getState();
          normalizeRelationshipModel();
          profileDirty = false;
          setSaveStatus('saved', 'Изменения отменены');
          renderProfile();
          showToast('Несохранённые изменения отменены.');
        } catch (error) { showToast(error.message, true); }
      }
    });
    bindProfileAttachmentActions();
    $('#profilePhotoUpload')?.addEventListener('change', event => handleFileUpload(event.target, 'photos'));
    $('#profileDocumentUpload')?.addEventListener('change', event => handleFileUpload(event.target, 'documents'));
    $$('[data-archive-scan-upload]', form).forEach(input => input.addEventListener('change', event => handleArchiveScanUpload(event.target)));
  }
  function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error(`Не удалось прочитать файл «${file.name}».`));
      reader.readAsDataURL(file);
    });
  }
  async function handleFileUpload(input, type) {
    const files = Array.from(input.files || []);
    if (!files.length) return;
    collectProfileEditor();
    const person = personById(profileId);
    try {
      for (const file of files) {
        if (file.size > 16 * 1024 * 1024) throw new Error(`Файл «${file.name}» больше 16 МБ.`);
        if (type === 'photos' && !file.type.startsWith('image/')) throw new Error(`«${file.name}» не распознано как изображение.`);
        const dataUrl = await fileToDataUrl(file);
        const base64 = dataUrl.slice(dataUrl.indexOf(',') + 1);
        const response = await fetch(siteUrl('api/upload'), {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: file.name, mimeType: file.type || 'application/octet-stream', size: file.size, data: base64 })
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.error || `Не удалось загрузить «${file.name}».`);
        person[type] ||= [];
        person[type].push(payload.file);
        markProfileDirty();
      }
      collectProfileEditor();
      await saveState();
      renderProfile();
      showToast(files.length === 1 ? 'Файл прикреплён к карточке.' : `Прикреплено файлов: ${files.length}.`);
    } catch (error) {
      renderProfile();
      showToast(error.message || 'Ошибка загрузки файла.', true);
    }
  }
  async function handleArchiveScanUpload(input) {
    const file = input.files?.[0];
    if (!file) return;
    collectProfileEditor();
    const archiveId = input.dataset.archiveScanUpload;
    let archive = personById(profileId)?.archives?.find(item => item.id === archiveId);
    if (!archive) {
      showToast('Сначала добавьте архивный источник.', true);
      return;
    }
    markProfileDirty();
    try {
      if (file.size > 16 * 1024 * 1024) throw new Error(`Файл «${file.name}» больше 16 МБ.`);
      if (!file.type.startsWith('image/') && file.type !== 'application/pdf') throw new Error('Для скана выберите изображение или PDF.');
      const dataUrl = await fileToDataUrl(file);
      const base64 = dataUrl.slice(dataUrl.indexOf(',') + 1);
      const response = await fetch(siteUrl('api/upload'), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: file.name, mimeType: file.type || 'application/octet-stream', size: file.size, data: base64 })
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || `Не удалось загрузить скан «${file.name}».`);
      const row = input.closest('[data-archive-row]');
      const scanMeta = $('[data-archive-scan-meta]', row);
      if (scanMeta) scanMeta.value = JSON.stringify(payload.file);
      collectProfileEditor();
      archive = personById(profileId)?.archives?.find(item => item.id === archiveId);
      if (!archive) throw new Error('Архивная запись не найдена. Добавьте источник заново.');
      archive.scan = payload.file;
      await saveState();
      renderProfile();
      showToast('Скан прикреплён к архивному источнику.');
    } catch (error) {
      renderProfile();
      showToast(error.message || 'Не удалось прикрепить скан.', true);
    }
  }
  function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} Б`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} КБ`;
    return `${(n / (1024 * 1024)).toFixed(1)} МБ`;
  }

  function bindSharedControls() {
    const profileRoot = $('#profileRoot');
    if (profileRoot && !profileRoot.dataset.dirtyTrackingBound) {
      profileRoot.dataset.dirtyTrackingBound = 'true';
      const markOnEdit = event => {
        if (isEditing && event.target.matches('input, textarea, select') && event.target.type !== 'file') markProfileDirty();
      };
      profileRoot.addEventListener('input', markOnEdit);
      profileRoot.addEventListener('change', markOnEdit);
    }
    $('#modeToggle')?.addEventListener('click', () => {
      if (!canEdit) { showToast('Для редактирования запустите локальный сервер.'); return; }
      if (isEditing && profileDirty) collectProfileEditor();
      isEditing = !isEditing;
      localStorage.setItem('family-tree-edit-mode', isEditing ? '1' : '0');
      if (!isEditing && profileDirty) setSaveStatus('unsaved', 'Есть несохранённые изменения');
      applyEditMode();
    });
    $('#dismissEditHint')?.addEventListener('click', () => { $('#editHint').hidden = true; });
    document.addEventListener('keydown', event => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        $('#searchInput')?.focus();
      }
      if (event.key === 'Escape') {
        $('#searchResults') && ($('#searchResults').hidden = true);
      }
    });
  }
  function canArrangeTree() {
    return Boolean(isTreePage && state && canEdit && isEditing);
  }
  function treeWorldPoint(event) {
    const world = $('#treeWorld');
    if (!world) return null;
    const rect = world.getBoundingClientRect();
    const zoom = Number.parseFloat(world.style.zoom || '1') || 1;
    return { x: (event.clientX - rect.left) / zoom, y: (event.clientY - rect.top) / zoom, zoom, rect };
  }
  function beginTreeCardDrag(event) {
    if (!canArrangeTree() || event.button !== 0) return;
    if (event.target.closest?.('a, button, input, select, textarea, [contenteditable="true"]')) return;
    const card = event.target.closest?.('.person-card[data-person-id], .person-card-reference[data-person-id]');
    const cell = card?.closest('.unified-person[data-unified-person-id]');
    if (!card || !cell) return;
    const point = treeWorldPoint(event);
    if (!point) return;
    const position = treeLayoutPosition(card.dataset.personId);
    const rect = cell.getBoundingClientRect();
    treeDragState = {
      kind: 'person', pointerId: event.pointerId, personId: card.dataset.personId, cell,
      hadPosition: Boolean(state?.treeLayout?.positions?.[card.dataset.personId]), startPoint: point, startPosition: position,
      startLeft: (rect.left - point.rect.left) / point.zoom,
      startTop: (rect.top - point.rect.top) / point.zoom,
      moved: false
    };
    cell.classList.add('is-dragging');
    event.preventDefault();
    card.setPointerCapture?.(event.pointerId);
    window.addEventListener('pointermove', moveTreeLayoutDrag, { passive: false });
    window.addEventListener('pointerup', finishTreeLayoutDrag);
    window.addEventListener('pointercancel', finishTreeLayoutDrag);
  }
  function beginTreeRouteDrag(event, handle) {
    if (!canArrangeTree() || event.button !== 0 || !handle) return;
    const point = treeWorldPoint(event);
    const familyId = handle.dataset.routeHandle;
    if (!point || !state?.families?.[familyId]) return;
    const savedRoute = treeLayoutRoute(familyId);
    const startX = finiteLayoutNumber(handle.dataset.routeX) ?? point.x;
    const startY = finiteLayoutNumber(handle.dataset.routeY) ?? point.y;
    treeDragState = {
      kind: 'route', pointerId: event.pointerId, familyId, hadRoute: Boolean(savedRoute),
      startPoint: point, startPosition: savedRoute || { x: startX, y: startY }, moved: false
    };
    event.preventDefault();
    event.stopPropagation();
    handle.setPointerCapture?.(event.pointerId);
    window.addEventListener('pointermove', moveTreeLayoutDrag, { passive: false });
    window.addEventListener('pointerup', finishTreeLayoutDrag);
    window.addEventListener('pointercancel', finishTreeLayoutDrag);
  }
  function moveTreeLayoutDrag(event) {
    const drag = treeDragState;
    if (!drag || (drag.pointerId !== undefined && event.pointerId !== undefined && drag.pointerId !== event.pointerId)) return;
    const point = treeWorldPoint(event);
    if (!point) return;
    const dx = point.x - drag.startPoint.x;
    const dy = point.y - drag.startPoint.y;
    if (Math.hypot(dx, dy) > 2) drag.moved = true;
    if (drag.kind === 'person') {
      // Keep the card inside the padded world on the top/left; the canvas expands to
      // the right and bottom from live card geometry as needed.
      const minDx = 12 - drag.startLeft;
      const minDy = 12 - drag.startTop;
      const next = {
        x: drag.startPosition.x + Math.max(minDx, dx),
        y: drag.startPosition.y + Math.max(minDy, dy)
      };
      setTreeLayoutPosition(drag.personId, next);
      drag.cell.style.setProperty('--layout-x', `${treeLayoutPosition(drag.personId).x}px`);
      drag.cell.style.setProperty('--layout-y', `${treeLayoutPosition(drag.personId).y}px`);
    } else if (drag.kind === 'route') {
      setTreeLayoutRoute(drag.familyId, { x: Math.max(12, point.x), y: Math.max(12, point.y) });
    }
    event.preventDefault();
    scheduleTreeConnectors();
  }
  function finishTreeLayoutDrag(event) {
    const drag = treeDragState;
    if (!drag || (event?.pointerId !== undefined && drag.pointerId !== undefined && event.pointerId !== drag.pointerId)) return;
    if (drag.cell) drag.cell.classList.remove('is-dragging');
    treeDragState = null;
    window.removeEventListener('pointermove', moveTreeLayoutDrag);
    window.removeEventListener('pointerup', finishTreeLayoutDrag);
    window.removeEventListener('pointercancel', finishTreeLayoutDrag);
    if (!drag.moved) {
      if (drag.kind === 'person') {
        if (drag.hadPosition) setTreeLayoutPosition(drag.personId, drag.startPosition);
        else if (state?.treeLayout?.positions) delete state.treeLayout.positions[drag.personId];
      } else if (drag.kind === 'route') {
        if (drag.hadRoute) setTreeLayoutRoute(drag.familyId, drag.startPosition);
        else clearTreeLayoutRoute(drag.familyId);
      }
      scheduleTreeConnectors();
      return;
    }
    suppressTreeClickUntil = Date.now() + 280;
    queueTreeLayoutSave();
  }
  function bindTreeLayoutInteractions() {
    $('#treeRoot')?.addEventListener('pointerdown', beginTreeCardDrag);
    const svg = $('#treeConnectors');
    svg?.addEventListener('pointerdown', event => {
      const handle = event.target.closest?.('[data-route-handle]');
      if (handle) beginTreeRouteDrag(event, handle);
    });
    svg?.addEventListener('dblclick', event => {
      if (!canArrangeTree()) return;
      const handle = event.target.closest?.('[data-route-handle]');
      if (!handle) return;
      clearTreeLayoutRoute(handle.dataset.routeHandle);
      suppressTreeClickUntil = Date.now() + 280;
      scheduleTreeConnectors();
      queueTreeLayoutSave();
      showToast('Точка изгиба линии сброшена');
    });
  }
  function bindTreeControls() {
    const search = $('#searchInput');
    search?.addEventListener('input', () => renderSearchResults(search.value));
    search?.addEventListener('focus', () => { if (search.value) renderSearchResults(search.value); });
    $('#searchResults')?.addEventListener('click', event => {
      const button = event.target.closest('[data-search-person]');
      if (!button) return;
      const personId = button.dataset.searchPerson;
      selectPerson(personId, true);
      $('#searchResults').hidden = true;
      $('#searchInput').value = personById(personId)?.name || '';
      searchQuery = '';
      applySearchHighlight();
    });
    document.addEventListener('click', event => {
      if (!event.target.closest('.search-wrap')) $('#searchResults') && ($('#searchResults').hidden = true);
    });
    bindTreeLayoutInteractions();
    $('#treeRoot')?.addEventListener('click', event => {
      if (Date.now() < suppressTreeClickUntil) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      if (event.target.closest('[data-person-link]')) return;
      const selectButton = event.target.closest('[data-select-person]');
      const card = event.target.closest('.person-card[data-person-id]');
      const id = selectButton?.dataset.selectPerson || card?.dataset.personId;
      if (id) selectPerson(id);
    });
    $('#treeRoot')?.addEventListener('keydown', event => {
      if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('.person-card, .person-card-reference')) {
        event.preventDefault();
        selectPerson(event.target.dataset.personId);
      }
    });
    $('#addRelativeButton')?.addEventListener('click', () => openAddDialog());
    $('#addPersonForm')?.addEventListener('submit', handleAddPerson);
    $('#closeAddDialog')?.addEventListener('click', () => $('#addDialog').close?.());
    $('#cancelAdd')?.addEventListener('click', () => $('#addDialog').close?.());
    $('#addDialog')?.addEventListener('click', event => {
      if (event.target === $('#addDialog')) $('#addDialog').close?.();
    });
    $('#relationshipsForm')?.addEventListener('submit', handleRelationshipsSave);
    const relationshipPicker = $('#relationshipPickerGroups');
    relationshipPicker?.addEventListener('input', event => {
      const input = event.target.closest('[data-relationship-search]');
      if (input) renderRelationshipSuggestions(input.dataset.relationshipSearch, input.value);
    });
    relationshipPicker?.addEventListener('click', event => {
      const remove = event.target.closest('[data-remove-relationship]');
      if (remove) {
        event.preventDefault();
        const key = remove.dataset.removeRelationship;
        const personId = remove.dataset.removePerson;
        relationshipDraft[key] = (relationshipDraft[key] || []).filter(id => id !== personId);
        renderPickedRelationships(key);
        const input = $(`[data-relationship-search="${key}"]`, relationshipPicker);
        if (input?.value) renderRelationshipSuggestions(key, input.value);
        return;
      }
      const choice = event.target.closest('[data-choose-relationship]');
      if (!choice) return;
      event.preventDefault();
      const key = choice.dataset.chooseRelationship;
      const personId = choice.dataset.personId;
      const input = $(`[data-relationship-search="${key}"]`, relationshipPicker);
      const multiple = input?.closest('.relationship-picker-group')?.dataset.multiple === 'true';
      relationshipDraft[key] = multiple
        ? [...new Set([...(relationshipDraft[key] || []), personId])]
        : [personId];
      renderPickedRelationships(key);
      if (input) { input.value = ''; input.focus(); }
      renderRelationshipSuggestions(key, '');
    });
    relationshipPicker?.addEventListener('keydown', event => {
      const input = event.target.closest('[data-relationship-search]');
      if (!input) return;
      if (event.key === 'Escape') {
        renderRelationshipSuggestions(input.dataset.relationshipSearch, '');
      } else if (event.key === 'Enter') {
        event.preventDefault();
        const suggestions = $(`[data-relationship-suggestions="${input.dataset.relationshipSearch}"]`, relationshipPicker);
        const firstChoice = suggestions && $('[data-choose-relationship]', suggestions);
        if (firstChoice) firstChoice.click();
      }
    });
    $('#closeRelationshipsDialog')?.addEventListener('click', () => $('#relationshipsDialog').close?.());
    $('#cancelRelationships')?.addEventListener('click', () => $('#relationshipsDialog').close?.());
    $('#relationshipsDialog')?.addEventListener('click', event => {
      if (event.target === $('#relationshipsDialog')) $('#relationshipsDialog').close?.();
    });
    $('#zoomIn')?.addEventListener('click', () => setZoom(Math.min(1.4, +(currentZoom + .1).toFixed(2))));
    $('#zoomOut')?.addEventListener('click', () => setZoom(Math.max(.65, +(currentZoom - .1).toFixed(2))));
    window.addEventListener('resize', scheduleTreeConnectors);
  }
  function setZoom(value) {
    currentZoom = value;
    const world = $('#treeWorld');
    if (world) world.style.zoom = String(value);
    const label = $('#zoomLabel');
    if (label) label.textContent = `${Math.round(value * 100)}%`;
    scheduleTreeConnectors();
  }

  async function init() {
    bindSharedControls();
    try {
      state = await getState();
      normalizeRelationshipModel();
      if (!canEdit) {
        isEditing = false;
        localStorage.setItem('family-tree-edit-mode', '0');
        setSaveStatus('saved', 'Опубликованная версия');
      } else {
        setSaveStatus('saved', 'Локальный архив');
      }
      if (isTreePage) {
        bindTreeControls();
        selectedPersonId = state.featuredPersonId && personById(state.featuredPersonId)
          ? state.featuredPersonId : (Object.keys(state.people || {})[0] || '');
        renderTree();
        applyEditMode();
      } else if ($('#profileRoot')) {
        applyEditMode();
        renderProfile();
      }
    } catch (error) {
      const target = $('#treeRoot') || $('#profileRoot');
      if (target) target.innerHTML = `<div class="empty-materials">${escapeHtml(error.message || 'Ошибка загрузки данных.')} Убедитесь, что сайт запущен через <code>python server.py</code>.</div>`;
      setSaveStatus('saved', 'Нет соединения');
    }
  }

  init();
})();
