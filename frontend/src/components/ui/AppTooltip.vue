<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";

const visible = ref(false);
const text = ref("");
const pos = ref({ x: 0, y: 0 });
const tooltipRef = ref<HTMLElement | null>(null);

let activeTarget: Element | null = null;
let stashedTitle: string | null = null;
let showTimer: ReturnType<typeof setTimeout> | null = null;

function clearTimer() {
  if (showTimer !== null) {
    clearTimeout(showTimer);
    showTimer = null;
  }
}

const TOOLTIP_ID = "dbn-global-tooltip";

function restoreTitle() {
  if (activeTarget) {
    if (activeTarget.getAttribute("aria-describedby") === TOOLTIP_ID) {
      activeTarget.removeAttribute("aria-describedby");
    }
    if (activeTarget.hasAttribute("data-dbn-stashed-aria")) {
      activeTarget.removeAttribute("aria-label");
      activeTarget.removeAttribute("data-dbn-stashed-aria");
    }
    if (stashedTitle !== null && !activeTarget.hasAttribute("title")) {
      activeTarget.setAttribute("title", stashedTitle);
    }
  }
  activeTarget = null;
  stashedTitle = null;
}

function hideTooltip() {
  clearTimer();
  visible.value = false;
  restoreTitle();
}

async function updatePosition(target: Element) {
  const rect = target.getBoundingClientRect();
  if (rect.width === 0 && rect.height === 0) {
    hideTooltip();
    return;
  }

  visible.value = true;
  await nextTick();

  const tip = tooltipRef.value;
  if (!tip || !visible.value) return;

  const tipRect = tip.getBoundingClientRect();
  const pad = 8;
  const gap = 6;

  let x = rect.left + rect.width / 2 - tipRect.width / 2;
  x = Math.max(pad, Math.min(window.innerWidth - tipRect.width - pad, x));

  const fitsAbove = rect.top - tipRect.height - gap >= pad;
  const fitsBelow = rect.bottom + tipRect.height + gap <= window.innerHeight - pad;

  let y: number;
  if (rect.top < 36 && fitsBelow) {
    y = rect.bottom + gap;
  } else if (fitsAbove) {
    y = rect.top - tipRect.height - gap;
  } else if (fitsBelow) {
    y = rect.bottom + gap;
  } else {
    y = Math.max(pad, Math.min(window.innerHeight - tipRect.height - pad, rect.bottom + gap));
  }

  pos.value = { x: Math.round(x), y: Math.round(y) };
}

function scheduleTooltip(target: Element) {
  const rawTitle = target.getAttribute("title");
  const trimmed = rawTitle?.trim();
  if (!trimmed) return;

  if (activeTarget === target) return;
  hideTooltip();

  activeTarget = target;
  stashedTitle = rawTitle;
  if (!target.hasAttribute("aria-label")) {
    target.setAttribute("aria-label", trimmed);
    target.setAttribute("data-dbn-stashed-aria", "1");
  }
  target.setAttribute("aria-describedby", TOOLTIP_ID);
  target.removeAttribute("title");
  text.value = trimmed;

  showTimer = setTimeout(() => {
    if (activeTarget === target && target.isConnected) {
      void updatePosition(target);
    } else {
      hideTooltip();
    }
  }, 250);
}

function onMouseOver(event: MouseEvent) {
  if (!(event.target instanceof Element)) return;
  const titled = event.target.closest("[title]");
  if (titled) {
    scheduleTooltip(titled);
    return;
  }
  if (activeTarget && activeTarget.contains(event.target)) {
    return;
  }
  hideTooltip();
}

function onMouseOut(event: MouseEvent) {
  if (!activeTarget) return;
  if (event.relatedTarget instanceof Node && activeTarget.contains(event.relatedTarget)) {
    return;
  }
  hideTooltip();
}

function onFocusIn(event: FocusEvent) {
  if (!(event.target instanceof Element)) return;
  const titled = event.target.closest("[title]");
  if (titled) {
    scheduleTooltip(titled);
  }
}

function onFocusOut(event: FocusEvent) {
  if (!activeTarget) return;
  if (event.relatedTarget instanceof Node && activeTarget.contains(event.relatedTarget)) {
    return;
  }
  hideTooltip();
}

function onKeyDown(event: KeyboardEvent) {
  if (event.key === "Escape") {
    hideTooltip();
  }
}

onMounted(() => {
  document.addEventListener("mouseover", onMouseOver, true);
  document.addEventListener("mouseout", onMouseOut, true);
  document.addEventListener("focusin", onFocusIn, true);
  document.addEventListener("focusout", onFocusOut, true);
  document.addEventListener("pointerdown", hideTooltip, true);
  document.addEventListener("scroll", hideTooltip, true);
  document.addEventListener("keydown", onKeyDown, true);
  window.addEventListener("blur", hideTooltip);
});

onBeforeUnmount(() => {
  hideTooltip();
  document.removeEventListener("mouseover", onMouseOver, true);
  document.removeEventListener("mouseout", onMouseOut, true);
  document.removeEventListener("focusin", onFocusIn, true);
  document.removeEventListener("focusout", onFocusOut, true);
  document.removeEventListener("pointerdown", hideTooltip, true);
  document.removeEventListener("scroll", hideTooltip, true);
  document.removeEventListener("keydown", onKeyDown, true);
  window.removeEventListener("blur", hideTooltip);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="visible"
      :id="TOOLTIP_ID"
      ref="tooltipRef"
      role="tooltip"
      class="fixed z-[9999] pointer-events-none dbn-elevated border dbn-border shadow-lg text-[11px] leading-tight px-2 py-1 rounded whitespace-nowrap"
      :style="{ left: `${pos.x}px`, top: `${pos.y}px` }"
    >
      {{ text }}
    </div>
  </Teleport>
</template>
