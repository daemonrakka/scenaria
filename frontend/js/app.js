import { api, ApiError } from './api.js';

// ---------- Application State ----------
const state = {
  config: null,
  categories: [],
  blocks: [],
  tags: [],
  projects: [],
  scenes: [],
  activeProjectId: null,
  activeSceneId: null,

  // Editor state
  sceneTitle: '',
  selectedBlockIds: [],
  rawPrompt: '',
  finalPrompt: '',
  sceneStatus: 'Brouillon',
  sceneUpdatedAt: null,
  dirty: false,

  // Builder UI state
  searchQuery: '',
  activeTag: null,
  lockedCategoryIds: new Set(),
  lockedBlockIds: new Set(),
  openQuickAddCategoryId: null,
  language: 'en',
  rawPreviewOpen: false,
  mobileTab: 'builder',
  isEnhancing: false,
  isPublishing: false,
};

// ---------- DOM References ----------
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const els = {
  loginView: $('#login-view'),
  loginForm: $('#login-form'),
  loginPassword: $('#login-password'),
  togglePasswordBtn: $('#toggle-password-btn'),
  loginError: $('#login-error'),
  loginSubmit: $('#login-submit'),

  appShell: $('#app-shell'),
  workspace: $('.workspace'),
  projectSelect: $('#project-select'),
  openProjectsModalBtn: $('#open-projects-modal-btn'),
  ollamaPill: $('#ollama-pill'),
  ollamaPillText: $('#ollama-pill-text'),
  logoutBtn: $('#logout-btn'),

  blockSearch: $('#block-search'),
  clearSearchBtn: $('#clear-search-btn'),
  randomBtn: $('#random-btn'),
  clearUnlockedBtn: $('#clear-unlocked-btn'),
  newCategoryBtn: $('#new-category-btn'),
  tagChips: $('#tag-chips'),
  categoriesContainer: $('#categories-container'),

  activeProjectName: $('#active-project-name'),
  scenesCountBadge: $('#scenes-count-badge'),
  newSceneBtn: $('#new-scene-btn'),
  desktopScenesList: $('#desktop-scenes-list'),

  mobileProjectsList: $('#mobile-projects-list'),
  mobileScenesList: $('#mobile-scenes-list'),
  mobileNewProjectBtn: $('#mobile-new-project-btn'),
  mobileNewSceneBtn: $('#mobile-new-scene-btn'),
  mobileSelectedBadge: $('#mobile-selected-badge'),

  sceneTitleInput: $('#scene-title-input'),
  sceneStatusBadge: $('#scene-status-badge'),
  unsavedIndicator: $('#unsaved-indicator'),
  sceneUpdatedAt: $('#scene-updated-at'),
  saveSceneBtn: $('#save-scene-btn'),
  duplicateSceneBtn: $('#duplicate-scene-btn'),
  deleteSceneBtn: $('#delete-scene-btn'),

  selectedCount: $('#selected-count'),
  selectedBlocksBar: $('#selected-blocks-bar'),
  toggleRawBtn: $('#toggle-raw-btn'),
  rawPromptBox: $('#raw-prompt-box'),
  rawPromptPreview: $('#raw-prompt-preview'),

  aiEnhanceBtn: $('#ai-enhance-btn'),
  resyncBtn: $('#resync-btn'),
  copyPromptBtn: $('#copy-prompt-btn'),
  finalPromptTextarea: $('#final-prompt-textarea'),
  promptStats: $('#prompt-stats'),
  publishErrorBox: $('#publish-error-box'),
  n8nStatusHint: $('#n8n-status-hint'),
  publishN8nBtn: $('#publish-n8n-btn'),

  projectsModal: $('#projects-modal'),
  createProjectForm: $('#create-project-form'),
  newProjectName: $('#new-project-name'),
  newProjectDesc: $('#new-project-desc'),
  modalProjectsList: $('#modal-projects-list'),

  blockModal: $('#block-modal'),
  editBlockForm: $('#edit-block-form'),
  editBlockId: $('#edit-block-id'),
  editBlockCategory: $('#edit-block-category'),
  editBlockLabel: $('#edit-block-label'),
  editBlockValue: $('#edit-block-value'),
  editBlockTags: $('#edit-block-tags'),
  deleteBlockBtn: $('#delete-block-btn'),

  categoryModal: $('#category-modal'),
  createCategoryForm: $('#create-category-form'),
  newCategoryName: $('#new-category-name'),

  toastContainer: $('#toast-container'),
};

// ---------- Utilities ----------

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function showToast(message, type = 'info', duration = 3600) {
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.textContent = message;
  els.toastContainer.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.2s';
    setTimeout(() => el.remove(), 220);
  }, duration);
}

function cleanFragment(text) {
  return String(text || '')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^[\s,;.]+|[\s,;.]+$/g, '');
}

function assembleRawPromptFromIds(blockIds) {
  const catOrder = new Map(state.categories.map((c, idx) => [c.id, { order: c.order_index, idx }]));
  const blockMap = new Map(state.blocks.map((b) => [b.id, b]));
  const rankMap = new Map(blockIds.map((id, idx) => [id, idx]));

  const chosen = blockIds
    .map((id) => blockMap.get(id))
    .filter(Boolean)
    .sort((a, b) => {
      const ca = catOrder.get(a.category_id) || { order: 9999, idx: 9999 };
      const cb = catOrder.get(b.category_id) || { order: 9999, idx: 9999 };
      if (ca.order !== cb.order) return ca.order - cb.order;
      if (ca.idx !== cb.idx) return ca.idx - cb.idx;
      return (rankMap.get(a.id) ?? 9999) - (rankMap.get(b.id) ?? 9999);
    });

  const parts = [];
  const seen = new Set();
  for (const blk of chosen) {
    const frag = cleanFragment(blk.value);
    if (!frag) continue;
    const key = frag.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    parts.push(frag);
  }
  return parts
    .join(', ')
    .replace(/\s*,\s*(?:,\s*)+/g, ', ')
    .replace(/\s{2,}/g, ' ')
    .replace(/^[\s,]+|[\s,]+$/g, '');
}

function statusCssClass(status) {
  if (status === 'Publié') return 'status-publie';
  if (status === 'Généré') return 'status-genere';
  return 'status-brouillon';
}

function formatDateShort(iso) {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    return d.toLocaleString('fr-FR', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return '';
  }
}

function handleApiError(err, fallback = 'Une erreur est survenue.') {
  if (err instanceof ApiError && err.status === 401) {
    showLoginScreen();
    showToast('Session expirée. Veuillez vous reconnecter.', 'error');
    return;
  }
  showToast(err?.message || fallback, 'error', 5000);
}

// ---------- Auth & Boot ----------

function showLoginScreen() {
  els.appShell.classList.add('hidden');
  els.loginView.classList.remove('hidden');
  els.loginPassword.value = '';
  els.loginPassword.focus();
}

function showAppShell() {
  els.loginView.classList.add('hidden');
  els.appShell.classList.remove('hidden');
}

async function boot() {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  try {
    const me = await api.me();
    state.config = me;
    if (!me.authenticated) {
      showLoginScreen();
      return;
    }
    showAppShell();
    await loadInitialData();
  } catch (err) {
    showLoginScreen();
    els.loginError.textContent = err.message || 'Impossible de contacter le serveur ScenarIA.';
    els.loginError.classList.remove('hidden');
  }
}

async function loadInitialData() {
  const [categories, blocks, tags, projects] = await Promise.all([
    api.listCategories(),
    api.listBlocks(),
    api.listTags(),
    api.listProjects(),
  ]);

  state.categories = categories;
  state.blocks = blocks;
  state.tags = tags;
  state.projects = projects;

  if (state.config && !state.config.n8n_configured) {
    els.n8nStatusHint.textContent = '⚠️ N8N_WEBHOOK_URL non configuré dans .env (configurez-le côté serveur pour publier).';
  } else {
    els.n8nStatusHint.textContent = 'Envoie le JSON complet vers votre webhook n8n sécurisé.';
  }

  // Ensure at least one project exists
  if (state.projects.length === 0) {
    const created = await api.createProject({ name: 'Mon premier projet', description: '' });
    state.projects = [created];
  }

  const savedProjId = Number(localStorage.getItem('scenaria_active_project_id'));
  const exists = state.projects.some((p) => p.id === savedProjId);
  state.activeProjectId = exists ? savedProjId : state.projects[0].id;

  renderProjectsUI();
  renderTagsBar();
  renderCategories();
  await selectProject(state.activeProjectId, false);
  refreshOllamaStatus();
}

async function refreshOllamaStatus() {
  try {
    const status = await api.aiStatus();
    const modelShort = state.config?.ollama_model_label || '2B';
    els.ollamaPill.className = 'status-pill';
    if (status.online && status.model_available) {
      els.ollamaPill.classList.add('status-pill-ok');
      els.ollamaPillText.textContent = `Ollama prêt`;
      els.ollamaPill.title = `Ollama en ligne · Modèle prêt (${modelShort})`;
    } else if (status.online) {
      els.ollamaPill.classList.add('status-pill-warn');
      els.ollamaPillText.textContent = `Modèle absent`;
      els.ollamaPill.title = `Ollama en ligne mais modèle ${modelShort} non trouvé dans /api/tags`;
    } else {
      els.ollamaPill.classList.add('status-pill-err');
      els.ollamaPillText.textContent = `Ollama hors ligne`;
      els.ollamaPill.title = status.detail || 'Ollama injoignable';
    }
  } catch {
    els.ollamaPill.className = 'status-pill status-pill-err';
    els.ollamaPillText.textContent = 'Ollama ?';
  }
}

// ---------- Projects & Scenes Logic ----------

async function selectProject(projectId, confirmUnsaved = true) {
  if (confirmUnsaved && state.dirty) {
    const ok = window.confirm('Vous avez des modifications non enregistrées sur la scène active. Continuer sans enregistrer ?');
    if (!ok) {
      els.projectSelect.value = String(state.activeProjectId);
      return;
    }
  }

  state.activeProjectId = Number(projectId);
  localStorage.setItem('scenaria_active_project_id', String(state.activeProjectId));

  try {
    state.scenes = await api.listScenes(state.activeProjectId);
  } catch (err) {
    handleApiError(err, 'Impossible de charger les scènes du projet.');
    return;
  }

  renderProjectsUI();
  renderScenesLists();

  if (state.scenes.length > 0) {
    loadSceneIntoEditor(state.scenes[0], false);
  } else {
    startNewBlankScene(false);
  }
}

function loadSceneIntoEditor(scene, confirmUnsaved = true) {
  if (confirmUnsaved && state.dirty && state.activeSceneId !== scene.id) {
    const ok = window.confirm('Modifications non enregistrées sur la scène en cours. Ouvrir cette scène quand même ?');
    if (!ok) return;
  }

  // Keep only block IDs that still exist in global pool
  const validIds = new Set(state.blocks.map((b) => b.id));
  const restoredIds = (scene.selected_block_ids || []).filter((id) => validIds.has(id));

  state.activeSceneId = scene.id;
  state.sceneTitle = scene.title || '';
  state.selectedBlockIds = restoredIds;
  state.rawPrompt = scene.raw_prompt || assembleRawPromptFromIds(restoredIds);
  state.finalPrompt = scene.final_prompt ?? '';
  state.sceneStatus = scene.status || 'Brouillon';
  state.sceneUpdatedAt = scene.updated_at;
  state.dirty = false;

  els.publishErrorBox.classList.add('hidden');
  renderAllEditorState();
  renderCategories();
  renderScenesLists();
}

function startNewBlankScene(confirmUnsaved = true) {
  if (confirmUnsaved && state.dirty) {
    const ok = window.confirm('Modifications non enregistrées. Créer une nouvelle scène vierge ?');
    if (!ok) return;
  }

  const nextNum = String(state.scenes.length + 1).padStart(2, '0');
  state.activeSceneId = null;
  state.sceneTitle = `Scène ${nextNum}`;
  // Preserve individually locked bricks if user wants to keep anchors across scenes
  const preservedLocked = Array.from(state.lockedBlockIds).filter((id) =>
    state.blocks.some((b) => b.id === id)
  );
  state.selectedBlockIds = preservedLocked;
  state.rawPrompt = assembleRawPromptFromIds(preservedLocked);
  state.finalPrompt = state.rawPrompt;
  state.sceneStatus = 'Brouillon';
  state.sceneUpdatedAt = null;
  state.dirty = false;

  els.publishErrorBox.classList.add('hidden');
  renderAllEditorState();
  renderCategories();
  renderScenesLists();
}

async function saveActiveScene(silent = false) {
  const title = els.sceneTitleInput.value.trim() || `Scène ${state.scenes.length + 1}`;
  state.sceneTitle = title;
  const raw = assembleRawPromptFromIds(state.selectedBlockIds);
  state.rawPrompt = raw;
  const finalText = els.finalPromptTextarea.value;
  state.finalPrompt = finalText;

  const payload = {
    title,
    selected_block_ids: state.selectedBlockIds,
    raw_prompt: raw,
    final_prompt: finalText,
    status: state.sceneStatus,
  };

  try {
    let saved;
    if (state.activeSceneId) {
      saved = await api.updateScene(state.activeSceneId, payload);
      const idx = state.scenes.findIndex((s) => s.id === saved.id);
      if (idx >= 0) state.scenes[idx] = saved;
      else state.scenes.unshift(saved);
    } else {
      saved = await api.createScene(state.activeProjectId, payload);
      state.scenes.unshift(saved);
      state.activeSceneId = saved.id;
    }

    state.sceneUpdatedAt = saved.updated_at;
    state.sceneStatus = saved.status;
    state.dirty = false;

    // Refresh project scene count
    const proj = state.projects.find((p) => p.id === state.activeProjectId);
    if (proj) proj.scene_count = state.scenes.length;

    renderAllEditorState();
    renderScenesLists();
    renderProjectsUI();
    if (!silent) showToast('Scène enregistrée.', 'success', 2200);
    return saved;
  } catch (err) {
    handleApiError(err, 'Erreur lors de la sauvegarde.');
    return null;
  }
}

async function duplicateSceneById(sceneId) {
  try {
    const copy = await api.duplicateScene(sceneId);
    state.scenes.unshift(copy);
    const proj = state.projects.find((p) => p.id === state.activeProjectId);
    if (proj) proj.scene_count = state.scenes.length;
    loadSceneIntoEditor(copy, false);
    renderProjectsUI();
    showToast(`Scène dupliquée : ${copy.title}`, 'success');
  } catch (err) {
    handleApiError(err, 'Erreur lors de la duplication.');
  }
}

async function deleteSceneById(sceneId) {
  const target = state.scenes.find((s) => s.id === sceneId);
  if (!target) return;
  if (!window.confirm(`Supprimer définitivement la scène « ${target.title} » ?`)) return;

  try {
    await api.deleteScene(sceneId);
    state.scenes = state.scenes.filter((s) => s.id !== sceneId);
    const proj = state.projects.find((p) => p.id === state.activeProjectId);
    if (proj) proj.scene_count = state.scenes.length;

    if (state.activeSceneId === sceneId) {
      if (state.scenes.length > 0) loadSceneIntoEditor(state.scenes[0], false);
      else startNewBlankScene(false);
    } else {
      renderScenesLists();
    }
    renderProjectsUI();
    showToast('Scène supprimée.', 'info');
  } catch (err) {
    handleApiError(err, 'Erreur lors de la suppression.');
  }
}

// ---------- Builder Selection, Locks & Randomizer ----------

function syncPromptsAfterSelectionChange(prevRaw) {
  const newRaw = assembleRawPromptFromIds(state.selectedBlockIds);
  const currentFinal = els.finalPromptTextarea.value;
  // Auto-keep final_prompt in sync only if it wasn't customized/AI-generated yet
  if (!currentFinal.trim() || currentFinal.trim() === (prevRaw || '').trim()) {
    state.finalPrompt = newRaw;
  }
  state.rawPrompt = newRaw;
  state.dirty = true;
  renderAllEditorState();
  renderCategories();
}

function toggleBlockSelection(blockId) {
  const prevRaw = state.rawPrompt;
  const idx = state.selectedBlockIds.indexOf(blockId);
  if (idx >= 0) {
    state.selectedBlockIds.splice(idx, 1);
    state.lockedBlockIds.delete(blockId);
  } else {
    state.selectedBlockIds.push(blockId);
  }
  syncPromptsAfterSelectionChange(prevRaw);
}

function toggleBlockLock(blockId) {
  const prevRaw = state.rawPrompt;
  if (state.lockedBlockIds.has(blockId)) {
    state.lockedBlockIds.delete(blockId);
  } else {
    state.lockedBlockIds.add(blockId);
    if (!state.selectedBlockIds.includes(blockId)) {
      state.selectedBlockIds.push(blockId);
      syncPromptsAfterSelectionChange(prevRaw);
      return;
    }
  }
  renderAllEditorState();
  renderCategories();
}

function toggleCategoryLock(categoryId) {
  if (state.lockedCategoryIds.has(categoryId)) {
    state.lockedCategoryIds.delete(categoryId);
  } else {
    state.lockedCategoryIds.add(categoryId);
  }
  renderCategories();
}

function randomizeUnlocked() {
  const prevRaw = state.rawPrompt;
  const blockById = new Map(state.blocks.map((b) => [b.id, b]));
  const nextSelected = [];

  for (const cat of state.categories) {
    const isCatLocked = state.lockedCategoryIds.has(cat.id);
    const currentlySelectedInCat = state.selectedBlockIds.filter(
      (id) => blockById.get(id)?.category_id === cat.id
    );

    if (isCatLocked) {
      nextSelected.push(...currentlySelectedInCat);
      continue;
    }

    const lockedInCat = currentlySelectedInCat.filter((id) => state.lockedBlockIds.has(id));
    if (lockedInCat.length > 0) {
      nextSelected.push(...lockedInCat);
      continue;
    }

    // Pool for randomization: prefer matching active tag if a tag filter is active, else all blocks in category
    let pool = state.blocks.filter((b) => b.category_id === cat.id);
    if (state.activeTag) {
      const tagged = pool.filter((b) =>
        (b.tags || []).some((t) => t.toLowerCase() === state.activeTag.toLowerCase())
      );
      if (tagged.length > 0) pool = tagged;
    }
    if (pool.length === 0) continue;

    // Avoid picking the exact same single block if alternatives exist
    let candidates = pool;
    if (pool.length > 1 && currentlySelectedInCat.length === 1) {
      candidates = pool.filter((b) => b.id !== currentlySelectedInCat[0]);
    }
    const pick = candidates[Math.floor(Math.random() * candidates.length)];
    if (pick) nextSelected.push(pick.id);
  }

  state.selectedBlockIds = nextSelected;
  const newRaw = assembleRawPromptFromIds(state.selectedBlockIds);
  state.rawPrompt = newRaw;
  // On explicit Random click, also refresh final_prompt if user hasn't locked everything or if status is Brouillon
  if (!els.finalPromptTextarea.value.trim() || els.finalPromptTextarea.value.trim() === (prevRaw || '').trim()) {
    state.finalPrompt = newRaw;
  }
  state.dirty = true;
  renderAllEditorState();
  renderCategories();
  showToast('Combinaison aléatoire générée (éléments verrouillés préservés).', 'info', 2200);
}

function clearUnlockedSelections() {
  const prevRaw = state.rawPrompt;
  const blockById = new Map(state.blocks.map((b) => [b.id, b]));
  state.selectedBlockIds = state.selectedBlockIds.filter((id) => {
    const blk = blockById.get(id);
    if (!blk) return false;
    return state.lockedBlockIds.has(id) || state.lockedCategoryIds.has(blk.category_id);
  });
  syncPromptsAfterSelectionChange(prevRaw);
  showToast('Briques non verrouillées décochées.', 'info', 1800);
}

// ---------- AI Coherence (Ollama 2B) ----------

async function runOllamaEnhance() {
  if (state.isEnhancing) return;
  const raw = assembleRawPromptFromIds(state.selectedBlockIds);
  const fallbackText = els.finalPromptTextarea.value.trim();
  if (!raw && !fallbackText) {
    showToast('Sélectionnez au moins une brique avant de lancer l\'IA 2B.', 'error');
    return;
  }

  state.isEnhancing = true;
  const startedAt = Date.now();
  els.aiEnhanceBtn.disabled = true;
  const updateTimer = () => {
    const secs = Math.floor((Date.now() - startedAt) / 1000);
    els.aiEnhanceBtn.innerHTML = `<span class="spinner"></span><span>IA 2B en cours… ${secs}s</span>`;
  };
  updateTimer();
  const intervalId = setInterval(updateTimer, 500);

  try {
    const res = await api.enhancePrompt({
      raw_prompt: raw || fallbackText,
      selected_block_ids: state.selectedBlockIds,
      language: state.language,
      scene_id: state.activeSceneId,
    });

    state.finalPrompt = res.final_prompt;
    if (res.scene) {
      state.sceneStatus = res.scene.status;
      state.sceneUpdatedAt = res.scene.updated_at;
      const idx = state.scenes.findIndex((s) => s.id === res.scene.id);
      if (idx >= 0) state.scenes[idx] = res.scene;
      // Keep dirty true only if selected blocks or title differed from saved scene
      if (!state.dirty) state.dirty = false;
    } else {
      if (state.sceneStatus === 'Brouillon') state.sceneStatus = 'Généré';
      state.dirty = true;
    }

    renderAllEditorState();
    renderScenesLists();
    showToast(`Prompt lissé en ${state.language.toUpperCase()} par Ollama 2B !`, 'success');
  } catch (err) {
    handleApiError(err, 'Échec du lissage Ollama 2B.');
  } finally {
    clearInterval(intervalId);
    state.isEnhancing = false;
    els.aiEnhanceBtn.disabled = false;
    els.aiEnhanceBtn.innerHTML = `<span class="btn-label">✨ Rendre cohérent via IA 2B</span>`;
  }
}

// ---------- n8n Webhook Publishing ----------

async function publishToN8n() {
  if (state.isPublishing) return;
  const finalText = els.finalPromptTextarea.value.trim();
  if (!finalText) {
    showToast('Le prompt final est vide. Générez ou saisissez un prompt avant d\'envoyer.', 'error');
    return;
  }

  els.publishErrorBox.classList.add('hidden');
  state.isPublishing = true;
  els.publishN8nBtn.disabled = true;
  els.publishN8nBtn.innerHTML = `<span class="spinner"></span><span>Envoi vers n8n…</span>`;

  try {
    // Ensure scene exists in DB first so we always have a real scene_id & never lose data
    let sceneId = state.activeSceneId;
    if (!sceneId) {
      const created = await saveActiveScene(true);
      if (!created) return;
      sceneId = created.id;
    }

    const res = await api.publishScene(sceneId, {
      title: els.sceneTitleInput.value.trim() || state.sceneTitle || 'Scène sans titre',
      selected_block_ids: state.selectedBlockIds,
      raw_prompt: assembleRawPromptFromIds(state.selectedBlockIds),
      final_prompt: finalText,
    });

    if (res.scene) {
      state.sceneStatus = res.scene.status;
      state.sceneUpdatedAt = res.scene.updated_at;
      state.dirty = false;
      const idx = state.scenes.findIndex((s) => s.id === res.scene.id);
      if (idx >= 0) state.scenes[idx] = res.scene;
    }

    renderAllEditorState();
    renderScenesLists();
    showToast(`Publié vers n8n avec succès (HTTP ${res.status_code}) ! Statut → Publié`, 'success', 4500);
  } catch (err) {
    const detail = err?.message || 'Erreur inconnue lors de l\'envoi vers n8n.';
    els.publishErrorBox.textContent = `Échec de publication n8n : ${detail}`;
    els.publishErrorBox.classList.remove('hidden');
    showToast(`Échec n8n : ${detail}`, 'error', 6000);
  } finally {
    state.isPublishing = false;
    els.publishN8nBtn.disabled = false;
    els.publishN8nBtn.innerHTML = `🚀 Envoyer vers n8n`;
  }
}

// ---------- Rendering ----------

function renderProjectsUI() {
  const activeProj = state.projects.find((p) => p.id === state.activeProjectId);
  els.activeProjectName.textContent = activeProj ? activeProj.name : 'Projet';

  els.projectSelect.innerHTML = state.projects
    .map(
      (p) =>
        `<option value="${p.id}" ${p.id === state.activeProjectId ? 'selected' : ''}>${escapeHtml(p.name)} (${p.scene_count})</option>`
    )
    .join('');

  const listMarkup = state.projects
    .map(
      (p) => `
      <div class="list-item-card ${p.id === state.activeProjectId ? 'active' : ''}" data-project-id="${p.id}">
        <div class="list-item-main" data-action="select-project" data-id="${p.id}">
          <div class="list-item-title">${escapeHtml(p.name)}</div>
          <div class="muted small">${p.scene_count} scène${p.scene_count > 1 ? 's' : ''}${p.description ? ' · ' + escapeHtml(p.description) : ''}</div>
        </div>
        <div class="list-item-actions">
          <button class="icon-btn-sm" data-action="rename-project" data-id="${p.id}" title="Renommer">✎</button>
          <button class="icon-btn-sm" data-action="delete-project" data-id="${p.id}" title="Supprimer">🗑</button>
        </div>
      </div>`
    )
    .join('');

  els.modalProjectsList.innerHTML = listMarkup;
  els.mobileProjectsList.innerHTML = listMarkup;
}

function renderScenesLists() {
  els.scenesCountBadge.textContent = String(state.scenes.length);

  if (state.scenes.length === 0) {
    const emptyHtml = `<div class="muted small" style="padding:8px 4px;">Aucune scène enregistrée dans ce projet. Sélectionnez des briques puis cliquez sur « Enregistrer ».</div>`;
    els.desktopScenesList.innerHTML = emptyHtml;
    els.mobileScenesList.innerHTML = emptyHtml;
    return;
  }

  els.desktopScenesList.innerHTML = state.scenes
    .map(
      (s) => `
      <div class="scene-tab-card ${s.id === state.activeSceneId ? 'active' : ''}" data-action="open-scene" data-id="${s.id}">
        <div class="scene-tab-top">
          <span class="scene-tab-name" title="${escapeHtml(s.title)}">${escapeHtml(s.title)}</span>
          <span class="status-badge ${statusCssClass(s.status)}">${escapeHtml(s.status)}</span>
        </div>
        <div class="scene-tab-top muted small">
          <span>${(s.selected_block_ids || []).length} briques</span>
          <div class="block-mini-actions">
            <button class="block-mini-btn" data-action="dup-scene" data-id="${s.id}" title="Dupliquer">⧉</button>
            <button class="block-mini-btn" data-action="del-scene" data-id="${s.id}" title="Supprimer">🗑</button>
          </div>
        </div>
      </div>`
    )
    .join('');

  els.mobileScenesList.innerHTML = state.scenes
    .map(
      (s) => `
      <div class="list-item-card ${s.id === state.activeSceneId ? 'active' : ''}">
        <div class="list-item-main" data-action="open-scene-mobile" data-id="${s.id}">
          <div class="list-item-title">${escapeHtml(s.title)}</div>
          <div class="muted small">${(s.selected_block_ids || []).length} briques · ${formatDateShort(s.updated_at)}</div>
        </div>
        <span class="status-badge ${statusCssClass(s.status)}">${escapeHtml(s.status)}</span>
        <div class="list-item-actions">
          <button class="icon-btn-sm" data-action="dup-scene" data-id="${s.id}" title="Dupliquer">⧉</button>
          <button class="icon-btn-sm" data-action="del-scene" data-id="${s.id}" title="Supprimer">🗑</button>
        </div>
      </div>`
    )
    .join('');
}

function renderTagsBar() {
  const allChip = `<button type="button" class="tag-chip ${state.activeTag === null ? 'active' : ''}" data-tag="">Tous</button>`;
  const chips = state.tags
    .map(
      (t) =>
        `<button type="button" class="tag-chip ${state.activeTag && state.activeTag.toLowerCase() === t.tag.toLowerCase() ? 'active' : ''}" data-tag="${escapeHtml(t.tag)}">#${escapeHtml(t.tag)} (${t.count})</button>`
    )
    .join('');
  els.tagChips.innerHTML = allChip + chips;
}

function getFilteredBlocksForCategory(categoryId) {
  const q = state.searchQuery.trim().toLowerCase();
  const activeTag = state.activeTag ? state.activeTag.toLowerCase() : null;

  return state.blocks.filter((b) => {
    if (b.category_id !== categoryId) return false;
    if (activeTag && !(b.tags || []).some((t) => t.toLowerCase() === activeTag)) {
      return false;
    }
    if (q) {
      const inLabel = b.label.toLowerCase().includes(q);
      const inVal = b.value.toLowerCase().includes(q);
      const inTag = (b.tags || []).some((t) => t.toLowerCase().includes(q));
      if (!inLabel && !inVal && !inTag) return false;
    }
    return true;
  });
}

function renderCategories() {
  const selectedSet = new Set(state.selectedBlockIds);
  const filtering = Boolean(state.searchQuery.trim() || state.activeTag);

  const html = state.categories
    .map((cat) => {
      const blocks = getFilteredBlocksForCategory(cat.id);
      if (filtering && blocks.length === 0 && state.openQuickAddCategoryId !== cat.id) {
        return '';
      }
      const isLocked = state.lockedCategoryIds.has(cat.id);
      const selectedInCat = state.blocks.filter(
        (b) => b.category_id === cat.id && selectedSet.has(b.id)
      ).length;
      const isQuickAddOpen = state.openQuickAddCategoryId === cat.id;

      const blocksMarkup =
        blocks.length === 0
          ? `<div class="muted small" style="padding: 12px 14px;">Aucune brique dans cette catégorie. Cliquez sur « + Brique » pour en créer une dans le pot commun.</div>`
          : `<div class="blocks-grid">${blocks
              .map((blk) => {
                const isSelected = selectedSet.has(blk.id);
                const isBlkLocked = state.lockedBlockIds.has(blk.id);
                const tagsHtml = (blk.tags || [])
                  .slice(0, 4)
                  .map((t) => `<span class="mini-tag">#${escapeHtml(t)}</span>`)
                  .join('');
                return `
                  <div class="block-chip ${isSelected ? 'selected' : ''} ${isBlkLocked ? 'locked' : ''}"
                       data-action="toggle-block" data-id="${blk.id}"
                       title="${escapeHtml(blk.value)}">
                    <div class="block-chip-top">
                      <span class="block-label">${escapeHtml(blk.label)}</span>
                      <div class="block-mini-actions">
                        <button type="button" class="block-mini-btn ${isBlkLocked ? 'locked' : ''}"
                                data-action="lock-block" data-id="${blk.id}"
                                title="${isBlkLocked ? 'Déverrouiller cette brique' : 'Verrouiller cette brique (préservée en aléatoire)'}">
                          ${isBlkLocked ? '🔒' : '🔓'}
                        </button>
                        <button type="button" class="block-mini-btn"
                                data-action="edit-block" data-id="${blk.id}"
                                title="Modifier ou supprimer cette brique">
                          ✎
                        </button>
                      </div>
                    </div>
                    <div class="block-value-preview">${escapeHtml(blk.value)}</div>
                    ${tagsHtml ? `<div class="block-tags">${tagsHtml}</div>` : ''}
                  </div>`;
              })
              .join('')}</div>`;

      const quickAddMarkup = isQuickAddOpen
        ? `
        <form class="quick-add-form" data-quick-add-cat="${cat.id}">
          <input type="text" name="label" placeholder="Libellé court (ex: Pluie torrentielle)" required />
          <input type="text" name="tags" placeholder="Tags libres (ex: nuit, météo, drame)" />
          <textarea name="value" class="full" placeholder="Description détaillée envoyée au prompt (ex: torrential heavy downpour streaking across neon-lit windows...)" required></textarea>
          <div class="quick-add-footer full">
            <span class="muted small">S'ajoute au pot commun global (tous projets)</span>
            <div style="display:flex;gap:6px;">
              <button type="button" class="btn btn-ghost btn-sm" data-action="close-quick-add">Annuler</button>
              <button type="submit" class="btn btn-primary btn-sm">Ajouter & activer</button>
            </div>
          </div>
        </form>`
        : '';

      return `
        <article class="category-card ${isLocked ? 'is-locked' : ''}">
          <div class="category-head">
            <div class="category-title-wrap">
              <h3 class="category-title">${escapeHtml(cat.name)}</h3>
              <span class="count-badge ${selectedInCat > 0 ? 'active' : ''}">${selectedInCat}/${blocks.length}</span>
            </div>
            <div class="category-actions">
              <button type="button" class="lock-btn ${isLocked ? 'locked' : ''}"
                      data-action="lock-category" data-id="${cat.id}"
                      title="${isLocked ? 'Déverrouiller la catégorie' : 'Verrouiller la catégorie pendant le tirage aléatoire'}">
                ${isLocked ? '🔒 Verrouillée' : '🔓'}
              </button>
              <button type="button" class="btn btn-ghost btn-sm" data-action="toggle-quick-add" data-id="${cat.id}">
                + Brique
              </button>
              ${
                cat.is_custom
                  ? `<button type="button" class="icon-btn-sm" data-action="delete-category" data-id="${cat.id}" title="Supprimer cette catégorie personnalisée">🗑</button>`
                  : ''
              }
            </div>
          </div>
          ${quickAddMarkup}
          ${blocksMarkup}
        </article>`;
    })
    .join('');

  els.categoriesContainer.innerHTML =
    html ||
    `<div class="studio-card muted" style="text-align:center;padding:30px;">Aucune brique ne correspond à votre filtre actuel.</div>`;
}

function renderAllEditorState() {
  els.sceneTitleInput.value = state.sceneTitle;
  els.sceneStatusBadge.textContent = state.sceneStatus;
  els.sceneStatusBadge.className = `status-badge ${statusCssClass(state.sceneStatus)}`;
  els.unsavedIndicator.classList.toggle('hidden', !state.dirty);
  els.sceneUpdatedAt.textContent = state.sceneUpdatedAt
    ? `Modifiée ${formatDateShort(state.sceneUpdatedAt)}`
    : 'Nouvelle scène';

  els.deleteSceneBtn.disabled = !state.activeSceneId;
  els.duplicateSceneBtn.disabled = !state.activeSceneId;

  const blockMap = new Map(state.blocks.map((b) => [b.id, b]));
  const catOrder = new Map(state.categories.map((c, idx) => [c.id, { order: c.order_index, idx }]));
  const activeBlocks = state.selectedBlockIds
    .map((id) => blockMap.get(id))
    .filter(Boolean)
    .sort((a, b) => {
      const ca = catOrder.get(a.category_id) || { order: 999, idx: 999 };
      const cb = catOrder.get(b.category_id) || { order: 999, idx: 999 };
      return ca.order - cb.order || ca.idx - cb.idx;
    });

  els.selectedCount.textContent = String(activeBlocks.length);
  els.mobileSelectedBadge.textContent = String(activeBlocks.length);

  if (activeBlocks.length === 0) {
    els.selectedBlocksBar.innerHTML = `<span class="muted small">Aucune brique sélectionnée. Cliquez sur des briques à gauche pour assembler votre scène.</span>`;
  } else {
    els.selectedBlocksBar.innerHTML = activeBlocks
      .map((blk) => {
        const isLocked = state.lockedBlockIds.has(blk.id);
        return `
          <span class="selected-pill ${isLocked ? 'locked' : ''}">
            ${isLocked ? '🔒 ' : ''}${escapeHtml(blk.label)}
            <button type="button" data-action="remove-pill" data-id="${blk.id}" title="Retirer">✕</button>
          </span>`;
      })
      .join('');
  }

  state.rawPrompt = assembleRawPromptFromIds(state.selectedBlockIds);
  els.rawPromptPreview.textContent = state.rawPrompt || '(vide)';

  if (els.finalPromptTextarea.value !== state.finalPrompt) {
    els.finalPromptTextarea.value = state.finalPrompt;
  }
  updatePromptStats();
}

function updatePromptStats() {
  const txt = els.finalPromptTextarea.value.trim();
  const words = txt ? txt.split(/\s+/).length : 0;
  els.promptStats.textContent = `${words} mots · ${txt.length} car.`;
}

function setMobileTab(tab) {
  state.mobileTab = tab;
  els.workspace.dataset.mobileTab = tab;
  $$('.mobile-tab').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.tab === tab);
  });
}

function openModal(id) {
  $(`#${id}`)?.classList.remove('hidden');
}

function closeModal(id) {
  $(`#${id}`)?.classList.add('hidden');
}

// ---------- Event Listeners ----------

// Login
els.togglePasswordBtn.addEventListener('click', () => {
  const isPwd = els.loginPassword.type === 'password';
  els.loginPassword.type = isPwd ? 'text' : 'password';
});

els.loginForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  els.loginError.classList.add('hidden');
  els.loginSubmit.disabled = true;
  els.loginSubmit.textContent = 'Connexion…';
  try {
    await api.login(els.loginPassword.value);
    const me = await api.me();
    state.config = me;
    showAppShell();
    await loadInitialData();
  } catch (err) {
    els.loginError.textContent = err.message || 'Mot de passe incorrect.';
    els.loginError.classList.remove('hidden');
  } finally {
    els.loginSubmit.disabled = false;
    els.loginSubmit.textContent = 'Se connecter';
  }
});

els.logoutBtn.addEventListener('click', async () => {
  await api.logout().catch(() => {});
  showLoginScreen();
  showToast('Déconnecté.', 'info', 2000);
});

// Topbar & Mobile Nav
els.projectSelect.addEventListener('change', (e) => selectProject(Number(e.target.value), true));
els.openProjectsModalBtn.addEventListener('click', () => openModal('projects-modal'));
els.mobileNewProjectBtn.addEventListener('click', () => openModal('projects-modal'));
els.mobileNewSceneBtn.addEventListener('click', () => {
  startNewBlankScene(true);
  setMobileTab('builder');
});
els.newSceneBtn.addEventListener('click', () => startNewBlankScene(true));

$$('.mobile-tab').forEach((btn) => {
  btn.addEventListener('click', () => setMobileTab(btn.dataset.tab));
});

// Modal close handlers
document.addEventListener('click', (e) => {
  const closer = e.target.closest('[data-close-modal]');
  if (closer) {
    closeModal(closer.dataset.closeModal);
  }
});

// Search & Filters
els.blockSearch.addEventListener('input', (e) => {
  state.searchQuery = e.target.value;
  els.clearSearchBtn.classList.toggle('hidden', !state.searchQuery);
  renderCategories();
});

els.clearSearchBtn.addEventListener('click', () => {
  state.searchQuery = '';
  els.blockSearch.value = '';
  els.clearSearchBtn.classList.add('hidden');
  renderCategories();
});

els.tagChips.addEventListener('click', (e) => {
  const chip = e.target.closest('.tag-chip');
  if (!chip) return;
  const tag = chip.dataset.tag || null;
  state.activeTag = state.activeTag === tag ? null : tag;
  renderTagsBar();
  renderCategories();
});

els.randomBtn.addEventListener('click', randomizeUnlocked);
els.clearUnlockedBtn.addEventListener('click', clearUnlockedSelections);
els.newCategoryBtn.addEventListener('click', () => {
  els.newCategoryName.value = '';
  openModal('category-modal');
  els.newCategoryName.focus();
});

// Create Custom Category
els.createCategoryForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const name = els.newCategoryName.value.trim();
  if (!name) return;
  try {
    const created = await api.createCategory(name);
    state.categories.push(created);
    closeModal('category-modal');
    renderCategories();
    showToast(`Catégorie « ${created.name} » ajoutée !`, 'success');
  } catch (err) {
    handleApiError(err, 'Impossible de créer la catégorie.');
  }
});

// Categories & Blocks delegated events
els.categoriesContainer.addEventListener('click', async (e) => {
  const lockCatBtn = e.target.closest('[data-action="lock-category"]');
  if (lockCatBtn) {
    toggleCategoryLock(Number(lockCatBtn.dataset.id));
    return;
  }

  const quickAddBtn = e.target.closest('[data-action="toggle-quick-add"]');
  if (quickAddBtn) {
    const catId = Number(quickAddBtn.dataset.id);
    state.openQuickAddCategoryId = state.openQuickAddCategoryId === catId ? null : catId;
    renderCategories();
    const formInput = els.categoriesContainer.querySelector(`form[data-quick-add-cat="${catId}"] input[name="label"]`);
    formInput?.focus();
    return;
  }

  if (e.target.closest('[data-action="close-quick-add"]')) {
    state.openQuickAddCategoryId = null;
    renderCategories();
    return;
  }

  const delCatBtn = e.target.closest('[data-action="delete-category"]');
  if (delCatBtn) {
    const catId = Number(delCatBtn.dataset.id);
    const cat = state.categories.find((c) => c.id === catId);
    if (!cat || !window.confirm(`Supprimer la catégorie « ${cat.name} » et toutes ses briques ?`)) return;
    try {
      await api.deleteCategory(catId);
      state.categories = state.categories.filter((c) => c.id !== catId);
      const removedIds = new Set(state.blocks.filter((b) => b.category_id === catId).map((b) => b.id));
      state.blocks = state.blocks.filter((b) => b.category_id !== catId);
      state.selectedBlockIds = state.selectedBlockIds.filter((id) => !removedIds.has(id));
      state.tags = await api.listTags();
      renderTagsBar();
      renderCategories();
      renderAllEditorState();
      showToast('Catégorie supprimée.', 'info');
    } catch (err) {
      handleApiError(err, 'Erreur suppression catégorie.');
    }
    return;
  }

  const lockBlkBtn = e.target.closest('[data-action="lock-block"]');
  if (lockBlkBtn) {
    e.stopPropagation();
    toggleBlockLock(Number(lockBlkBtn.dataset.id));
    return;
  }

  const editBlkBtn = e.target.closest('[data-action="edit-block"]');
  if (editBlkBtn) {
    e.stopPropagation();
    openEditBlockModal(Number(editBlkBtn.dataset.id));
    return;
  }

  const blkCard = e.target.closest('[data-action="toggle-block"]');
  if (blkCard) {
    toggleBlockSelection(Number(blkCard.dataset.id));
  }
});

// Inline Quick-Add Block submit (adds directly to global shared pool!)
els.categoriesContainer.addEventListener('submit', async (e) => {
  const form = e.target.closest('form[data-quick-add-cat]');
  if (!form) return;
  e.preventDefault();
  const catId = Number(form.dataset.quickAddCat);
  const label = form.elements.label.value.trim();
  const value = form.elements.value.value.trim();
  const tags = form.elements.tags.value.trim();
  if (!label || !value) return;

  try {
    const prevRaw = state.rawPrompt;
    const created = await api.createBlock({ category_id: catId, label, value, tags });
    state.blocks.unshift(created);
    state.openQuickAddCategoryId = null;
    state.selectedBlockIds.push(created.id);
    state.tags = await api.listTags();
    renderTagsBar();
    syncPromptsAfterSelectionChange(prevRaw);
    showToast(`Brique « ${created.label} » ajoutée au pot commun global !`, 'success');
  } catch (err) {
    handleApiError(err, 'Erreur lors de la création de la brique.');
  }
});

// Edit Block Modal
function openEditBlockModal(blockId) {
  const blk = state.blocks.find((b) => b.id === blockId);
  if (!blk) return;
  els.editBlockId.value = String(blk.id);
  els.editBlockCategory.innerHTML = state.categories
    .map((c) => `<option value="${c.id}" ${c.id === blk.category_id ? 'selected' : ''}>${escapeHtml(c.name)}</option>`)
    .join('');
  els.editBlockLabel.value = blk.label;
  els.editBlockValue.value = blk.value;
  els.editBlockTags.value = (blk.tags || []).join(', ');
  openModal('block-modal');
}

els.editBlockForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const id = Number(els.editBlockId.value);
  try {
    const prevRaw = state.rawPrompt;
    const updated = await api.updateBlock(id, {
      category_id: Number(els.editBlockCategory.value),
      label: els.editBlockLabel.value.trim(),
      value: els.editBlockValue.value.trim(),
      tags: els.editBlockTags.value.trim(),
    });
    const idx = state.blocks.findIndex((b) => b.id === id);
    if (idx >= 0) state.blocks[idx] = updated;
    state.tags = await api.listTags();
    closeModal('block-modal');
    renderTagsBar();
    if (state.selectedBlockIds.includes(id)) {
      syncPromptsAfterSelectionChange(prevRaw);
    } else {
      renderCategories();
    }
    showToast('Brique mise à jour dans le pot commun.', 'success');
  } catch (err) {
    handleApiError(err, 'Erreur lors de la mise à jour.');
  }
});

els.deleteBlockBtn.addEventListener('click', async () => {
  const id = Number(els.editBlockId.value);
  const blk = state.blocks.find((b) => b.id === id);
  if (!blk || !window.confirm(`Supprimer la brique « ${blk.label} » du pot commun global ?`)) return;
  try {
    const prevRaw = state.rawPrompt;
    await api.deleteBlock(id);
    state.blocks = state.blocks.filter((b) => b.id !== id);
    state.selectedBlockIds = state.selectedBlockIds.filter((bid) => bid !== id);
    state.lockedBlockIds.delete(id);
    state.tags = await api.listTags();
    closeModal('block-modal');
    renderTagsBar();
    syncPromptsAfterSelectionChange(prevRaw);
    showToast('Brique supprimée.', 'info');
  } catch (err) {
    handleApiError(err, 'Erreur lors de la suppression.');
  }
});

// Projects CRUD (Modal + Mobile List)
els.createProjectForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const name = els.newProjectName.value.trim();
  const description = els.newProjectDesc.value.trim();
  if (!name) return;
  try {
    const created = await api.createProject({ name, description });
    state.projects.unshift(created);
    els.newProjectName.value = '';
    els.newProjectDesc.value = '';
    closeModal('projects-modal');
    await selectProject(created.id, false);
    showToast(`Projet « ${created.name} » créé !`, 'success');
  } catch (err) {
    handleApiError(err, 'Impossible de créer le projet.');
  }
});

async function handleProjectListClick(e) {
  const selectTarget = e.target.closest('[data-action="select-project"]');
  if (selectTarget) {
    const id = Number(selectTarget.dataset.id);
    closeModal('projects-modal');
    await selectProject(id, true);
    return;
  }

  const renameBtn = e.target.closest('[data-action="rename-project"]');
  if (renameBtn) {
    const id = Number(renameBtn.dataset.id);
    const proj = state.projects.find((p) => p.id === id);
    if (!proj) return;
    const newName = window.prompt('Nouveau nom du projet :', proj.name);
    if (!newName || !newName.trim() || newName.trim() === proj.name) return;
    try {
      const updated = await api.updateProject(id, { name: newName.trim() });
      const idx = state.projects.findIndex((p) => p.id === id);
      if (idx >= 0) state.projects[idx] = updated;
      renderProjectsUI();
      showToast('Projet renommé.', 'success');
    } catch (err) {
      handleApiError(err, 'Erreur renommage projet.');
    }
    return;
  }

  const delBtn = e.target.closest('[data-action="delete-project"]');
  if (delBtn) {
    const id = Number(delBtn.dataset.id);
    const proj = state.projects.find((p) => p.id === id);
    if (!proj) return;
    if (!window.confirm(`Supprimer le projet « ${proj.name} » et toutes ses scènes ?\n(Vos briques du pot commun global restent conservées.)`)) {
      return;
    }
    try {
      await api.deleteProject(id);
      state.projects = state.projects.filter((p) => p.id !== id);
      if (state.projects.length === 0) {
        const fresh = await api.createProject({ name: 'Nouveau projet', description: '' });
        state.projects = [fresh];
      }
      if (state.activeProjectId === id) {
        await selectProject(state.projects[0].id, false);
      } else {
        renderProjectsUI();
      }
      showToast('Projet supprimé.', 'info');
    } catch (err) {
      handleApiError(err, 'Erreur suppression projet.');
    }
  }
}

els.modalProjectsList.addEventListener('click', handleProjectListClick);
els.mobileProjectsList.addEventListener('click', handleProjectListClick);

// Scenes list clicks (Desktop + Mobile)
function handleScenesListClick(e) {
  const dupBtn = e.target.closest('[data-action="dup-scene"]');
  if (dupBtn) {
    e.stopPropagation();
    duplicateSceneById(Number(dupBtn.dataset.id));
    return;
  }
  const delBtn = e.target.closest('[data-action="del-scene"]');
  if (delBtn) {
    e.stopPropagation();
    deleteSceneById(Number(delBtn.dataset.id));
    return;
  }
  const openCard = e.target.closest('[data-action="open-scene"], [data-action="open-scene-mobile"]');
  if (openCard) {
    const scene = state.scenes.find((s) => s.id === Number(openCard.dataset.id));
    if (scene) {
      loadSceneIntoEditor(scene, true);
      if (openCard.dataset.action === 'open-scene-mobile') {
        setMobileTab('studio');
      }
    }
  }
}

els.desktopScenesList.addEventListener('click', handleScenesListClick);
els.mobileScenesList.addEventListener('click', handleScenesListClick);

// Studio Editor Events
els.sceneTitleInput.addEventListener('input', () => {
  state.sceneTitle = els.sceneTitleInput.value;
  state.dirty = true;
  els.unsavedIndicator.classList.remove('hidden');
});

els.finalPromptTextarea.addEventListener('input', () => {
  state.finalPrompt = els.finalPromptTextarea.value;
  state.dirty = true;
  els.unsavedIndicator.classList.remove('hidden');
  updatePromptStats();
});

els.selectedBlocksBar.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-action="remove-pill"]');
  if (!btn) return;
  toggleBlockSelection(Number(btn.dataset.id));
});

els.toggleRawBtn.addEventListener('click', () => {
  state.rawPreviewOpen = !state.rawPreviewOpen;
  els.rawPromptBox.classList.toggle('hidden', !state.rawPreviewOpen);
  els.toggleRawBtn.textContent = state.rawPreviewOpen
    ? 'Masquer l\'assemblage brut ▴'
    : 'Voir l\'assemblage brut ▾';
});

$$('.lang-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.language = btn.dataset.lang;
    $$('.lang-btn').forEach((b) => b.classList.toggle('active', b === btn));
  });
});

els.saveSceneBtn.addEventListener('click', () => saveActiveScene(false));
els.duplicateSceneBtn.addEventListener('click', () => {
  if (state.activeSceneId) duplicateSceneById(state.activeSceneId);
});
els.deleteSceneBtn.addEventListener('click', () => {
  if (state.activeSceneId) deleteSceneById(state.activeSceneId);
});

els.aiEnhanceBtn.addEventListener('click', runOllamaEnhance);

els.resyncBtn.addEventListener('click', () => {
  const raw = assembleRawPromptFromIds(state.selectedBlockIds);
  state.rawPrompt = raw;
  state.finalPrompt = raw;
  state.dirty = true;
  renderAllEditorState();
  showToast('Prompt final resynchronisé depuis les briques actives.', 'info', 2200);
});

els.copyPromptBtn.addEventListener('click', async () => {
  const txt = els.finalPromptTextarea.value.trim();
  if (!txt) {
    showToast('Rien à copier.', 'info', 1800);
    return;
  }
  try {
    await navigator.clipboard.writeText(txt);
    showToast('Prompt copié dans le presse-papiers !', 'success', 2000);
  } catch {
    els.finalPromptTextarea.select();
    document.execCommand('copy');
    showToast('Prompt copié !', 'success', 2000);
  }
});

els.publishN8nBtn.addEventListener('click', publishToN8n);

// Keyboard Shortcut: Ctrl/Cmd + S to save
window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    if (!els.appShell.classList.contains('hidden')) {
      e.preventDefault();
      saveActiveScene(false);
    }
  }
  if (e.key === 'Escape') {
    closeModal('projects-modal');
    closeModal('block-modal');
    closeModal('category-modal');
  }
});

// Start app
boot();
