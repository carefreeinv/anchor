import React, { useEffect, useState } from 'react';
import { useLocation } from '@docusaurus/router';
import { AUDIENCE_CHANGED, getAudienceMode, setAudienceMode } from '@site/src/lib/audience';

/**
 * Navbar Basic/Advanced switcher. Persists the choice, honors `?mode=`, and
 * swaps the visible sidebar by navigating to the same route — Docusaurus
 * sidebars are static per document, so the menu reflects the mode on the next
 * page (and in-page <Advanced> blocks react immediately).
 */
export default function AudienceToggle() {
  const location = useLocation();
  const [mode, setMode] = useState('basic');

  useEffect(() => {
    const sync = () => setMode(getAudienceMode());
    sync();
    window.addEventListener(AUDIENCE_CHANGED, sync);
    return () => window.removeEventListener(AUDIENCE_CHANGED, sync);
  }, [location.search]);

  const toggle = () => {
    const next = mode === 'basic' ? 'advanced' : 'basic';
    setAudienceMode(next);
    const params = new URLSearchParams(location.search);
    if (next === 'basic') params.delete('mode');
    else params.set('mode', next);
    const qs = params.toString();
    // Same route with the mode pinned in the URL, so the choice is shareable.
    window.location.href = `${location.pathname}${qs ? `?${qs}` : ''}`;
  };

  return (
    <button
      type="button"
      className="navbar__item navbar-audience-toggle"
      onClick={toggle}
      title="Switch docs audience mode (persisted; ?mode=basic|advanced overrides)"
      style={{
        background: 'none', border: '1px solid var(--ifm-color-emphasis-400)',
        borderRadius: 6, color: 'inherit', cursor: 'pointer',
        padding: '2px 10px', marginRight: 8, fontSize: '0.85rem',
      }}
    >
      {mode === 'basic' ? 'Basic' : 'Advanced'} ▾
    </button>
  );
}
