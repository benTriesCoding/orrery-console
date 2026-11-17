// State the API client needs on every request, kept in memory only (never localStorage):
// - the CSRF token, sent as X-CSRF-Token on writes; after a page reload GET /auth/me
//   returns it again (D-035), so it never has to outlive the page;
// - the UI language, sent as Accept-Language so server-made text matches it (requirements 7.1);
// - listeners for "the session has ended" (any 401 unauthenticated), so the app can
//   send the user to the login page from one place.

let csrfToken: string | null = null;
let locale: string | null = null;
const unauthenticatedListeners = new Set<() => void>();

export const apiSession = {
  getCsrfToken(): string | null {
    return csrfToken;
  },
  setCsrfToken(token: string | null): void {
    csrfToken = token;
  },
  getLocale(): string | null {
    return locale;
  },
  setLocale(value: string | null): void {
    locale = value;
  },
  /** Register a callback for "session ended"; returns a function that unregisters it. */
  onUnauthenticated(listener: () => void): () => void {
    unauthenticatedListeners.add(listener);
    return () => {
      unauthenticatedListeners.delete(listener);
    };
  },
  notifyUnauthenticated(): void {
    for (const listener of unauthenticatedListeners) {
      listener();
    }
  },
};
