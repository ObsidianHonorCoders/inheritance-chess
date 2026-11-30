import { createBrowserRouter } from 'react-router-dom';
import { AppLayout } from '@/components/layout/AppLayout';
import { ROUTES } from './paths';
import { RouteErrorBoundary } from './RouteErrorBoundary';

function RouteLoadingFallback() {
  return (
    <div role="status" className="flex min-h-64 items-center justify-center">
      Loading page...
    </div>
  );
}

export const router = createBrowserRouter([
  {
    path: ROUTES.home,
    element: <AppLayout />,
    errorElement: <RouteErrorBoundary />,
    HydrateFallback: RouteLoadingFallback,
    children: [
      {
        index: true,
        lazy: async () => {
          const { HomePage } = await import('@/pages/HomePage');
          return { Component: HomePage };
        },
      },
      {
        path: 'play',
        lazy: async () => {
          const { PlayPage } = await import('@/pages/PlayPage');
          return { Component: PlayPage };
        },
      },
      {
        path: 'analysis',
        lazy: async () => {
          const { AnalysisPage } = await import('@/pages/AnalysisPage');
          return { Component: AnalysisPage };
        },
      },
      {
        path: 'settings',
        lazy: async () => {
          const { SettingsPage } = await import('@/pages/SettingsPage');
          return { Component: SettingsPage };
        },
      },
      {
        path: '*',
        lazy: async () => {
          const { NotFoundPage } = await import('@/pages/NotFoundPage');
          return { Component: NotFoundPage };
        },
      },
    ],
  },
]);

export { ROUTES };
