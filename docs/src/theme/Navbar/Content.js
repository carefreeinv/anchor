import React from 'react';
import OriginalContent from '@theme-original/Navbar/Content';
import AudienceToggle from '@site/src/components/AudienceToggle';

// Injects the Basic/Advanced audience switcher at the left of the navbar.
// (Custom navbar item *types* fail Docusaurus config validation in 3.10, so
// the toggle is rendered by this Content swizzle instead.)
export default function NavbarContent(props) {
  return (
    <>
      <AudienceToggle />
      <OriginalContent {...props} />
    </>
  );
}
