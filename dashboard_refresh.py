"""Wake the public workbook check after browser suspension, without reloading.

Mounted only inside Dashboard's refresh fragment. Events rerun that fragment;
the page itself reruns only after a different validated workbook is available.
No workbook, identity or browser preferences pass through this component.
"""

POLL_SECONDS = 15

BRIDGE_JS = r"""
export default function ({setTriggerValue}) {
  let disposed = false;
  let lastCheck = -Infinity;
  const check = () => {
    if (disposed || document.visibilityState === 'hidden') return;
    const now = Date.now();
    // Returning to a tab commonly raises several of these events together.
    if (now - lastCheck < 1000) return;
    lastCheck = now;
    setTriggerValue('check', now);
  };
  const events = [
    [window, 'focus'], [window, 'online'], [window, 'pageshow'],
    [document, 'visibilitychange'],
  ];
  events.forEach(([target, event]) => target.addEventListener(event, check));
  // Independent of Streamlit's automatic-fragment timer; recovers a missed
  // check when an open browser resumes. No request is sent on initial mount.
  const timer = window.setInterval(check, 30000);
  return () => {
    disposed = true;
    window.clearInterval(timer);
    events.forEach(([target, event]) => target.removeEventListener(event, check));
  };
}
"""


def mount_browser_refresh() -> None:
    import streamlit as st

    component = st.components.v2.component(
        "f1_workbook_refresh", js=BRIDGE_JS,
    )
    component(
        key="public_workbook_refresh",
        on_check_change=lambda: None,
        height=0, width="stretch",
    )
