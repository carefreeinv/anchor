import React, { useEffect, useState } from 'react';
import { AUDIENCE_CHANGED, getAudienceMode } from '@site/src/lib/audience';

/**
 * <Advanced>…</Advanced> — in-page progressive disclosure. Renders children
 * always (no-JS / SSR degrades to visible); with JS active and mode=basic the
 * block is collapsed behind a one-line "Advanced detail" affordance.
 * This is presentation only — never an access control.
 */
export default function Advanced({ children }) {
  const [mode, setMode] = useState(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const sync = () => setMode(getAudienceMode());
    sync();
    window.addEventListener(AUDIENCE_CHANGED, sync);
    return () => window.removeEventListener(AUDIENCE_CHANGED, sync);
  }, []);

  // Before JS runs (or with JS off) the content is visible — the safe default.
  if (mode !== 'basic') return <div className="advanced-block">{children}</div>;
  if (open) {
    return (
      <div className="advanced-block">
        <button type="button" onClick={() => setOpen(false)} className="advanced-toggle">
          Advanced detail ▴
        </button>
        {children}
      </div>
    );
  }
  return (
    <div className="advanced-block">
      <button type="button" onClick={() => setOpen(true)} className="advanced-toggle">
        Advanced detail ▾
      </button>
    </div>
  );
}
