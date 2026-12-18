/**
 * Optional Sentry error reporting. Loaded only when VITE_SENTRY_DSN is set, as
 * a separate chunk, so builds without it ship no Sentry code at all.
 * No PII: request bodies, auth headers and the realtime token are stripped.
 */
const TOKEN_IN_URL = /([?&]token=)[^&]+/g;

export function scrubUrl(url: string): string {
  return url.replace(TOKEN_IN_URL, "$1[redacted]");
}

export function initMonitoring(): void {
  const dsn = import.meta.env.VITE_SENTRY_DSN as string | undefined;
  if (!dsn) return;
  import("@sentry/react")
    .then((Sentry) => {
      Sentry.init({
        dsn,
        environment: (import.meta.env.VITE_APP_ENV as string | undefined) || import.meta.env.MODE,
        release: (import.meta.env.VITE_RELEASE as string | undefined) || undefined,
        sendDefaultPii: false,
        tracesSampleRate: 0,
        beforeBreadcrumb(b) {
          if (b.data && typeof b.data.url === "string") b.data.url = scrubUrl(b.data.url);
          return b;
        },
        beforeSend(event) {
          if (event.request) {
            delete event.request.cookies;
            delete event.request.data;
            if (event.request.headers) delete event.request.headers.Authorization;
            if (event.request.url) event.request.url = scrubUrl(event.request.url);
          }
          return event;
        },
      });
    })
    .catch(() => undefined); // monitoring must never break the app
}
