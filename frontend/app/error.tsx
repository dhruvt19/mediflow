"use client";

/** Parent boundary also covers dashboard-layout session resolution failures. */
export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="page">
      <h1>The page could not be loaded</h1>
      <p role="alert">The service may be temporarily unavailable. Your session has not been cleared.</p>
      <button onClick={reset}>Try again</button>
    </main>
  );
}
