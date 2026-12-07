import React, { useEffect } from 'react';
import { AUDIENCE_CHANGED, applyAudienceMode, getAudienceMode } from '@site/src/lib/audience';

// Applies the audience mode to <html data-audience> on load and on every
// route change, so <Advanced> blocks follow the persisted/?mode= choice.
export default function Root({ children }) {
  useEffect(() => {
    applyAudienceMode();
    const onChange = () => setMode(getAudienceMode());
    function setMode(m) {
      document.documentElement.dataset.audience = m;
    }
    window.addEventListener(AUDIENCE_CHANGED, onChange);
    return () => window.removeEventListener(AUDIENCE_CHANGED, onChange);
  });
  return <>{children}</>;
}
