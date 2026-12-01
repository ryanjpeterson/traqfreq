import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// jimbo-ui (T31c): the foundation's Tailwind theme and token mapping, then the pending section colours (jimbo-ui#11).
import './styles/globals.css';
import './components/jimbo-pending/sections.css';
// The old Berlin kit (until T31f): its self-hosted font, tokens and base, scoped to .oldkit pages.
import './styles/fonts.css';
import './styles/berlin.css';
import './styles/base.css';
import { App } from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
