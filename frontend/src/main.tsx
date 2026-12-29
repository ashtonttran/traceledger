import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App, { AppBoundary } from './App';
import './styles.css';
import './styles-responsive.css';
import './styles-financial.css';
import './styles-uat.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppBoundary>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </AppBoundary>
  </StrictMode>,
);
