
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { lazy, Suspense } from "react";
import AIRouter from "./features";

const PageNotFound = lazy(() => import("./components/PageNotFound"));

const router = createBrowserRouter([
  {
    path: "/",
    element: <AIRouter />,
  },
  {
    path: "/frontend",
    element: <AIRouter />,
  },
  {
    path: "/frontend/index.html",
    element: <AIRouter />,
  },
  {
    path: "*",
    element: <PageNotFound />,
  },
]);

function LoadingFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-app">
      <div className="text-secondary-text">Loading...</div>
    </div>
  );
}

export default function App() {
  return (
    <Suspense fallback={<LoadingFallback />}>
      <RouterProvider router={router} />
    </Suspense>
  );
}
