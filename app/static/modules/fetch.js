// Every UI action should fail visibly instead of leaving a button disabled
// forever when the network or the server stalls.
export function installFetchTimeout(timeoutMs = 30000) {
  if (window.fetch.__decksTimeoutGuard) return;

  const baseFetch = window.fetch.bind(window);
  const wrapped = (input, init = {}) => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const external = init.signal;
    let onAbort = null;

    if (external) {
      if (external.aborted) controller.abort();
      else {
        onAbort = () => controller.abort();
        external.addEventListener('abort', onAbort, {once: true});
      }
    }

    return baseFetch(input, {...init, signal: controller.signal}).finally(() => {
      clearTimeout(timer);
      if (external && onAbort) external.removeEventListener('abort', onAbort);
    });
  };

  wrapped.__decksTimeoutGuard = true;
  window.fetch = wrapped;
}
