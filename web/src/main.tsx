import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// jimbo-ui: the foundation's Tailwind theme and token mapping, with the section colours (L H T D M F).
import './styles/jimbo.css';
// Fira Sans, the Berlin look's type, self-hosted (index.html's #font-fira-sans marker keeps jimbo-ui from fetching it).
import './styles/fonts.css';
import { App } from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
