/**
 * ScenarIA REST API client (uses HttpOnly session cookie automatically via same-origin fetch).
 */

export class ApiError extends Error {
  constructor(message, status, data = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  let body = options.body;
  if (body !== undefined && typeof body !== 'string') {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }

  const resp = await fetch(path, {
    credentials: 'same-origin',
    ...options,
    headers,
    body,
  });

  const contentType = resp.headers.get('content-type') || '';
  let data = null;
  if (contentType.includes('application/json')) {
    data = await resp.json().catch(() => null);
  } else {
    const text = await resp.text().catch(() => '');
    data = text ? { detail: text } : null;
  }

  if (!resp.ok) {
    const msg =
      (data && (data.detail || data.message || data.error)) ||
      `Erreur HTTP ${resp.status}`;
    throw new ApiError(msg, resp.status, data);
  }
  return data;
}

export const api = {
  // Auth
  me: () => request('/api/auth/me'),
  login: (password) => request('/api/auth/login', { method: 'POST', body: { password } }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),

  // Categories
  listCategories: () => request('/api/categories'),
  createCategory: (name) => request('/api/categories', { method: 'POST', body: { name } }),
  updateCategory: (id, payload) => request(`/api/categories/${id}`, { method: 'PATCH', body: payload }),
  deleteCategory: (id) => request(`/api/categories/${id}`, { method: 'DELETE' }),

  // Blocks (global shared pool)
  listBlocks: () => request('/api/blocks'),
  listTags: () => request('/api/tags'),
  createBlock: (payload) => request('/api/blocks', { method: 'POST', body: payload }),
  updateBlock: (id, payload) => request(`/api/blocks/${id}`, { method: 'PATCH', body: payload }),
  deleteBlock: (id) => request(`/api/blocks/${id}`, { method: 'DELETE' }),

  // Projects
  listProjects: () => request('/api/projects'),
  createProject: (payload) => request('/api/projects', { method: 'POST', body: payload }),
  updateProject: (id, payload) => request(`/api/projects/${id}`, { method: 'PATCH', body: payload }),
  deleteProject: (id) => request(`/api/projects/${id}`, { method: 'DELETE' }),

  // Scenes
  listScenes: (projectId) => request(`/api/projects/${projectId}/scenes`),
  getScene: (id) => request(`/api/scenes/${id}`),
  createScene: (projectId, payload) => request(`/api/projects/${projectId}/scenes`, { method: 'POST', body: payload }),
  updateScene: (id, payload) => request(`/api/scenes/${id}`, { method: 'PATCH', body: payload }),
  duplicateScene: (id) => request(`/api/scenes/${id}/duplicate`, { method: 'POST' }),
  deleteScene: (id) => request(`/api/scenes/${id}`, { method: 'DELETE' }),

  // Ollama AI & n8n
  aiStatus: () => request('/api/ai/status'),
  enhancePrompt: (payload) => request('/api/ai/enhance', { method: 'POST', body: payload }),
  publishScene: (sceneId, payload) => request(`/api/scenes/${sceneId}/publish`, { method: 'POST', body: payload }),
};
