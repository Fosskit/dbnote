export function handleListKeydown(ev: KeyboardEvent, container: HTMLElement | null) {
  if (!container || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  const target = ev.target as HTMLElement | null;
  if (
    target &&
    (target.tagName === "INPUT" ||
      target.tagName === "TEXTAREA" ||
      target.tagName === "SELECT" ||
      target.isContentEditable)
  ) {
    return;
  }

  const items = Array.from(container.querySelectorAll<HTMLElement>("[data-nav-item]"));
  if (items.length === 0) return;

  if (ev.key === "ArrowDown" || ev.key === "ArrowUp" || ev.key === "Home" || ev.key === "End") {
    ev.preventDefault();
    const activeEl = document.activeElement as HTMLElement | null;
    let currentIdx = activeEl ? items.indexOf(activeEl) : -1;
    if (currentIdx === -1) {
      currentIdx = items.findIndex((el) => el.getAttribute("data-nav-active") === "true");
    }

    let nextIdx = 0;
    if (ev.key === "Home") {
      nextIdx = 0;
    } else if (ev.key === "End") {
      nextIdx = items.length - 1;
    } else if (ev.key === "ArrowDown") {
      nextIdx = currentIdx < 0 ? 0 : Math.min(items.length - 1, currentIdx + 1);
    } else {
      nextIdx = currentIdx < 0 ? items.length - 1 : Math.max(0, currentIdx - 1);
    }

    const nextEl = items[nextIdx];
    if (nextEl) {
      nextEl.focus({ preventScroll: true });
      nextEl.scrollIntoView({ block: "nearest" });
    }
    return;
  }

  if (ev.key === "Enter") {
    const activeEl = document.activeElement as HTMLElement | null;
    if (activeEl && activeEl.hasAttribute("data-nav-item") && container.contains(activeEl)) {
      ev.preventDefault();
      activeEl.click();
    }
  }
}
