// Shared Basic/Advanced audience-mode state: URL `?mode=` wins over the
// persisted localStorage preference; new visitors default to Basic.
export const AUDIENCE_KEY = 'anchor:audience';
export const AUDIENCE_CHANGED = 'anchor:audience-changed';
export const MODES = ['basic', 'advanced'];

export function normalizeMode(value) {
  return MODES.includes(value) ? value : null;
}

export function getAudienceMode(search) {
  if (typeof window === 'undefined') return 'basic';
  const params = new URLSearchParams(search ?? window.location.search);
  const fromUrl = normalizeMode(params.get('mode'));
  if (fromUrl) return fromUrl;
  return normalizeMode(window.localStorage.getItem(AUDIENCE_KEY)) ?? 'basic';
}

export function setAudienceMode(mode) {
  if (typeof window === 'undefined') return;
  const m = normalizeMode(mode);
  if (!m) return;
  window.localStorage.setItem(AUDIENCE_KEY, m);
  document.documentElement.dataset.audience = m;
  window.dispatchEvent(new CustomEvent(AUDIENCE_CHANGED, { detail: m }));
}

/** Apply the mode to <html data-audience> (drives <Advanced> disclosure). */
export function applyAudienceMode() {
  if (typeof document === 'undefined') return;
  document.documentElement.dataset.audience = getAudienceMode();
}
